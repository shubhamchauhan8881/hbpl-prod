"""Private volunteer applications, management review, and ID-card access."""
import json
import re
from datetime import date
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.authentication import TokenAuthentication
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Volunteer, VolunteerActivity, VolunteerApplication, VolunteerEducationCertificate, VolunteerEnquiry
from .volunteer_card import render_volunteer_card


class ApplicationInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    date_of_birth = serializers.DateField()
    email = serializers.EmailField()
    mobile = serializers.RegexField(r"^[0-9+()\- ]{7,20}$")
    locality = serializers.CharField(max_length=160)
    district = serializers.CharField(max_length=160)
    state = serializers.CharField(max_length=160)
    availability = serializers.CharField(max_length=1000)
    institution = serializers.CharField(max_length=200)
    qualification = serializers.CharField(max_length=160)
    academic_year = serializers.IntegerField(min_value=1950, max_value=2100)
    declaration = serializers.BooleanField()

    def validate_date_of_birth(self, value):
        if value >= timezone.localdate():
            raise serializers.ValidationError("Enter a valid past date of birth.")
        return value


class VolunteerEnquiryInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    mobile = serializers.RegexField(r"^[0-9+()\\- ]{7,20}$", required=False, allow_blank=True)
    message = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class PublicVolunteerEnquiryView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "student_login"

    def post(self, request):
        serializer = VolunteerEnquiryInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        enquiry = VolunteerEnquiry.objects.create(**serializer.validated_data)
        return Response({"detail": "Thank you for reaching out. The HBPL team will contact you."}, status=201)


class StaffVolunteerEnquiriesView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(list(VolunteerEnquiry.objects.values(
            "id", "full_name", "email", "mobile", "message", "created_at",
        )))

    def validate_declaration(self, value):
        if not value:
            raise serializers.ValidationError("Accept the declaration before submitting.")
        return value


def validate_upload(file, *, image_only=False):
    limit = 5 * 1024 * 1024 if image_only else 10 * 1024 * 1024
    if file.size > limit or file.size == 0:
        raise ValueError(f"{Path(file.name).name}: file must be between 1 byte and {limit // (1024 * 1024)} MB.")
    data = file.read()
    file.seek(0)
    try:
        with Image.open(BytesIO(data)) as image:
            image.verify()
            image_format = image.format
        if image_format in ("JPEG", "PNG"):
            return data, ".jpg" if image_format == "JPEG" else ".png"
    except (UnidentifiedImageError, OSError, ValueError):
        pass
    if not image_only and data.startswith(b"%PDF"):
        try:
            document = PdfReader(BytesIO(data), strict=True)
            if not document.is_encrypted and len(document.pages) > 0:
                return data, ".pdf"
        except Exception:
            pass
    raise ValueError(f"{Path(file.name).name}: upload a readable JPG, PNG" + ("." if image_only else ", or PDF."))


def application_data(application, *, staff=False):
    data = {
        "id": application.pk, "reference": application.reference, "status": application.status,
        "full_name": application.full_name, "date_of_birth": application.date_of_birth,
        "email": application.email, "mobile": application.mobile, "locality": application.locality,
        "district": application.district, "state": application.state,
        "preferred_roles": application.preferred_roles, "availability": application.availability,
        "institution": application.institution, "qualification": application.qualification,
        "academic_year": application.academic_year, "declaration": application.declaration,
        "aadhaar_last_four": application.aadhaar_last_four(),
        "photo_ready": bool(application.photo), "signature_ready": bool(application.signature),
        "education_certificates": [{"id": item.pk, "name": item.original_name} for item in application.education_certificates.all()],
        "activities": [{"id": item.pk, "category": item.category, "activity": item.activity,
                        "organizer": item.organizer, "year": item.year, "achievement": item.achievement,
                        "certificate_name": item.original_name} for item in application.activities.all()],
        "review_reason": application.review_reason, "approved_role": application.approved_role,
        "volunteer_id": application.volunteer_id, "card_status": "ready" if application.id_card else "failed" if application.card_error else "pending",
        "approval_email_status": application.approval_email_status,
        "aadhaar_enabled": settings.VOLUNTEER_AADHAAR_COLLECTION_ENABLED,
        "signed_declaration_enabled": settings.VOLUNTEER_SIGNED_DECLARATION_ENABLED,
    }
    if staff:
        data.update({"reviewer": application.reviewer_id, "reviewed_at": application.reviewed_at,
                     "card_error": application.card_error, "approval_email_error": application.approval_email_error})
    return data


