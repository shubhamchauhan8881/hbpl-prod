from collections import Counter
import re

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Exam, ExamApplication, ExamCentre, ExamSeatingPlan
from .seating import allocate, class_key, digest, plan_data, roster, roster_digest, seats, validate_assignments, validate_rooms
from .seating_pdf import render_seating_pdf


def exam_centre(exam_id, centre_id):
    exam = get_object_or_404(Exam, pk=exam_id)
    centre = get_object_or_404(ExamCentre, pk=centre_id, is_active=True)
    if not exam.centres.filter(pk=centre.pk).exists():
        raise ValueError("This centre is not configured for the exam.")
    return exam, centre


def plan_response(exam, centre):
    applications = roster(exam, centre)
    draft = ExamSeatingPlan.objects.filter(exam=exam, centre=centre, status="draft").first()
    published = ExamSeatingPlan.objects.filter(exam=exam, centre=centre, status="published").first()
    counts = dict(sorted(Counter(class_key(a.class_name) for a in applications).items()))
    room_layout = draft.rooms if draft else []
    assigned = {item["application_id"] for item in draft.assignments} if draft else set()
    unassigned = dict(sorted(Counter(class_key(a.class_name) for a in applications if a.pk not in assigned).items()))
    unassigned_students = [{"application_id": a.pk, "roll_number": a.application_number, "student_name": a.full_name, "class_name": a.class_name} for a in applications if a.pk not in assigned]
    current = bool(draft and draft.roster_signature == roster_digest(applications) and draft.layout_signature == digest(room_layout))
    return {
        "exam": {"id": exam.pk, "name": exam.name, "date": exam.exam_date},
        "centre": {"id": centre.pk, "name": centre.name},
        "rooms": room_layout, "capacity": len(seats(room_layout)), "desk_count": sum(len(room["desks"]) for room in room_layout),
        "student_count": len(applications), "class_counts": counts, "unassigned": unassigned,
        "unassigned_students": unassigned_students,
        "shortfall_reason": ("Physical seats are insufficient." if len(seats(room_layout)) < len(applications) else
                             "Class rule: each desk can hold only one student from each class.") if unassigned and draft and draft.generated_at else "",
        "draft_rows": plan_data(draft, applications) if draft else [], "draft_current": current,
        "published_at": published.published_at if published else None,
        "generated_at": draft.generated_at if draft else None, "edited_at": draft.edited_at if draft else None,
    }


