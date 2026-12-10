from celery import shared_task
from django.conf import settings
from django.utils import timezone

from core.emailing import send_configured_email
from .models import VolunteerApplication


@shared_task
def send_volunteer_approval_email(application_id):
    application = VolunteerApplication.objects.filter(pk=application_id, status="approved", id_card__gt="").first()
    if not application or application.approval_email_status == "sent":
        return "already-sent-or-not-ready"
    if not VolunteerApplication.objects.filter(pk=application_id, approval_email_status="queued").update(approval_email_status="sending"):
        return "not-queued"
    try:
        sent = send_configured_email(
            subject="Your HBPL volunteer application is approved",
            body=(f"Dear {application.full_name},\n\nYour HBPL volunteer application has been approved.\n"
                  f"Volunteer ID: {application.volunteer_id}\nApproved role: {application.approved_role}\n\n"
                  f"Sign in to download your ID card: {settings.EXAM_PORTAL_URL}/community/volunteer/dashboard\n\nHBPL Team"),
            recipients=[application.email],
        )
        if not sent:
            raise RuntimeError("Email transport did not accept the approval message.")
    except Exception:
        VolunteerApplication.objects.filter(pk=application_id, approval_email_status="sending").update(
            approval_email_status="failed", approval_email_error="Email delivery failed. Retry from staff review.")
        return "failed"
    VolunteerApplication.objects.filter(pk=application_id, approval_email_status="sending").update(
        approval_email_status="sent", approval_email_sent_at=timezone.now(), approval_email_error="")
    return "sent"