def parse_list(raw, name):
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a JSON list.")
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list.")
    return value


class MyVolunteerApplicationView(APIView):
    authentication_classes = [TokenAuthentication]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_permissions(self):
        return [AllowAny()] if self.request.method == "POST" else [IsAuthenticated()]

    def get(self, request):
        application = VolunteerApplication.objects.filter(applicant=request.user).prefetch_related("activities", "education_certificates").first()
        return Response({"application": application_data(application) if application else None,
                         "account_email": request.user.email or "",
                         "aadhaar_enabled": settings.VOLUNTEER_AADHAAR_COLLECTION_ENABLED,
                         "signed_declaration_enabled": settings.VOLUNTEER_SIGNED_DECLARATION_ENABLED})

    def post(self, request):
        applicant = request.user if request.user.is_authenticated else None
        existing = VolunteerApplication.objects.filter(applicant=applicant).first() if applicant else None
        if existing and existing.status != "correction_requested":
            return Response({"detail": "An application already exists. Check your dashboard for its status."}, status=409)
        serializer = ApplicationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        if applicant and values["email"].casefold() != (request.user.email or "").casefold():
            return Response({"email": "Use the email address on your signed-in account. If it has changed, update it in your account profile first."}, status=400)
        if not applicant and VolunteerApplication.objects.filter(
            email__iexact=values["email"], status__in=("submitted", "correction_requested", "approved"),
        ).exists():
            return Response({"detail": "An application with this email is already under review or approved. Contact HBPL if you need to update it."}, status=409)
        try:
            roles = parse_list(request.data.get("preferred_roles", "[]"), "Preferred roles")
            if not 1 <= len(roles) <= 6 or any(not isinstance(role, str) or not role.strip() or len(role) > 100 for role in roles):
                raise ValueError("Select at least one valid preferred role.")
            activities = parse_list(request.data.get("activities", "[]"), "Activities")
            if len(activities) > 20:
                raise ValueError("Add at most 20 activities.")
            for item in activities:
                if not isinstance(item, dict) or item.get("category") not in ("sports", "nss_ncc", "volunteering", "competition", "event_management") or not str(item.get("activity", "")).strip() or len(str(item.get("activity", ""))) > 200 or not 1950 <= int(item.get("year", 0)) <= 2100:
                    raise ValueError("Check each activity category, description, and year.")
                if len(str(item.get("organizer", ""))) > 200 or len(str(item.get("achievement", ""))) > 300:
                    raise ValueError("An activity field is too long.")
            photo = request.FILES.get("photo")
            if not photo and not (existing and existing.photo):
                raise ValueError("Upload a recent passport-style photo.")
            photo_data = validate_upload(photo, image_only=True) if photo else None
            signature = request.FILES.get("signature")
            if settings.VOLUNTEER_SIGNED_DECLARATION_ENABLED and not signature and not (existing and existing.signature):
                raise ValueError("Upload your declaration signature.")
            signature_data = validate_upload(signature, image_only=True) if signature else None
            aadhaar = str(request.data.get("aadhaar_number", "")).strip()
            if aadhaar and not settings.VOLUNTEER_AADHAAR_COLLECTION_ENABLED:
                raise ValueError("Aadhaar collection is not enabled for volunteer applications.")
            aadhaar = re.sub(r"[ -]", "", aadhaar)
            if aadhaar and not re.fullmatch(r"[0-9]{12}", aadhaar):
                raise ValueError("Aadhaar number must contain exactly 12 digits.")
            education_files = [(file, validate_upload(file)) for file in request.FILES.getlist("education_certificates")]
            if len(education_files) > 10:
                raise ValueError("Upload at most 10 education certificates.")
            activity_files = {}
            for index, item in enumerate(activities):
                file = request.FILES.get(f"activity_certificate_{index}")
                if file:
                    activity_files[index] = (file, validate_upload(file))
        except (ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=400)

        with transaction.atomic():
            if applicant:
                application, created = VolunteerApplication.objects.select_for_update().get_or_create(
                    applicant=applicant, defaults={**values, "preferred_roles": [role.strip() for role in roles]})
                if not created and application.status != "correction_requested":
                    return Response({"detail": "An application already exists."}, status=409)
            else:
                application = VolunteerApplication.objects.create(
                    applicant=None, **values, preferred_roles=[role.strip() for role in roles],
                )
                created = True
            for key, value in values.items():
                setattr(application, key, value)
            application.preferred_roles = [role.strip() for role in roles]
            application.status = "submitted"
            application.review_reason = ""
            if aadhaar:
                application.set_aadhaar_number(aadhaar)
            application.save()
            if not application.reference:
                application.reference = f"HBPL-VAPP-{application.pk:05d}"
                application.save(update_fields=["reference"])
            if photo_data:
                application.photo.save(f"photo{photo_data[1]}", ContentFile(photo_data[0]), save=False)
            if signature_data:
                application.signature.save(f"signature{signature_data[1]}", ContentFile(signature_data[0]), save=False)
            if photo_data or signature_data:
                application.save(update_fields=["photo", "signature", "updated_at"])
            for file, (data, extension) in education_files:
                item = VolunteerEducationCertificate(application=application, original_name=Path(file.name).name[:200])
                item.file.save(f"certificate{extension}", ContentFile(data), save=True)
            for index, item in enumerate(activities):
                activity = VolunteerActivity.objects.filter(application=application, pk=item.get("id")).first() if item.get("id") else None
                if activity is None:
                    activity = VolunteerActivity(application=application)
                for key in ("category", "activity", "organizer", "year", "achievement"):
                    setattr(activity, key, item.get(key, ""))
                activity.save()
                if index in activity_files:
                    file, (data, extension) = activity_files[index]
                    activity.original_name = Path(file.name).name[:200]
                    activity.certificate.save(f"certificate{extension}", ContentFile(data), save=True)
        return Response({"application": application_data(application), "reference": application.reference}, status=201 if not existing else 200)


