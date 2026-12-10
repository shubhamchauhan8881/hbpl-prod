from io import BytesIO
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from pypdf import PdfWriter
from rest_framework.test import APITestCase

from .models import Exam, ExamApplication, ExamResult, StudentProfile


def sample_pdf():
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.write(output)
    return output.getvalue()


class MarksOMRTests(APITestCase):
    def setUp(self):
        self.omr_storage = ExamResult._meta.get_field("omr_file").storage
        self.original_omr_location = self.omr_storage.location
        self.omr_directory = TemporaryDirectory()
        self.omr_storage.location = self.omr_directory.name
        self.addCleanup(self.omr_directory.cleanup)
        self.addCleanup(setattr, self.omr_storage, "location", self.original_omr_location)
        self.staff = User.objects.create_user("marks_staff", password="test", is_staff=True)
        self.students = [User.objects.create_user(f"marks_student_{index}", password="test") for index in range(3)]
        self.exam = Exam.objects.create(name="Marks test", slug="marks-test", fee=0)
        self.other_exam = Exam.objects.create(name="Other exam", slug="other-marks-test", fee=0)
        self.applications = []
        for index, user in enumerate(self.students):
            profile = StudentProfile.objects.create(user=user, class_name="10" if index < 2 else "11", school_name="North School" if index != 1 else "West School")
            self.applications.append(ExamApplication.objects.create(
                exam=self.exam if index != 2 else self.other_exam,
                student=profile, status=ExamApplication.Status.APPROVED,
                application_number=f"MARKS-{index}", full_name=f"Sample Student {index}",
                class_name="10" if index < 2 else "11", school_name=profile.school_name,
            ))
        self.client.force_authenticate(self.staff)

    def upload_data(self, application, pdf=None, marks="72", mode="preview"):
        template = self.client.get(f"/api/v1/staff/applications/marks-omr/template/?exam={self.exam.pk}&class=10&school={application.school_name}")
        self.assertEqual(template.status_code, 200)
        workbook = load_workbook(BytesIO(template.content))
        sheet = workbook.active
        sheet.cell(2, 4, 100)
        sheet.cell(2, 5, marks)
        sheet.cell(2, 6, 1)
        sheet.cell(2, 8, "Yes")
        output = BytesIO()
        workbook.save(output)
        return {
            "exam_id": str(self.exam.pk), "class_name": "10", "school": application.school_name,
            "mode": mode,
            "workbook": SimpleUploadedFile("marks.xlsx", output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "files": [SimpleUploadedFile(f"{application.application_number}.pdf", pdf if pdf is not None else sample_pdf(), content_type="application/pdf")],
        }

    def test_bulk_preview_save_retry_and_private_student_download(self):
        application = self.applications[0]
        url = "/api/v1/staff/applications/marks-omr/bulk/"
        preview = self.client.post(url, self.upload_data(application), format="multipart")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.data["ready"], 1)
        self.assertEqual(ExamResult.objects.count(), 0)
        saved = self.client.post(url, self.upload_data(application, mode="save"), format="multipart")
        self.assertEqual(saved.data["saved"], 1)
        result = ExamResult.objects.get(application=application)
        self.assertEqual(result.obtained_marks, 72)
        self.assertFalse(application.results_published)
        self.assertTrue(result.omr_file.name.startswith("exam/omr/"))
        self.assertTrue(str(result.omr_file.path).startswith(self.omr_directory.name))
        first_name = result.omr_file.name
        retry = self.client.post(url, self.upload_data(application, mode="save"), format="multipart")
        result.refresh_from_db()
        self.assertEqual(retry.data["saved"], 1)
        self.assertEqual(ExamResult.objects.filter(application=application).count(), 1)
        self.assertEqual(result.omr_file.name, first_name)

        self.client.force_authenticate(application.student.user)
        self.assertEqual(self.client.get(f"/api/v1/results/{result.pk}/omr/").status_code, 404)
        self.client.force_authenticate(self.staff)
        publish = self.client.post("/api/v1/staff/applications/publish/", {"document": "results", "application_ids": [application.pk]}, format="json")
        self.assertEqual(publish.data["published"], 1)
        self.client.force_authenticate(application.student.user)
        listing = self.client.get("/api/v1/results/")
        self.assertEqual(str(listing.data[0]["obtained_marks"]), "72.00")
        copy = self.client.get(f"/api/v1/results/{result.pk}/omr/")
        self.assertEqual(copy.status_code, 200)
        self.assertTrue(b"".join(copy.streaming_content).startswith(b"%PDF"))
        self.client.force_authenticate(self.students[1])
        self.assertEqual(self.client.get(f"/api/v1/results/{result.pk}/omr/").status_code, 404)

    def test_rejected_bulk_and_individual_correction_wait_for_publish(self):
        application = self.applications[0]
        url = "/api/v1/staff/applications/marks-omr/bulk/"
        self.client.post(url, self.upload_data(application, mode="save"), format="multipart")
        result = ExamResult.objects.get(application=application)
        original_file = result.omr_file.name
        rejected = self.client.post(url, self.upload_data(application, pdf=b"not pdf", mode="save"), format="multipart")
        self.assertEqual(rejected.data["saved"], 0)
        result.refresh_from_db()
        self.assertEqual(result.omr_file.name, original_file)
        self.assertEqual(result.obtained_marks, 72)
        self.client.post("/api/v1/staff/applications/publish/", {"document": "results", "application_ids": [application.pk]}, format="json")
        individual = self.client.post(f"/api/v1/staff/applications/{application.pk}/marks-omr/", {"obtained_marks": "80"}, format="json")
        self.assertEqual(individual.status_code, 200)
        self.assertTrue(individual.data["staged"])
        result.refresh_from_db()
        self.assertEqual(result.obtained_marks, 72)
        self.assertEqual(result.pending_data["obtained_marks"], "80.00")
        self.client.force_authenticate(application.student.user)
        self.assertEqual(str(self.client.get("/api/v1/results/").data[0]["obtained_marks"]), "72.00")
        self.client.force_authenticate(self.staff)
        published = self.client.post("/api/v1/staff/applications/publish/", {"document": "results", "application_ids": [application.pk]}, format="json")
        self.assertEqual(published.data["corrected"], 1)
        result.refresh_from_db()
        self.assertEqual(result.obtained_marks, 80)
        self.assertEqual(result.omr_file.name, original_file)
        self.assertEqual(result.pending_data, {})
        legacy_edit = self.client.patch(f"/api/v1/staff/exam-results/{result.pk}/", {"obtained_marks": "84"}, format="json")
        self.assertEqual(legacy_edit.status_code, 200)
        result.refresh_from_db()
        self.assertEqual(result.obtained_marks, 80)
        self.assertEqual(result.pending_data["obtained_marks"], "84.00")

    def test_wrong_exam_and_duplicate_files_are_rejected(self):
        application = self.applications[0]
        data = self.upload_data(application)
        data["files"] = [
            SimpleUploadedFile("MARKS-0.pdf", sample_pdf(), content_type="application/pdf"),
            SimpleUploadedFile("marks-0.PDF", sample_pdf(), content_type="application/pdf"),
        ]
        preview = self.client.post("/api/v1/staff/applications/marks-omr/bulk/", data, format="multipart")
        self.assertEqual(preview.data["ready"], 0)
        self.assertTrue(preview.data["file_errors"])
        self.assertEqual(ExamResult.objects.count(), 0)
        wrong_exam = self.upload_data(application)
        workbook = load_workbook(BytesIO(wrong_exam["workbook"].read()))
        workbook.active.cell(2, 1, self.applications[2].application_number)
        workbook.active.cell(2, 2, self.applications[2].full_name)
        output = BytesIO(); workbook.save(output)
        wrong_exam["workbook"] = SimpleUploadedFile("wrong.xlsx", output.getvalue())
        wrong_exam["files"] = [SimpleUploadedFile("MARKS-2.pdf", sample_pdf())]
        response = self.client.post("/api/v1/staff/applications/marks-omr/bulk/", wrong_exam, format="multipart")
        self.assertIn("different exam", " ".join(response.data["rows"][0]["errors"]))

        user = User.objects.create_user("wrong_class_student", password="test")
        profile = StudentProfile.objects.create(user=user, class_name="11", school_name="North School")
        other_class = ExamApplication.objects.create(
            exam=self.exam, student=profile, status=ExamApplication.Status.APPROVED,
            application_number="MARKS-WRONG-CLASS", full_name="Wrong Class Sample",
            class_name="11", school_name="North School",
        )
        wrong_class = self.upload_data(application)
        workbook = load_workbook(BytesIO(wrong_class["workbook"].read()))
        workbook.active.cell(2, 1, other_class.application_number)
        workbook.active.cell(2, 2, other_class.full_name)
        output = BytesIO(); workbook.save(output)
        wrong_class["workbook"] = SimpleUploadedFile("wrong-class.xlsx", output.getvalue())
        wrong_class["files"] = [SimpleUploadedFile("MARKS-WRONG-CLASS.pdf", sample_pdf())]
        response = self.client.post("/api/v1/staff/applications/marks-omr/bulk/", wrong_class, format="multipart")
        self.assertIn("different class", " ".join(response.data["rows"][0]["errors"]))

        zip_data = BytesIO()
        with ZipFile(zip_data, "w") as archive:
            archive.writestr("MARKS-0.pdf", sample_pdf())
        zipped = self.upload_data(application)
        zipped["files"] = [SimpleUploadedFile("copies.zip", zip_data.getvalue())]
        self.assertEqual(self.client.post("/api/v1/staff/applications/marks-omr/bulk/", zipped, format="multipart").data["ready"], 1)

        duplicate_rows = self.upload_data(application)
        workbook = load_workbook(BytesIO(duplicate_rows["workbook"].read()))
        for col in range(1, 10):
            workbook.active.cell(3, col, workbook.active.cell(2, col).value)
        output = BytesIO(); workbook.save(output)
        duplicate_rows["workbook"] = SimpleUploadedFile("duplicates.xlsx", output.getvalue())
        response = self.client.post("/api/v1/staff/applications/marks-omr/bulk/", duplicate_rows, format="multipart")
        self.assertEqual(response.data["ready"], 0)
        self.client.force_authenticate(self.students[0])
        self.assertEqual(self.client.get(f"/api/v1/staff/applications/marks-omr/template/?exam={self.exam.pk}&class=10").status_code, 403)

    def test_individual_pdf_replacement_requires_confirmation_and_stages_when_published(self):
        application = self.applications[0]
        self.client.post("/api/v1/staff/applications/marks-omr/bulk/", self.upload_data(application, mode="save"), format="multipart")
        result = ExamResult.objects.get(application=application)
        original = result.omr_file.name
        with result.omr_file.open("rb") as stored:
            original_data = stored.read()
        url = f"/api/v1/staff/applications/{application.pk}/marks-omr/"
        rejected = self.client.post(url, {"file": SimpleUploadedFile("new.pdf", b"invalid")}, format="multipart")
        self.assertEqual(rejected.status_code, 400)
        result.refresh_from_db()
        self.assertEqual(result.omr_file.name, original)
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        output = BytesIO(); writer.write(output)
        replacement = output.getvalue()
        unconfirmed = self.client.post(url, {"file": SimpleUploadedFile("new.pdf", replacement)}, format="multipart")
        self.assertEqual(unconfirmed.status_code, 400)
        self.client.post("/api/v1/staff/applications/publish/", {"document": "results", "application_ids": [application.pk]}, format="json")
        staged = self.client.post(url, {"file": SimpleUploadedFile("new.pdf", replacement), "confirm_replace": "true"}, format="multipart")
        self.assertEqual(staged.status_code, 200)
        result.refresh_from_db()
        self.assertEqual(result.omr_file.name, original)
        self.assertTrue(result.pending_omr_file)
        self.client.force_authenticate(application.student.user)
        before = self.client.get(f"/api/v1/results/{result.pk}/omr/")
        self.assertEqual(b"".join(before.streaming_content), original_data)
        self.client.force_authenticate(self.staff)
        publish = self.client.post("/api/v1/staff/applications/publish/", {"document": "results", "application_ids": [application.pk]}, format="json")
        self.assertEqual(publish.data["corrected"], 1)
        result.refresh_from_db()
        self.assertNotEqual(result.omr_file.name, original)
        self.assertEqual(result.omr_uploaded_by, self.staff)
