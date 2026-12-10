"""Deterministic centre-local seating allocation and validation."""
import hashlib
import json
import re
from collections import Counter, defaultdict, deque

from .models import ExamApplication


def roster(exam, centre):
    return list(ExamApplication.objects.filter(
        exam=exam, centre=centre, status=ExamApplication.Status.APPROVED,
    ).exclude(application_number__isnull=True).exclude(application_number="").order_by("application_number", "pk"))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def class_key(value):
    return re.sub(r"^(class|grade)\s*", "", str(value or "").strip().casefold()) or "Class missing"


def roster_digest(applications):
    return digest([(a.pk, a.application_number, a.full_name, a.class_name, a.centre_id, a.status) for a in applications])


def validate_rooms(rooms):
    if not isinstance(rooms, list) or not 1 <= len(rooms) <= 200:
        raise ValueError("Configure 1 to 200 rooms.")
    room_names = set()
    total_desks = 0
    clean = []
    for room in rooms:
        label = str(room.get("label", "")).strip() if isinstance(room, dict) else ""
        desks = room.get("desks") if isinstance(room, dict) else None
        if not label or len(label) > 80 or label.casefold() in room_names or not isinstance(desks, list) or not 1 <= len(desks) <= 100:
            raise ValueError("Each room needs a unique label and 1 to 100 desks.")
        room_names.add(label.casefold())
        desk_names, clean_desks = set(), []
        for desk in desks:
            name = str(desk.get("label", "")).strip() if isinstance(desk, dict) else ""
            capacity = desk.get("capacity") if isinstance(desk, dict) else None
            if not name or len(name) > 80 or name.casefold() in desk_names or type(capacity) is not int or not 1 <= capacity <= 12:
                raise ValueError("Each desk needs a unique label and 1 to 12 seats.")
            desk_names.add(name.casefold())
            clean_desks.append({"label": name, "capacity": capacity})
        total_desks += len(clean_desks)
        clean.append({"label": label, "desks": clean_desks})
    if total_desks > 5000:
        raise ValueError("A plan may contain at most 5000 desks.")
    return clean


def seats(rooms):
    return [(ri, di, si) for ri, room in enumerate(rooms) for di, desk in enumerate(room["desks"]) for si in range(1, desk["capacity"] + 1)]


def validate_assignments(rooms, assignments, applications, require_all=False):
    by_id = {a.pk: a for a in applications}
    valid_seats = set(seats(rooms))
    occupied, students, desk_classes = set(), set(), set()
    for item in assignments:
        if not isinstance(item, dict):
            raise ValueError("Invalid seating assignment.")
        key = (item.get("room"), item.get("desk"), item.get("seat"))
        aid = item.get("application_id")
        if any(type(value) is not int for value in key) or type(aid) is not int or key not in valid_seats or aid not in by_id or key in occupied or aid in students:
            raise ValueError("Duplicate seat, student, or student outside this centre.")
        desk_class = (key[0], key[1], class_key(by_id[aid].class_name))
        if desk_class in desk_classes:
            raise ValueError("A desk cannot seat two students from the same class.")
        occupied.add(key)
        students.add(aid)
        desk_classes.add(desk_class)
    if require_all and students != set(by_id):
        raise ValueError("Every eligible student must have a seat before publication.")
    return True


def allocate(rooms, applications):
    groups = defaultdict(list)
    for application in applications:
        groups[class_key(application.class_name)].append(application)
    classes = sorted(groups)
    desks = [(ri, di, desk["capacity"]) for ri, room in enumerate(rooms) for di, desk in enumerate(room["desks"])]
    n = 2 + len(classes) + len(desks)
    source, sink = 0, n - 1
    graph = [[] for _ in range(n)]

    def edge(u, v, capacity):
        graph[u].append([v, capacity, len(graph[v])])
        graph[v].append([u, 0, len(graph[u]) - 1])

    for ci, class_name in enumerate(classes):
        edge(source, 1 + ci, len(groups[class_name]))
        for di in range(len(desks)):
            edge(1 + ci, 1 + len(classes) + di, 1)
    for di, (_, _, capacity) in enumerate(desks):
        edge(1 + len(classes) + di, sink, capacity)

    while True:
        level = [-1] * n
        level[source] = 0
        queue = deque([source])
        while queue:
            u = queue.popleft()
            for v, capacity, _ in graph[u]:
                if capacity and level[v] < 0:
                    level[v] = level[u] + 1
                    queue.append(v)
        if level[sink] < 0:
            break
        position = [0] * n

        def push(u, amount):
            if u == sink:
                return amount
            while position[u] < len(graph[u]):
                link = graph[u][position[u]]
                v, capacity, reverse = link
                if capacity and level[v] == level[u] + 1:
                    sent = push(v, min(amount, capacity))
                    if sent:
                        link[1] -= sent
                        graph[v][reverse][1] += sent
                        return sent
                position[u] += 1
            return 0

        while push(source, len(applications)):
            pass

    assigned_by_desk = defaultdict(list)
    for ci, class_name in enumerate(classes):
        node = 1 + ci
        for v, capacity, _ in graph[node]:
            if 1 + len(classes) <= v < sink and capacity == 0:
                assigned_by_desk[v - 1 - len(classes)].append(groups[class_name].pop(0))
    assignments = []
    for di, (ri, desk_index, _) in enumerate(desks):
        for seat, application in enumerate(assigned_by_desk[di], 1):
            assignments.append({"application_id": application.pk, "room": ri, "desk": desk_index, "seat": seat,
                                "roll_number": application.application_number, "student_name": application.full_name,
                                "class_name": application.class_name})
    unassigned = dict(sorted((class_name or "Class missing", len(items)) for class_name, items in groups.items() if items))
    return assignments, unassigned


def plan_data(plan, applications):
    by_id = {a.pk: a for a in applications}
    occupied = {(a["room"], a["desk"], a["seat"]): a for a in plan.assignments}
    rows = []
    for ri, room in enumerate(plan.rooms):
        for di, desk in enumerate(room["desks"]):
            for seat in range(1, desk["capacity"] + 1):
                assignment = occupied.get((ri, di, seat))
                application = by_id.get(assignment["application_id"]) if assignment else None
                rows.append({"room": room["label"], "desk": desk["label"], "seat": seat,
                             "room_index": ri, "desk_index": di, "application_id": assignment["application_id"] if assignment else None,
                             "roll_number": assignment.get("roll_number") or (application.application_number if application else "") if assignment else "",
                             "student_name": assignment.get("student_name") or (application.full_name if application else "") if assignment else "",
                             "class_name": assignment.get("class_name") or (application.class_name if application else "") if assignment else ""})
    return rows
