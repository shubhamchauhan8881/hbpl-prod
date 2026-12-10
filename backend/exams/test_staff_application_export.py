from io import BytesIO

from django.contrib.auth.models import User
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from .models import Exam, ExamApplication, ExamResult, StudentProfile


class StaffApplicationFilterExportTests(APITestCase):
    def setUp(self):
        staff = User.objects.create_user("export_staff", password="test", is_staff=True)
        self.client.force_authenticate(staff)
        self.exam = Exam.objects.create(name="Export test", slug="export-test", fee=0)
        records = [
            ("10", "North  School"),
            ("10", " north school "),
            ("11", "NORTH SCHOOL"),
            ("10", "West School"),
            ("11", "West School"),
            ("", ""),
        ]
        self.applications = []
        for index, (class_name, school_name) in enumerate(records):
            user = User.objects.create_user(f"export_student_{index}", password="test")
            profile = StudentProfile.objects.create(user=user, class_name="10", school_name="North School")
            application = ExamApplication.objects.create(
                exam=self.exam, student=profile, status=ExamApplication.Status.APPROVED,
                application_number=f"TST-EXPORT-{index}",
                full_name='=HYPERLINK("https://invalid.example")' if index == 0 else f"Sample {index}",
                class_name=class_name, school_name=school_name, phone="+911234567890",
                email=f"sample{index}@invalid.example",
            )
            self.applications.append(application)

    def test_filters_options_and_export_cover_every_page(self):
        base = "/api/v1/staff/applications/"
        scope = "search=TST-EXPORT"
        self.assertEqual(self.client.get(f"{base}?{scope}&class=10").data["count"], 4)
        self.assertEqual(self.client.get(f"{base}?{scope}&school=North+School").data["count"], 4)
        combined = f"{scope}&class=10&school=North+School"
        first = self.client.get(f"{base}?{combined}&page_size=2")
        second = self.client.get(f"{base}?{combined}&page_size=2&page=2")
        self.assertEqual(first.data["count"], 3)
        self.assertEqual(len(first.data["results"]), 2)
        self.assertEqual(len(second.data["results"]), 1)
        options = self.client.get(f"{base}filter-options/?{scope}").data
        self.assertEqual(len(options["schools"]), 2)
        self.assertEqual(options["classes"], ["10", "11"])

        response = self.client.get(f"{base}export/?{combined}")
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        rows = list(workbook.active.rows)
        self.assertEqual(len(rows) - 1, first.data["count"])
        self.assertEqual(len(rows[0]), 16)
        self.assertNotIn("Aadhaar", " ".join(cell.value for cell in rows[0]))
        self.assertTrue(all(row[0].data_type == "s" and row[7].data_type == "s" for row in rows[1:]))
        self.assertEqual(rows[-1][0].value[:11], "TST-EXPORT-")
        self.assertEqual(rows[-1][1].data_type, "s")
        self.assertTrue(rows[-1][1].value.startswith("=HYPERLINK"))
        self.assertEqual(self.client.get(f"{base}?{scope}&class=99").data["count"], 0)
        empty = load_workbook(BytesIO(self.client.get(f"{base}export/?{scope}&class=99").content), read_only=True)
        self.assertEqual(len(list(empty.active.rows)), 1)

        self.client.force_authenticate(self.applications[0].student.user)
        self.assertEqual(self.client.get(f"{base}export/?{scope}").status_code, 403)

    def test_publish_all_keeps_current_school_scope(self):
        for application in (self.applications[0], self.applications[3]):
            ExamResult.objects.create(exam=self.exam, application=application)
        response = self.client.post(
            "/api/v1/staff/applications/publish/",
            {"document": "results", "exam_id": self.exam.pk, "school": "North School"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.applications[0].refresh_from_db()
        self.applications[3].refresh_from_db()
        self.assertTrue(self.applications[0].results_published)
        self.assertFalse(self.applications[3].results_published)
