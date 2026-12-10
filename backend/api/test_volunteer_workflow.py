from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from django.contrib.auth.models import User
from django.test import override_settings
from pypdf import PdfReader, PdfWriter
from rest_framework.test import APITestCase
from django.core.files.uploadedfile import SimpleUploadedFile

from .models import Volunteer, VolunteerApplication, private_volunteer_storage
from .tasks import send_volunteer_approval_email


def image_file(name="photo.png"):
    output = BytesIO()
    Image.new("RGB", (260, 300), "#d2d9e2").save(output, format="PNG")
    return SimpleUploadedFile(name, output.getvalue(), content_type="image/png")


def pdf_file():
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.write(output)
    return SimpleUploadedFile("activity.pdf", output.getvalue(), content_type="application/pdf")


class VolunteerWorkflowTests(APITestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        original = private_volunteer_storage.location
        private_volunteer_storage.location = self.directory.name
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(setattr, private_volunteer_storage, "location", original)
        self.applicant = User.objects.create_user("vol_applicant", email="volunteer-test@example.invalid")
        self.other = User.objects.create_user("vol_other", email="other@example.invalid")
        self.staff = User.objects.create_user("vol_staff", is_staff=True)
        self.client.force_authenticate(self.applicant)

    def payload(self, **overrides):
        data = {
            "full_name": "Sample Volunteer", "date_of_birth": "2003-04-18", "email": self.applicant.email,
            "mobile": "9999999999", "locality": "Sample Village", "district": "Test District", "state": "Test State",
            "preferred_roles": '["Exam Coordinator"]', "availability": "Weekends", "institution": "Test College",
            "qualification": "BA", "academic_year": "2025", "declaration": "true",
            "activities": '[{"category":"sports","activity":"Cricket","organizer":"Test School","year":2024,"achievement":"Team lead"}]',
            "photo": image_file(), "signature": image_file("signature.png"), "education_certificates": [pdf_file()],
            "activity_certificate_0": pdf_file(),
        }
        data.update(overrides)
        return data

    def submit(self, **overrides):
        return self.client.post("/api/volunteer-application/", self.payload(**overrides), format="multipart")

    def test_submit_review_approve_private_card_and_email_retry(self):
        submitted = self.submit()
        self.assertEqual(submitted.status_code, 201, submitted.data)
        application = VolunteerApplication.objects.get(applicant=self.applicant)
        self.assertEqual(application.reference, f"HBPL-VAPP-{application.pk:05d}")
        self.assertEqual(application.activities.count(), 1)
        self.assertEqual(application.education_certificates.count(), 1)
        self.assertTrue(application.photo.storage.exists(application.photo.name))
        self.assertEqual(self.submit().status_code, 409)
        self.assertEqual(self.client.get("/api/volunteer-application/card/").status_code, 404)
        self.client.force_authenticate(self.other)
        self.assertIsNone(self.client.get("/api/volunteer-application/").data["application"])
        self.assertEqual(self.client.get(f"/api/volunteer-application/{application.pk}/documents/photo/").status_code, 404)
        self.client.force_authenticate(self.staff)
        self.assertEqual(len(self.client.get("/api/admin/volunteer-applications/").data), 1)
        with patch("api.volunteer_workflow.queue_approval_email") as queue, self.captureOnCommitCallbacks(execute=True):
            approved = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "approve", "approved_role": "Exam Coordinator"}, format="json")
        self.assertEqual(approved.status_code, 200, approved.data)
        queue.assert_called_once_with(application.pk)
        application.refresh_from_db()
        self.assertEqual(application.volunteer_id, f"HBPL-VOL-{application.pk:05d}")
        self.assertEqual(application.approval_email_status, "queued")
        with patch("api.volunteer_workflow.queue_approval_email") as queue, self.captureOnCommitCallbacks(execute=True):
            retry_queued = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "retry_email"}, format="json")
        self.assertEqual(retry_queued.status_code, 200)
        queue.assert_called_once_with(application.pk)
        self.assertEqual(Volunteer.objects.count(), 1)
        with application.id_card.open("rb") as card:
            reader = PdfReader(card)
            self.assertEqual(len(reader.pages), 1)
            card_text = " ".join(page.extract_text() for page in reader.pages)
            self.assertIn(application.volunteer_id, card_text)
            self.assertIn("Exam Coordinator", card_text)
            self.assertNotIn("9999999999", card_text)
            self.assertNotIn("2003", card_text)
        self.assertEqual(self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "approve"}, format="json").status_code, 200)
        self.assertEqual(Volunteer.objects.count(), 1)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get("/api/volunteer-application/card/").status_code, 404)
        self.client.force_authenticate(self.applicant)
        download = self.client.get("/api/volunteer-application/card/")
        self.assertEqual(download.status_code, 200)
        self.assertTrue(b"".join(download.streaming_content).startswith(b"%PDF"))
        with patch("api.tasks.send_configured_email", side_effect=RuntimeError("smtp unavailable")):
            self.assertEqual(send_volunteer_approval_email(application.pk), "failed")
        application.refresh_from_db()
        self.assertEqual(application.approval_email_status, "failed")
        self.client.force_authenticate(self.staff)
        with patch("api.volunteer_workflow.queue_approval_email") as queue, self.captureOnCommitCallbacks(execute=True):
            retry = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "retry_email"}, format="json")
        self.assertEqual(retry.status_code, 200)
        queue.assert_called_once_with(application.pk)
        application.email = "application-address@example.invalid"
        application.save(update_fields=["email"])
        with patch("api.tasks.send_configured_email", return_value=1) as sent:
            self.assertEqual(send_volunteer_approval_email(application.pk), "sent")
            self.assertEqual(send_volunteer_approval_email(application.pk), "already-sent-or-not-ready")
        sent.assert_called_once()
        self.assertEqual(sent.call_args.kwargs["recipients"], ["application-address@example.invalid"])

    def test_invalid_upload_correction_resubmission_and_card_retry(self):
        invalid = self.submit(photo=SimpleUploadedFile("fake.png", b"not-an-image"))
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(VolunteerApplication.objects.exists())
        self.assertEqual(self.submit().status_code, 201)
        application = VolunteerApplication.objects.get(applicant=self.applicant)
        self.client.force_authenticate(self.staff)
        correction = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "correction_requested", "reason": "Clarify availability"}, format="json")
        self.assertEqual(correction.status_code, 200)
        self.client.force_authenticate(self.applicant)
        resubmitted = self.submit(availability="Weekdays")
        self.assertEqual(resubmitted.status_code, 200, resubmitted.data)
        application.refresh_from_db()
        self.assertEqual(application.status, "submitted")
        self.assertEqual(application.availability, "Weekdays")
        self.client.force_authenticate(self.staff)
        with patch("api.volunteer_workflow.render_volunteer_card", side_effect=RuntimeError("renderer unavailable")):
            approved = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "approve", "approved_role": "Exam Coordinator"}, format="json")
        self.assertEqual(approved.status_code, 200)
        application.refresh_from_db()
        self.assertFalse(application.id_card)
        self.assertEqual(application.approval_email_status, "not_queued")
        with patch("api.volunteer_workflow.queue_approval_email"), self.captureOnCommitCallbacks(execute=True):
            retried = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "retry_pdf"}, format="json")
        self.assertEqual(retried.status_code, 200, retried.data)
        application.refresh_from_db()
        self.assertTrue(application.id_card)
        self.assertEqual(application.approval_email_status, "queued")

    @override_settings(VOLUNTEER_AADHAAR_COLLECTION_ENABLED=True)
    def test_aadhaar_is_encrypted_and_masked(self):
        response = self.submit(aadhaar_number="1234-5678 9012")
        self.assertEqual(response.status_code, 201, response.data)
        application = VolunteerApplication.objects.get(applicant=self.applicant)
        self.assertNotIn("123456789012", application.encrypted_aadhaar_number)
        self.assertEqual(response.data["application"]["aadhaar_last_four"], "9012")
        self.assertNotIn("encrypted_aadhaar_number", response.data["application"])
        self.assertNotIn("123456789012", str(response.data))

    def test_aadhaar_disabled_and_invalid_format_rejected(self):
        self.assertEqual(self.submit(aadhaar_number="123456789012").status_code, 400)
        with override_settings(VOLUNTEER_AADHAAR_COLLECTION_ENABLED=True):
            self.assertEqual(self.submit(aadhaar_number="12345678901x").status_code, 400)
        self.assertFalse(VolunteerApplication.objects.exists())

    def test_activity_certificates_are_optional_and_signed_declaration_is_configurable(self):
        payload = self.payload(activities="[]")
        payload.pop("activity_certificate_0")
        payload.pop("signature")
        response = self.client.post("/api/volunteer-application/", payload, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        application = VolunteerApplication.objects.get(applicant=self.applicant)
        self.assertEqual(application.activities.count(), 0)
        self.assertFalse(application.signature)

    @override_settings(VOLUNTEER_SIGNED_DECLARATION_ENABLED=True)
    def test_signature_required_when_signed_declaration_enabled(self):
        payload = self.payload()
        payload.pop("signature")
        response = self.client.post("/api/volunteer-application/", payload, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(VolunteerApplication.objects.exists())

    def test_unreadable_pdf_and_rejection_reason(self):
        invalid = self.submit(activity_certificate_0=SimpleUploadedFile("bad.pdf", b"%PDF-broken", content_type="application/pdf"))
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(VolunteerApplication.objects.exists())
        self.assertEqual(self.submit().status_code, 201)
        application = VolunteerApplication.objects.get(applicant=self.applicant)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "rejected", "reason": ""}, format="json").status_code, 400)
        rejected = self.client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "rejected", "reason": "No availability for this cycle"}, format="json")
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(rejected.data["review_reason"], "No availability for this cycle")
        self.assertEqual(rejected.data["reviewer"], self.staff.pk)
        self.assertIsNotNone(rejected.data["reviewed_at"])
        self.client.force_authenticate(self.applicant)
        self.assertEqual(self.client.get("/api/volunteer-application/").data["application"]["status"], "rejected")
        self.assertEqual(self.client.get("/api/volunteer-application/card/").status_code, 404)
