from datetime import date

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from api.models import ExamRegistration
from exams.models import Exam, ExamApplication, ExamResult, StudentProfile


class PublicResultLookupTests(APITestCase):
    url = "/api/exam/results/lookup/"
    dob = date(2010, 4, 18)

    def setUp(self):
        exam = Exam.objects.create(name="Lookup exam", slug="lookup-exam", fee=0)
        student = StudentProfile.objects.create(user=User.objects.create_user("lookup_student"))
        self.application = ExamApplication.objects.create(
            exam=exam, student=student, application_number="HBPL27-00001",
            full_name="Test Candidate", date_of_birth=self.dob,
            status=ExamApplication.Status.APPROVED, results_published=True,
        )
        self.result = ExamResult.objects.create(
            exam=exam, application=self.application, roll_number="HBPL27-00001",
            total_marks=100, obtained_marks=76,
        )

    def lookup(self, identifier="HBPL27-00001", dob="2010-04-18"):
        return self.client.post(self.url, {"roll_number": identifier, "date_of_birth": dob}, format="json")

    def test_issued_identifier_and_iso_dob_find_published_result(self):
        response = self.lookup()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["source"], "application")
        self.assertEqual(response.data["roll_number"], "HBPL27-00001")
        self.assertEqual(str(response.data["marks_obtained"]), "76.00")

    def test_wrong_dob_unpublished_and_missing_result_are_generic(self):
        self.assertEqual(self.lookup(dob="2010-04-19").status_code, 404)
        self.application.results_published = False
        self.application.save(update_fields=["results_published"])
        self.assertEqual(self.lookup().status_code, 404)
        self.application.results_published = True
        self.application.save(update_fields=["results_published"])
        self.result.obtained_marks = None
        self.result.save(update_fields=["obtained_marks"])
        self.assertEqual(self.lookup().status_code, 404)
        self.result.delete()
        response = self.lookup()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(list(response.data), ["detail"])

    def test_ambiguous_identifier_exposes_no_data(self):
        second = StudentProfile.objects.create(user=User.objects.create_user("lookup_other"))
        ExamApplication.objects.create(
            exam=self.application.exam, student=second, application_number="hbpl27-00001",
            full_name="Other Candidate", date_of_birth=self.dob,
            status=ExamApplication.Status.APPROVED, results_published=True,
        )
        response = self.lookup()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(list(response.data), ["detail"])

    def test_legacy_roll_lookup_still_works_and_collision_is_rejected(self):
        legacy = ExamRegistration.objects.create(
            full_name="Legacy Candidate", phone="0000000000", date_of_birth=self.dob,
            roll_number="LEGACY-001", result_status=ExamRegistration.ResultStatus.PUBLISHED,
        )
        response = self.lookup("LEGACY-001")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["roll_number"], legacy.roll_number)
        legacy.roll_number = "HBPL27-00001"
        legacy.save(update_fields=["roll_number"])
        self.assertEqual(self.lookup().status_code, 404)

    def test_public_document_requests_require_matching_dob_and_publication(self):
        payload = {"application_number": "HBPL27-00001", "date_of_birth": "2010-04-19"}
        for document in ("admit-card", "certificate"):
            response = self.client.post(f"/api/v1/public/application-documents/{document}/", payload, format="json")
            self.assertEqual(response.status_code, 404)
        self.application.admit_card_published = False
        self.application.results_published = False
        self.application.save(update_fields=["admit_card_published", "results_published"])
        payload["date_of_birth"] = "2010-04-18"
        for document in ("admit-card", "certificate"):
            response = self.client.post(f"/api/v1/public/application-documents/{document}/", payload, format="json")
            self.assertEqual(response.status_code, 400)

    def test_private_dashboard_document_routes_require_owner(self):
        for document in ("admit-card", "certificate"):
            url = f"/api/v1/applications/{self.application.pk}/{document}/"
            self.assertIn(self.client.get(url).status_code, (401, 403))
            self.client.force_authenticate(User.objects.create_user(f"other_{document}"))
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.force_authenticate(user=None)