class StaffSeatingView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request, exam_id, centre_id):
        try:
            exam, centre = exam_centre(exam_id, centre_id)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(plan_response(exam, centre))

    def post(self, request, exam_id, centre_id):
        try:
            exam, centre = exam_centre(exam_id, centre_id)
            action = request.data.get("action")
            with transaction.atomic():
                draft, _ = ExamSeatingPlan.objects.select_for_update().get_or_create(
                    exam=exam, centre=centre, status="draft")
                applications = roster(exam, centre)
                if action == "setup":
                    draft.rooms = validate_rooms(request.data.get("rooms"))
                    draft.edited_by = request.user
                    draft.edited_at = timezone.now()
                    draft.save()
                elif action == "generate":
                    rooms = validate_rooms(draft.rooms)
                    draft.assignments, _ = allocate(rooms, applications)
                    validate_assignments(rooms, draft.assignments, applications)
                    draft.roster_signature = roster_digest(applications)
                    draft.layout_signature = digest(rooms)
                    draft.generated_by = request.user
                    draft.generated_at = timezone.now()
                    draft.save()
                elif action == "assign_roll_range_generate":
                    start = request.data.get("roll_start")
                    end = request.data.get("roll_end")
                    if type(start) is not int or type(end) is not int or start < 1 or end > 1_000_000 or end < start or end - start > 99999:
                        raise ValueError("Enter a valid roll-number range, such as 1 to 300.")
                    if not draft.rooms:
                        raise ValueError("Set up rooms and desks for this centre before assigning a roll-number range.")
                    rooms = validate_rooms(draft.rooms)
                    all_approved = list(ExamApplication.objects.select_for_update().filter(
                        exam=exam, status=ExamApplication.Status.APPROVED,
                    ).exclude(application_number__isnull=True).exclude(application_number=""))
                    selected = []
                    for application in all_approved:
                        match = re.search(r"(\d+)$", application.application_number or "")
                        if match and start <= int(match.group(1)) <= end:
                            selected.append(application)
                    if not selected:
                        raise ValueError("No approved students were found in that roll-number range.")
                    selected_ids = {application.pk for application in selected}
                    already_seated_elsewhere = set()
                    for published_plan in ExamSeatingPlan.objects.filter(exam=exam, status="published").only("assignments"):
                        already_seated_elsewhere.update(
                            item.get("application_id") for item in published_plan.assignments
                            if item.get("application_id") in selected_ids
                        )
                    moving = [application for application in selected if application.centre_id != centre.pk]
                    if already_seated_elsewhere.intersection(application.pk for application in moving):
                        raise ValueError("Some students in this range already have published seats. Update or unpublish those plans before moving them.")
                    changed = [application for application in selected if application.centre_id != centre.pk]
                    if changed:
                        for application in changed:
                            application.centre = centre
                        ExamApplication.objects.bulk_update(changed, ["centre"])
                    applications = roster(exam, centre)
                    draft.assignments, unassigned = allocate(rooms, applications)
                    validate_assignments(rooms, draft.assignments, applications)
                    draft.roster_signature = roster_digest(applications)
                    draft.layout_signature = digest(rooms)
                    draft.generated_by = request.user
                    draft.generated_at = timezone.now()
                    draft.edited_by = request.user
                    draft.edited_at = timezone.now()
                    draft.save()
                    range_result = {
                        "roll_start": start,
                        "roll_end": end,
                        "matched": len(selected),
                        "moved": len(changed),
                        "centre_student_count": len(applications),
                        "unassigned": sum(unassigned.values()),
                    }
                elif action == "move":
                    if not draft.generated_at:
                        raise ValueError("Generate a draft first.")
                    if draft.roster_signature != roster_digest(applications) or draft.layout_signature != digest(draft.rooms):
                        raise ValueError("Roster or room layout changed. Generate a new draft first.")
                    application_id = int(request.data.get("application_id"))
                    target = (int(request.data.get("room")), int(request.data.get("desk")), int(request.data.get("seat")))
                    assignments = [dict(item) for item in draft.assignments]
                    source = next((item for item in assignments if item["application_id"] == application_id), None)
                    occupant = next((item for item in assignments if (item["room"], item["desk"], item["seat"]) == target), None)
                    if application_id not in {a.pk for a in applications}:
                        raise ValueError("Student is not eligible at this centre.")
                    if occupant and occupant is not source and not request.data.get("swap"):
                        raise ValueError("That seat is occupied. Select swap to exchange students.")
                    if occupant and occupant is not source:
                        if source:
                            occupant.update({key: source[key] for key in ("room", "desk", "seat")})
                        else:
                            assignments.remove(occupant)
                    if source:
                        source.update(dict(zip(("room", "desk", "seat"), target)))
                    else:
                        application = next(a for a in applications if a.pk == application_id)
                        assignments.append({"application_id": application_id, "room": target[0], "desk": target[1], "seat": target[2],
                                            "roll_number": application.application_number, "student_name": application.full_name,
                                            "class_name": application.class_name})
                    validate_assignments(draft.rooms, assignments, applications)
                    draft.assignments = assignments
                    draft.edited_by = request.user
                    draft.edited_at = timezone.now()
                    draft.save()
                elif action == "publish":
                    if not draft.generated_at or draft.roster_signature != roster_digest(applications) or draft.layout_signature != digest(draft.rooms):
                        raise ValueError("Roster or room layout changed. Generate a new draft first.")
                    validate_assignments(draft.rooms, draft.assignments, applications, require_all=True)
                    published, _ = ExamSeatingPlan.objects.select_for_update().get_or_create(exam=exam, centre=centre, status="published")
                    published.rooms = draft.rooms
                    published.assignments = draft.assignments
                    published.roster_signature = draft.roster_signature
                    published.layout_signature = draft.layout_signature
                    published.generated_by = draft.generated_by
                    published.generated_at = draft.generated_at
                    published.edited_by = draft.edited_by
                    published.edited_at = draft.edited_at
                    published.published_by = request.user
                    published.published_at = timezone.now()
                    published.save()
                else:
                    raise ValueError("Choose setup, generate, move, or publish.")
        except (TypeError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        response_data = plan_response(exam, centre)
        if action == "assign_roll_range_generate":
            response_data["range_assignment"] = range_result
        return Response(response_data)


class StaffSeatingGenerateAllView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def post(self, request):
        exam = get_object_or_404(Exam, pk=request.data.get("exam_id"))
        outcomes = []
        for centre in exam.centres.filter(is_active=True).order_by("pk"):
            draft = ExamSeatingPlan.objects.filter(exam=exam, centre=centre, status="draft").first()
            if draft and draft.rooms:
                applications = roster(exam, centre)
                draft.assignments, unassigned = allocate(validate_rooms(draft.rooms), applications)
                draft.roster_signature = roster_digest(applications)
                draft.layout_signature = digest(draft.rooms)
                draft.generated_by = request.user
                draft.generated_at = timezone.now()
                draft.save()
                outcomes.append({"centre_id": centre.pk, "centre": centre.name, "seated": len(draft.assignments), "unassigned": unassigned})
        return Response({"centres": outcomes})


class StaffSeatingPDFView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request, exam_id, centre_id, kind):
        if kind not in ("plan", "attendance"):
            return Response({"detail": "Unknown PDF type."}, status=404)
        try:
            exam, centre = exam_centre(exam_id, centre_id)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        status_name = request.query_params.get("status", "draft")
        if status_name not in ("draft", "published"):
            return Response({"detail": "Unknown plan status."}, status=400)
        plan = get_object_or_404(ExamSeatingPlan, exam=exam, centre=centre, status=status_name)
        applications = list(ExamApplication.objects.filter(pk__in=[item["application_id"] for item in plan.assignments]))
        rows = plan_data(plan, applications)
        pdf = render_seating_pdf(exam, centre, plan, kind, rows)
        response = HttpResponse(pdf, content_type="application/pdf")
        filename = f"hbpl-{slugify(exam.name)[:40]}-{slugify(centre.name)[:30]}-{status_name}-{'seating-plan' if kind == 'plan' else 'attendance-sheet'}.pdf"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "private, no-store"
        return response


class MySeatingView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        applications = ExamApplication.objects.filter(student__user=request.user, status=ExamApplication.Status.APPROVED, centre__isnull=False).select_related("exam", "centre")
        data = []
        for application in applications:
            plan = ExamSeatingPlan.objects.filter(exam=application.exam, centre=application.centre, status="published").first()
            if not plan:
                continue
            item = next((item for item in plan.assignments if item["application_id"] == application.pk), None)
            if item:
                room = plan.rooms[item["room"]]
                data.append({"exam": application.exam.name, "roll_number": item.get("roll_number") or application.application_number,
                             "centre": application.centre.name, "room": room["label"],
                             "desk": room["desks"][item["desk"]]["label"], "seat": item["seat"]})
        return Response(data)