class StaffVolunteerApplicationsView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request):
        records = VolunteerApplication.objects.select_related("reviewer").prefetch_related("activities", "education_certificates").order_by("-created_at")
        return Response([application_data(item, staff=True) for item in records])


def queue_approval_email(application_id):
    from .tasks import send_volunteer_approval_email
    try:
        send_volunteer_approval_email.delay(application_id)
    except Exception:
        VolunteerApplication.objects.filter(pk=application_id, approval_email_status="queued").update(
            approval_email_status="failed", approval_email_error="Could not queue email. Retry from staff review.")


def create_card(application):
    try:
        data = render_volunteer_card(application, settings.EXAM_PORTAL_URL)
        application.id_card.save(f"{application.volunteer_id}.pdf", ContentFile(data), save=False)
        application.card_error = ""
        application.save(update_fields=["id_card", "card_error", "updated_at"])
        return True
    except Exception:
        application.card_error = "Card generation failed. Retry from staff review."
        application.save(update_fields=["card_error", "updated_at"])
        return False


class StaffVolunteerApplicationDetailView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        return Response(application_data(get_object_or_404(VolunteerApplication, pk=pk), staff=True))

    def post(self, request, pk):
        action = request.data.get("action")
        with transaction.atomic():
            application = get_object_or_404(VolunteerApplication.objects.select_for_update(), pk=pk)
            if action in ("correction_requested", "rejected"):
                reason = str(request.data.get("reason", "")).strip()
                if application.status not in ("submitted", "correction_requested") or not reason:
                    return Response({"detail": "A submitted application and a reason are required."}, status=400)
                application.status = action
                application.review_reason = reason[:1000]
                application.reviewer = request.user
                application.reviewed_at = timezone.now()
                application.save(update_fields=["status", "review_reason", "reviewer", "reviewed_at", "updated_at"])
            elif action == "approve":
                if application.status == "approved":
                    return Response(application_data(application, staff=True))
                if application.status != "submitted":
                    return Response({"detail": "Only submitted applications can be approved."}, status=400)
                role = str(request.data.get("approved_role", "")).strip()
                if role not in application.preferred_roles:
                    return Response({"detail": "Choose one of the applicant's preferred roles."}, status=400)
                application.status = "approved"
                application.approved_role = role
                application.volunteer_id = application.volunteer_id or f"HBPL-VOL-{application.pk:05d}"
                application.reviewer = request.user
                application.reviewed_at = timezone.now()
                application.review_reason = ""
                application.save()
                if not application.public_volunteer_id:
                    public = Volunteer.objects.create(name=application.full_name, role=role, description="HBPL volunteer", img="")
                    application.public_volunteer = public
                    application.save(update_fields=["public_volunteer"])
                if create_card(application):
                    application.approval_email_status = "queued"
                    application.save(update_fields=["approval_email_status"])
                    transaction.on_commit(lambda aid=application.pk: queue_approval_email(aid))
            elif action == "retry_pdf":
                if application.status != "approved" or application.id_card:
                    return Response({"detail": "Card retry is available only for a failed approved card."}, status=400)
                if create_card(application) and application.approval_email_status not in ("sent", "queued", "sending"):
                    application.approval_email_status = "queued"
                    application.save(update_fields=["approval_email_status"])
                    transaction.on_commit(lambda aid=application.pk: queue_approval_email(aid))
            elif action == "retry_email":
                if application.status != "approved" or not application.id_card or application.approval_email_status not in ("failed", "queued"):
                    return Response({"detail": "Only a failed or queued approval email can be retried after the card is ready."}, status=400)
                application.approval_email_status = "queued"
                application.approval_email_error = ""
                application.save(update_fields=["approval_email_status", "approval_email_error"])
                transaction.on_commit(lambda aid=application.pk: queue_approval_email(aid))
            else:
                return Response({"detail": "Unknown review action."}, status=400)
        return Response(application_data(application, staff=True))


