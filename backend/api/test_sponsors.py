from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth.models import User
from django.test import override_settings
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from .models import Event, Sponsor


def picture(name):
    content = BytesIO()
    Image.new("RGBA", (140, 100), "#193552").save(content, format="PNG")
    return SimpleUploadedFile(name, content.getvalue(), content_type="image/png")


class SponsorTests(APITestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        setting = override_settings(MEDIA_ROOT=self.media.name)
        setting.enable()
        self.addCleanup(setting.disable)
        self.staff = User.objects.create_user("sponsor_staff", is_staff=True)
        self.student = User.objects.create_user("sponsor_student")
        self.event = Event.objects.create(title="HBPL 2027", date=timezone.now() + timedelta(days=30))
        self.client.force_authenticate(self.staff)

    def create(self, **changes):
        data = {"business_name": "Example Business", "description": "Community services", "founder_name": "Example Founder",
                "founder_designation": "Founder", "event": self.event.pk, "season": "2027", "website_url": "https://example.org",
                "display_order": 2, "logo": picture("logo.png"), "founder_photo": picture("founder.png")}
        data.update(changes)
        return self.client.post("/api/admin/sponsors/", data, format="multipart")

    def test_draft_publish_edit_order_unpublish_archive_and_permissions(self):
        created = self.create()
        self.assertEqual(created.status_code, 201, created.data)
        sponsor = Sponsor.objects.get(pk=created.data["id"])
        self.assertEqual(sponsor.status, "draft")
        self.assertEqual(self.client.get("/api/sponsors/").data, [])
        published = self.client.post(f"/api/admin/sponsors/{sponsor.pk}/status/", {"action": "publish"})
        self.assertEqual(published.status_code, 200)
        public = self.client.get("/api/sponsors/").data
        self.assertEqual(len(public), 1)
        self.assertEqual(public[0]["event_title"], "HBPL 2027")
        self.assertIn("/media/sponsors/logos/", public[0]["logo_url"])
        self.assertIn("/media/sponsors/founders/", public[0]["founder_photo_url"])
        second = self.create(business_name="First sponsor", display_order=1)
        self.client.post(f"/api/admin/sponsors/{second.data['id']}/status/", {"action": "publish"})
        self.assertEqual([item["business_name"] for item in self.client.get("/api/sponsors/").data], ["First sponsor", "Example Business"])
        edited = self.client.patch(f"/api/admin/sponsors/{sponsor.pk}/", {"business_name": "Updated Business", "display_order": 0}, format="json")
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(self.client.get("/api/sponsors/").data[0]["business_name"], "Updated Business")
        self.client.post(f"/api/admin/sponsors/{sponsor.pk}/status/", {"action": "unpublish"})
        self.assertEqual(len(self.client.get("/api/sponsors/").data), 1)
        self.client.post(f"/api/admin/sponsors/{sponsor.pk}/status/", {"action": "archive"})
        sponsor.refresh_from_db()
        self.assertEqual(sponsor.status, "archived")
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get("/api/admin/sponsors/").status_code, 403)
        self.assertEqual(self.client.post(f"/api/admin/sponsors/{sponsor.pk}/status/", {"action": "publish"}).status_code, 403)

    def test_invalid_image_and_website_do_not_change_existing_record(self):
        sponsor = Sponsor.objects.get(pk=self.create().data["id"])
        bad = self.client.patch(f"/api/admin/sponsors/{sponsor.pk}/", {"logo": SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        bad_url = self.client.patch(f"/api/admin/sponsors/{sponsor.pk}/", {"website_url": "javascript:alert(1)"}, format="json")
        self.assertEqual(bad_url.status_code, 400)
        sponsor.refresh_from_db()
        self.assertEqual(sponsor.business_name, "Example Business")
        self.assertEqual(sponsor.website_url, "https://example.org")
        self.assertEqual(sponsor.status, "draft")
