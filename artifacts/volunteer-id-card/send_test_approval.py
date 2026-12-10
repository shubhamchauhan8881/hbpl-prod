"""One-time local approval email test; pass a test inbox as argv[1]."""
import os
import secrets
import sys
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hbpl_project.settings")
import django  # noqa: E402
django.setup()
from django.contrib.auth.models import User  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402
from api.models import VolunteerApplication  # noqa: E402
from api.tasks import send_volunteer_approval_email  # noqa: E402
from exams.models import StudentProfile  # noqa: E402

if len(sys.argv) != 2:
    raise SystemExit("Pass one test inbox address.")
inbox = sys.argv[1]
if not inbox or "@" not in inbox:
    raise SystemExit("Invalid test inbox.")
username = "hbpl_volunteer_delivery_test"
user = User.objects.filter(username=username).first()
if user is None:
    user = User.objects.create_user(username=username, email=inbox, password=secrets.token_urlsafe(32))
    StudentProfile.objects.create(user=user, email_verified=True)
elif user.email.casefold() != inbox.casefold():
    raise SystemExit("Existing test account belongs to a different inbox.")
application = VolunteerApplication.objects.filter(applicant=user).first()
if application is None:
    application = VolunteerApplication.objects.create(
        applicant=user, full_name="HBPL Test Volunteer", date_of_birth=date(2000, 1, 1),
        email=inbox, mobile="0000000000", locality="Test City", district="Test District", state="Test State",
        preferred_roles=["Exam Coordinator"], availability="Test only", institution="Test School",
        qualification="Test course", academic_year=2025, declaration=True,
    )
    application.reference = f"HBPL-VAPP-{application.pk:05d}"
    image = BytesIO()
    Image.new("RGB", (260, 300), "#dce8ee").save(image, format="PNG")
    application.photo.save("test-photo.png", ContentFile(image.getvalue()), save=False)
    application.save()
if application.status != "approved":
    staff = User.objects.create_user(f"volunteer_test_staff_{secrets.token_hex(4)}", is_staff=True)
    client = APIClient()
    client.force_authenticate(staff)
    with patch("api.volunteer_workflow.queue_approval_email"):
        response = client.post(f"/api/admin/volunteer-applications/{application.pk}/", {"action": "approve", "approved_role": "Exam Coordinator"}, format="json", HTTP_HOST="localhost")
    staff.delete()
    if response.status_code != 200:
        raise SystemExit(f"Approval failed with HTTP {response.status_code}.")
    application.refresh_from_db()
if application.public_volunteer_id:
    application.public_volunteer.delete()  # Keep synthetic test record out of the public directory.
    application.public_volunteer = None
    application.save(update_fields=["public_volunteer"])
if not application.id_card:
    raise SystemExit("Test card was not generated; email was not sent.")
if application.approval_email_status == "sent":
    print({"card_ready": True, "smtp_task": "already-sent"})
else:
    if application.approval_email_status == "failed":
        application.approval_email_status = "queued"
        application.save(update_fields=["approval_email_status"])
    outcome = send_volunteer_approval_email(application.pk)
    application.refresh_from_db()
    print({"card_ready": True, "smtp_task": outcome, "email_status": application.approval_email_status})