class VolunteerDocumentView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, kind, document_id=0):
        application = get_object_or_404(VolunteerApplication, pk=pk)
        if not request.user.is_staff and application.applicant_id != request.user.pk:
            return Response({"detail": "Not found."}, status=404)
        if kind in ("photo", "signature"):
            file = getattr(application, kind)
        elif kind == "education":
            file = get_object_or_404(VolunteerEducationCertificate, pk=document_id, application=application).file
        elif kind == "activity":
            file = get_object_or_404(VolunteerActivity, pk=document_id, application=application).certificate
        else:
            return Response({"detail": "Unknown document."}, status=404)
        if not file:
            return Response({"detail": "Document unavailable."}, status=404)
        response = FileResponse(file.open("rb"), as_attachment=True, filename=Path(file.name).name)
        response["Cache-Control"] = "private, no-store"
        return response


class StaffVolunteerCardView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        application = get_object_or_404(VolunteerApplication, pk=pk, status="approved")
        if not application.id_card:
            return Response({"detail": "This approved volunteer's ID card is not available yet."}, status=404)
        response = FileResponse(
            application.id_card.open("rb"),
            as_attachment=True,
            filename=f"{application.volunteer_id or application.reference}-ID-card.pdf",
            content_type="application/pdf",
        )
        response["Cache-Control"] = "private, no-store"
        return response


class MyVolunteerCardView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        application = get_object_or_404(VolunteerApplication, applicant=request.user, status="approved")
        if not application.id_card:
            return Response({"detail": "Your volunteer ID card is not ready yet."}, status=404)
        response = FileResponse(application.id_card.open("rb"), as_attachment=True, filename=f"{application.volunteer_id}.pdf", content_type="application/pdf")
        response["Cache-Control"] = "private, no-store"
        return response
