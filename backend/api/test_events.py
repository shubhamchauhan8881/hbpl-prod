from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from exams.models import Exam, ExaminationSession
from .models import Event


def poster():
    output = BytesIO()
    Image.new("RGB", (240, 120), "#183450").save(output, format="PNG")
    return SimpleUploadedFile("event.png", output.getvalue(), content_type="image/png")


class EventWorkflowTests(APITestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        setting = override_settings(MEDIA_ROOT=self.media.name)
        setting.enable()
        self.addCleanup(setting.disable)
        self.staff = User.objects.create_user("events_staff", is_staff=True)
        self.student = User.objects.create_user("events_student")
        self.client.force_authenticate(self.staff)

    def create(self, title="Community Day", **changes):
        now = timezone.now()
        data = {"title": title, "category": "community", "date": (now + timedelta(days=8)).isoformat(),
                "end_date": (now + timedelta(days=8, hours=2)).isoformat(), "location": "HBPL Hall",
                "description": "An HBPL event", "poster": poster(), "action_label": "View details", "action_url": "/community"}
        data.update(changes)
        return self.client.post("/api/admin/events/", data, format="multipart")

    def test_draft_publish_edit_unpublish_archive_and_student_denial(self):
        created = self.create()
        self.assertEqual(created.status_code, 201, created.data)
        event_id = created.data["id"]
        self.assertFalse(created.data["is_published"])
        self.assertEqual(self.client.get("/api/events/").data, [])
        self.assertEqual(self.client.post(f"/api/admin/events/{event_id}/status/", {"action": "publish"}).status_code, 200)
        public = self.client.get("/api/events/").data
        self.assertEqual(len(public), 1)
        self.assertIn("/media/events/posters/", public[0]["poster_url"])
        old_poster = public[0]["poster_url"]
        self.assertTrue(public[0]["action_available"])
        edited = self.client.patch(f"/api/admin/events/{event_id}/", {"location": "New Venue", "date": (timezone.now() + timedelta(days=9)).isoformat(), "end_date": (timezone.now() + timedelta(days=9, hours=2)).isoformat(), "poster": poster()}, format="multipart")
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(self.client.get("/api/events/").data[0]["location"], "New Venue")
        self.assertNotEqual(self.client.get("/api/events/").data[0]["poster_url"], old_poster)
        self.assertEqual(self.client.post(f"/api/admin/events/{event_id}/status/", {"action": "unpublish"}).status_code, 200)
        self.assertEqual(self.client.get("/api/events/").data, [])
        self.client.post(f"/api/admin/events/{event_id}/status/", {"action": "archive"})
        self.assertTrue(Event.objects.get(pk=event_id).is_archived)
        self.assertEqual(len(self.client.get("/api/admin/events/").data), 1)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.post("/api/admin/events/", {"title": "Unauthorized"}).status_code, 403)
        self.assertEqual(self.client.post(f"/api/admin/events/{event_id}/status/", {"action": "publish"}).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/admin/events/{event_id}/", {"title": "Unauthorized"}).status_code, 403)

    def test_date_image_link_validation_past_and_exam_window(self):
        now = timezone.now()
        bad_date = self.create(end_date=(now - timedelta(days=1)).isoformat())
        self.assertEqual(bad_date.status_code, 400)
        self.assertIn("end_date", bad_date.data)
        bad_poster = self.create(poster=SimpleUploadedFile("fake.png", b"not an image", content_type="image/png"))
        self.assertEqual(bad_poster.status_code, 400)
        self.assertIn("poster", bad_poster.data)
        bad_link = self.create(action_url="javascript:alert(1)")
        self.assertEqual(bad_link.status_code, 400)
        self.assertIn("action_url", bad_link.data)
        session = ExaminationSession.objects.create(code="events-test", name="Events test", is_active=True, is_published=True)
        exam = Exam.objects.create(session=session, name="HBPL Exam", slug="events-exam", is_published=True,
                                   status=Exam.Status.REGISTRATION_OPEN, registration_start=now + timedelta(days=1), registration_end=now + timedelta(days=30))
        upcoming = self.create(title="Exam event", category="exam", action_label="Register", action_url=f"/exams/register?exam={exam.pk}")
        self.assertEqual(upcoming.status_code, 201, upcoming.data)
        self.client.post(f"/api/admin/events/{upcoming.data['id']}/status/", {"action": "publish"})
        self.assertFalse(self.client.get("/api/events/").data[0]["action_available"])
        exam.registration_start = now - timedelta(days=1)
        exam.save(update_fields=["registration_start"])
        self.assertTrue(self.client.get("/api/events/").data[0]["action_available"])
        exam.registration_end = now - timedelta(minutes=1)
        exam.save(update_fields=["registration_end"])
        self.assertFalse(self.client.get("/api/events/").data[0]["action_available"])
        past = self.create(title="Past event", date=(now - timedelta(days=10)).isoformat(), end_date=(now - timedelta(days=9)).isoformat())
        self.assertEqual(past.status_code, 201, past.data)
        self.client.post(f"/api/admin/events/{past.data['id']}/status/", {"action": "publish"})
        public = self.client.get("/api/events/").data
        self.assertEqual(len(public), 2)
        self.assertTrue(next(item for item in public if item["title"] == "Past event")["is_past"])
        self.assertFalse(next(item for item in public if item["title"] == "Past event")["action_available"])
