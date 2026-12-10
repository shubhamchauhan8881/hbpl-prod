from datetime import date
from io import BytesIO

from django.contrib.auth.models import User
from pypdf import PdfReader
from rest_framework.test import APITestCase

from .models import Exam, ExamApplication, ExamCentre, ExamSeatingPlan, StudentProfile
from .seating import allocate, seats, validate_assignments


class SeatingPlanTests(APITestCase):
    def setUp(self):
        self.staff = User.objects.create_user("seating_staff", is_staff=True)
        self.exam = Exam.objects.create(name="Seating exam", slug="seating-exam", exam_date=date(2027, 4, 18))
        self.centre = ExamCentre.objects.create(name="North Centre", address="Test address")
        self.other_centre = ExamCentre.objects.create(name="South Centre", address="Test address")
        self.exam.centres.add(self.centre, self.other_centre)
        self.client.force_authenticate(self.staff)

    def student(self, number, class_name, centre=None):
        user = User.objects.create_user(f"seat_{number}")
        profile = StudentProfile.objects.create(user=user)
        application = ExamApplication.objects.create(
            exam=self.exam, centre=centre or self.centre, student=profile,
            application_number=f"SEAT-{number:04d}", full_name=f"Candidate {number}",
            class_name=str(class_name), status=ExamApplication.Status.APPROVED,
        )
        return application

    def url(self, centre=None):
        return f"/api/v1/staff/seating/{self.exam.pk}/{(centre or self.centre).pk}/"

    def post(self, action, centre=None, **fields):
        return self.client.post(self.url(centre), {"action": action, **fields}, format="json")

    def test_192_capacity_and_class_limit_block_publication(self):
        for number in range(55):
            self.student(number, 5)
        rooms = [{"label": f"Room {index+1}", "desks": [
            {"label": f"Desk {desk+1}", "capacity": 3 if index < 4 and desk < 2 else 4}
            for desk in range(5)]} for index in range(10)]
        self.assertEqual(len(seats(rooms)), 192)
        self.assertEqual(self.post("setup", rooms=rooms).status_code, 200)
        generated = self.post("generate")
        self.assertEqual(generated.status_code, 200, generated.data)
        self.assertEqual(generated.data["capacity"], 192)
        self.assertEqual(generated.data["desk_count"], 50)
        self.assertEqual(generated.data["unassigned"], {"5": 5})
        self.assertEqual(sum(bool(row["application_id"]) for row in generated.data["draft_rows"]), 50)
        self.assertEqual(self.post("publish").status_code, 400)

    def test_multiple_centres_mixed_desks_swap_visibility_and_pdf(self):
        first = self.student(1, 5)
        second = self.student(2, 6)
        other = self.student(3, 5, self.other_centre)
        rooms = [{"label": "A", "desks": [{"label": "One", "capacity": 3}, {"label": "Two", "capacity": 4}]}]
        self.assertEqual(self.post("setup", rooms=rooms).status_code, 200)
        self.assertEqual(self.post("setup", self.other_centre, rooms=rooms).status_code, 200)
        all_result = self.client.post("/api/v1/staff/seating/generate-all/", {"exam_id": self.exam.pk}, format="json")
        self.assertEqual(len(all_result.data["centres"]), 2)
        draft = ExamSeatingPlan.objects.get(exam=self.exam, centre=self.centre, status="draft")
        self.assertEqual({item["application_id"] for item in draft.assignments}, {first.pk, second.pk})
        self.assertEqual({item["application_id"] for item in ExamSeatingPlan.objects.get(exam=self.exam, centre=self.other_centre, status="draft").assignments}, {other.pk})
        positions = {item["application_id"]: item for item in draft.assignments}
        target = positions[second.pk]
        self.assertEqual(self.post("move", application_id=first.pk, room=target["room"], desk=target["desk"], seat=target["seat"]).status_code, 400)
        moved = self.post("move", application_id=first.pk, room=target["room"], desk=target["desk"], seat=target["seat"], swap=True)
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertEqual(self.post("publish").status_code, 200)
        self.assertEqual(self.post("publish", self.other_centre).status_code, 200)
        pdf = self.client.get(f"/api/v1/staff/seating/{self.exam.pk}/{self.centre.pk}/pdf/attendance/?status=published")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(len(PdfReader(BytesIO(pdf.content)).pages), 1)
        self.assertIn(first.application_number, PdfReader(BytesIO(pdf.content)).pages[0].extract_text())
        first.full_name = "Updated Candidate"
        first.save(update_fields=["full_name"])
        saved_pdf = self.client.get(f"/api/v1/staff/seating/{self.exam.pk}/{self.centre.pk}/pdf/plan/?status=published")
        saved_text = PdfReader(BytesIO(saved_pdf.content)).pages[0].extract_text()
        self.assertIn("Candidate 1", saved_text)
        self.assertNotIn("Updated Candidate", saved_text)
        changed_rooms = [{"label": "Revised Room", "desks": rooms[0]["desks"]}]
        self.assertEqual(self.post("setup", rooms=changed_rooms).status_code, 200)
        draft_pdf = self.client.get(f"/api/v1/staff/seating/{self.exam.pk}/{self.centre.pk}/pdf/plan/?status=draft")
        self.assertIn("Revised Room", PdfReader(BytesIO(draft_pdf.content)).pages[0].extract_text())
        published_pdf = self.client.get(f"/api/v1/staff/seating/{self.exam.pk}/{self.centre.pk}/pdf/plan/?status=published")
        self.assertIn("A", PdfReader(BytesIO(published_pdf.content)).pages[0].extract_text())
        self.assertNotIn("Revised Room", PdfReader(BytesIO(published_pdf.content)).pages[0].extract_text())
        self.client.force_authenticate(first.student.user)
        mine = self.client.get("/api/v1/seating/")
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(len(mine.data), 1)
        self.assertEqual(mine.data[0]["roll_number"], first.application_number)
        self.assertEqual(self.client.get(f"/api/v1/staff/seating/{self.exam.pk}/{self.centre.pk}/pdf/plan/").status_code, 403)
        self.assertEqual(self.client.get(self.url()).status_code, 403)
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.get("/api/v1/seating/").status_code, (401, 403))

    def test_invalid_same_class_move_and_stale_roster_preserve_published(self):
        first = self.student(10, 5)
        second = self.student(11, 5)
        third = self.student(12, 6)
        rooms = [{"label": "A", "desks": [{"label": "One", "capacity": 3}, {"label": "Two", "capacity": 3}]}]
        self.post("setup", rooms=rooms)
        generated = self.post("generate")
        self.assertEqual(generated.status_code, 200)
        rows = generated.data["draft_rows"]
        first_row = next(row for row in rows if row["application_id"] == first.pk)
        target_seat = next(row["seat"] for row in rows if row["room_index"] == first_row["room_index"] and row["desk_index"] == first_row["desk_index"] and row["application_id"] is None)
        invalid = self.post("move", application_id=second.pk, room=first_row["room_index"], desk=first_row["desk_index"], seat=target_seat)
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.post("publish").status_code, 200)
        published = ExamSeatingPlan.objects.get(exam=self.exam, centre=self.centre, status="published")
        previous = list(published.assignments)
        self.student(13, 7)
        self.assertEqual(self.post("publish").status_code, 400)
        published.refresh_from_db()
        self.assertEqual(published.assignments, previous)
        self.client.force_authenticate(first.student.user)
        self.assertEqual(len(self.client.get("/api/v1/seating/").data), 1)

    def test_invalid_same_class_swap_is_rejected(self):
        first = self.student(20, 5)
        second = self.student(21, 5)
        third = self.student(22, 6)
        rooms = [{"label": "A", "desks": [{"label": "One", "capacity": 2}, {"label": "Two", "capacity": 2}]}]
        self.post("setup", rooms=rooms)
        generated = self.post("generate")
        positions = {row["application_id"]: row for row in generated.data["draft_rows"] if row["application_id"]}
        class_five_on_other_desk = next(row for pk, row in positions.items() if pk in (first.pk, second.pk) and row["desk_index"] != positions[third.pk]["desk_index"])
        response = self.post("move", application_id=third.pk, room=class_five_on_other_desk["room_index"], desk=class_five_on_other_desk["desk_index"], seat=class_five_on_other_desk["seat"], swap=True)
        self.assertEqual(response.status_code, 400)

    def test_class_label_variants_share_the_same_desk_limit(self):
        applications = [self.student(30, "5"), self.student(31, "Class 5")]
        rooms = [{"label": "A", "desks": [{"label": "One", "capacity": 4}]}]
        assignments, unassigned = allocate(rooms, applications)
        self.assertEqual(len(assignments), 1)
        self.assertEqual(unassigned, {"5": 1})
        self.assertTrue(validate_assignments(rooms, assignments, applications))

    def test_changed_room_layout_blocks_publication_until_regenerated(self):
        self.student(40, 5)
        rooms = [{"label": "A", "desks": [{"label": "One", "capacity": 2}]}]
        self.post("setup", rooms=rooms)
        self.assertEqual(self.post("generate").status_code, 200)
        rooms[0]["desks"][0]["capacity"] = 3
        self.assertEqual(self.post("setup", rooms=rooms).status_code, 200)
        self.assertEqual(self.post("publish").status_code, 400)
        self.assertEqual(self.post("generate").status_code, 200)
        self.assertEqual(self.post("publish").status_code, 200)
