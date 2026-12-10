from datetime import date
from io import BytesIO
from types import SimpleNamespace

from django.test import SimpleTestCase
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4, landscape

from .seating import plan_data
from .seating_pdf import render_seating_pdf


class SeatingPDFTests(SimpleTestCase):
    def setUp(self):
        self.exam = SimpleNamespace(name="General Aptitude Competition 2027", exam_date=date(2027, 4, 18))
        self.centre = SimpleNamespace(name="North Examination Centre")

    def plan(self, rooms, assignments, status="draft"):
        return SimpleNamespace(rooms=rooms, assignments=assignments, status=status)

    def assignment(self, number, room, desk, seat, class_name="5", long=False):
        return {"application_id": number, "room": room, "desk": desk, "seat": seat,
                "roll_number": ("HBPL27-VERY-LONG-ROLL-NUMBER-" if long else "HBPL27-") + f"{number:05d}",
                "student_name": ("Candidate with a long full name that must wrap within the seating table " if long else "Candidate ") + str(number),
                "class_name": class_name}

    def test_normal_mixed_room_and_empty_room(self):
        rooms = [
            {"label": "Room A", "desks": [{"label": "Desk 1", "capacity": 3}, {"label": "Desk 2", "capacity": 4}]},
            {"label": "Room Empty", "desks": [{"label": "Desk 1", "capacity": 4}]},
        ]
        assignments = [self.assignment(1, 0, 0, 1, "5", True), self.assignment(2, 0, 0, 2, "6"), self.assignment(3, 0, 1, 1, "7")]
        plan = self.plan(rooms, assignments)
        rows = plan_data(plan, [])
        seating = PdfReader(BytesIO(render_seating_pdf(self.exam, self.centre, plan, "plan", rows)))
        attendance = PdfReader(BytesIO(render_seating_pdf(self.exam, self.centre, plan, "attendance", rows)))
        self.assertEqual(len(seating.pages), 2)
        self.assertEqual(len(attendance.pages), 2)
        self.assertAlmostEqual(float(seating.pages[0].mediabox.width), landscape(A4)[0], places=1)
        self.assertAlmostEqual(float(attendance.pages[0].mediabox.height), landscape(A4)[1], places=1)
        first = seating.pages[0].extract_text()
        self.assertIn("Capacity  7     Assigned  3     Vacant  4", first)
        self.assertIn("Desk 1  |  3 seats", first)
        self.assertIn("Desk 2  |  4 seats", first)
        self.assertIn("HBPL27-VERY-LONG-ROLL-NUMBER-00001", first.replace("\n", ""))
        self.assertIn("Vacant", first)
        self.assertIn("No students assigned to this room.", seating.pages[1].extract_text())
        roster = attendance.pages[0].extract_text()
        self.assertIn("Student Signature", roster.title())
        self.assertIn("Total Present", roster)
        self.assertNotIn("\nVacant\n", roster)
        self.assertIn("Capacity  7     Assigned  3     Vacant  4", roster)
        for assignment in assignments:
            self.assertIn(assignment["roll_number"], first.replace("\n", ""))
            self.assertIn(assignment["roll_number"], roster.replace("\n", ""))

    def test_normal_five_desk_room_fits_one_page_and_large_room_continues(self):
        normal = {"label": "Normal", "desks": [{"label": f"Desk {index+1}", "capacity": 4} for index in range(5)]}
        large = {"label": "Large", "desks": [{"label": f"Desk {index+1}", "capacity": 4} for index in range(12)]}
        assignments = [self.assignment(index + 1, 0, index // 4, index % 4 + 1, str(index % 4 + 5)) for index in range(20)]
        assignments += [self.assignment(index + 101, 1, index // 4, index % 4 + 1, str(index % 4 + 5)) for index in range(48)]
        plan = self.plan([normal, large], assignments, "published")
        rows = plan_data(plan, [])
        seating = PdfReader(BytesIO(render_seating_pdf(self.exam, self.centre, plan, "plan", rows)))
        attendance = PdfReader(BytesIO(render_seating_pdf(self.exam, self.centre, plan, "attendance", rows)))
        self.assertGreater(len(seating.pages), 2)
        self.assertGreater(len(attendance.pages), 2)
        self.assertIn("Normal", seating.pages[0].extract_text())
        self.assertIn("Large", seating.pages[1].extract_text())
        for page in seating.pages[1:]:
            text = page.extract_text()
            self.assertIn("Large", text)
            self.assertIn("ROLL NUMBER", text)
            self.assertIn("Published", text)
        self.assertIn("Total Absent", attendance.pages[-1].extract_text())
        self.assertIn("Page", attendance.pages[-1].extract_text())
