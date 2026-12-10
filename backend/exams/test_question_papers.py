from io import BytesIO
from zipfile import ZipFile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook
from pypdf import PdfReader
from rest_framework.test import APIClient

from .models import Exam, ExamQuestionPaper


ROOT = "/api/v1/staff/question-papers/"


def questions(count=50, section="Mathematics"):
    return [{"section": section, "question": "सही उत्तर चुनिए" if i == 15 else f"Sample question {i + 1}",
             "a": "One", "b": "Two", "c": "Three", "d": "Four", "correct": "B", "marks": "2"} for i in range(count)]


class QuestionPaperTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("paper_staff", is_staff=True)
        self.student = User.objects.create_user("paper_student")
        self.exam = Exam.objects.create(name="General Aptitude Competition 2027", slug="test-aptitude-2027", allowed_classes=[5, 6])
        self.client = APIClient()
        self.client.force_authenticate(self.staff)

    def draft(self, class_name="5", rows=None):
        response = self.client.post(ROOT, {"exam_id": self.exam.pk, "class_name": class_name}, format="json")
        self.assertIn(response.status_code, (200, 201), response.data)
        pk = response.data["id"]
        saved = self.client.put(f"{ROOT}{pk}/", {"paper_code": f"GAC27-C{class_name}", "duration_minutes": 90,
            "marks_per_question": "2", "negative_marking": "0", "instructions": "Select one answer.",
            "questions": questions() if rows is None else rows}, format="json")
        self.assertEqual(saved.status_code, 200, saved.data)
        return pk

    def test_class5_pair_finalization_second_class_zip_and_student_denial(self):
        pk5 = self.draft()
        paper_pdf = self.client.get(f"{ROOT}{pk5}/pdf/paper/")
        omr_pdf = self.client.get(f"{ROOT}{pk5}/pdf/omr/")
        self.assertEqual(paper_pdf.status_code, 200)
        self.assertEqual(omr_pdf.status_code, 200)
        paper = PdfReader(BytesIO(paper_pdf.content))
        omr = PdfReader(BytesIO(omr_pdf.content))
        self.assertEqual(len(omr.pages), 1)
        self.assertEqual(round(float(omr.pages[0].mediabox.width)), 595)
        self.assertIn("50 Questions", omr.pages[0].extract_text())
        self.assertIn("GAC27-C5", paper.pages[0].extract_text())
        self.assertNotIn("Staff answer key", paper.pages[0].extract_text())
        self.assertEqual(self.client.post(f"{ROOT}{pk5}/finalize/").status_code, 200)
        self.assertEqual(self.client.put(f"{ROOT}{pk5}/", {}, format="json").status_code, 409)
        partial_archive = self.client.post(f"{ROOT}zip/", {"exam_id": self.exam.pk, "classes": ["5", "6"]}, format="json")
        self.assertEqual(partial_archive.status_code, 200)
        with ZipFile(BytesIO(partial_archive.content)) as data:
            self.assertIn("Class 6: no finalized paper", data.read("manifest.txt").decode())
            self.assertEqual(len([name for name in data.namelist() if name.endswith(".pdf")]), 2)
        pk6 = self.draft("6", questions(12, "Science"))
        self.client.post(f"{ROOT}{pk6}/finalize/")
        archive = self.client.post(f"{ROOT}zip/", {"exam_id": self.exam.pk, "classes": ["5", "6"]}, format="json")
        self.assertEqual(archive.status_code, 200)
        with ZipFile(BytesIO(archive.content)) as data:
            names = data.namelist()
            self.assertEqual(len([name for name in names if name.endswith(".pdf")]), 4)
            self.assertTrue(any("class-6" in name and "omr" in name for name in names))
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(f"{ROOT}{pk5}/pdf/paper/").status_code, 403)
        self.assertEqual(self.client.get(f"{ROOT}{pk5}/pdf/key/").status_code, 403)
        self.assertEqual(self.client.post(f"{ROOT}zip/", {"exam_id": self.exam.pk, "classes": ["5"]}, format="json").status_code, 403)

    def test_invalid_excel_rows_incomplete_class_and_omr_limit(self):
        book = Workbook(); sheet = book.active
        sheet.append(["Section", "Question", "Option A", "Option B", "Option C", "Option D", "Correct Option", "Marks"])
        sheet.append(["Math", "Question", "A", "B", "C", "D", "Z", 2])
        file = BytesIO(); book.save(file)
        response = self.client.post(f"{ROOT}import/", {"file": SimpleUploadedFile("questions.xlsx", file.getvalue())})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["errors"][0]["row"], 2)
        self.assertEqual(response.data["questions"], [])
        pk = self.draft(rows=questions(51))
        self.assertEqual(self.client.get(f"{ROOT}{pk}/pdf/omr/").status_code, 400)
        self.assertEqual(self.client.post(f"{ROOT}{pk}/finalize/").status_code, 400)
        self.assertEqual(self.client.post(f"{ROOT}zip/", {"exam_id": self.exam.pk, "classes": ["5", "6"]}, format="json").status_code, 400)
        self.assertEqual(ExamQuestionPaper.objects.get(pk=pk).status, "draft")
