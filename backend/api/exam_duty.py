"""Public exam-duty applications, staff assignment, and ID-card delivery."""
import logging
import re

from django.conf import settings
from PIL import Image, UnidentifiedImageError
from django.core.files.base import ContentFile
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.authentication import TokenAuthentication
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.emailing import get_active_email_service, send_configured_email
from exams.models import Exam

from .exam_duty_card import render_exam_duty_card, render_exam_duty_sheet
from .models import ExamDutyApplication

logger = logging.getLogger(__name__)


class ExamDutyApplicationInput(serializers.Serializer):
    exam = serializers.PrimaryKeyRelatedField(queryset=Exam.objects.filter(
        is_published=True, session__is_active=True, session__is_published=True,
    ))
    full_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    mobile = serializers.RegexField(r"^[0-9+()\- ]{7,20}$")
    institution = serializers.CharField(max_length=200)
    designation = serializers.CharField(max_length=120)
    qualification = serializers.CharField(max_length=160)
    experience_years = serializers.IntegerField(min_value=0, max_value=60)
    district = serializers.CharField(max_length=120)
    state = serializers.CharField(max_length=120)
    duty_role = serializers.ChoiceField(choices=ExamDutyApplication.DUTY_ROLES)
    photo = serializers.ImageField()
    signature = serializers.ImageField()
    declaration = serializers.BooleanField()

    def validate_declaration(self, value):
        if not value:
            raise serializers.ValidationError("Confirm the declaration before submitting.")
        return value

    def validate_photo(self, uploaded):
        return self._validate_image(uploaded, {"JPEG", "PNG", "WEBP"}, 5 * 1024 * 1024, "photo")

    def validate_signature(self, uploaded):
        return self._validate_image(uploaded, {"JPEG", "PNG", "WEBP"}, 2 * 1024 * 1024, "signature")

    @staticmethod
    def _validate_image(uploaded, allowed_formats, max_size, label):
        if uploaded.size > max_size:
            raise serializers.ValidationError(f"The {label} must be {max_size // (1024 * 1024)} MB or smaller.")
        try:
            with Image.open(uploaded) as image:
                if image.format not in allowed_formats or image.width * image.height > 25_000_000:
                    raise serializers.ValidationError(f"Use a readable JPEG, PNG, or WebP {label} under 25 megapixels.")
                image.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            raise serializers.ValidationError(f"Upload a readable JPEG, PNG, or WebP {label}.")
        finally:
            uploaded.seek(0)
        return uploaded


class ExamDutyApplicationView(APIView):
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "exam_duty_application"

    def post(self, request):
        serializer = ExamDutyApplicationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = dict(serializer.validated_data)
        validated_data.pop("declaration", None)
        application = ExamDutyApplication.objects.create(**validated_data)
        return Response({
            "application_id": application.pk,
            "detail": "Application received. Staff will assign your exam centre and room, then email your final ID card.",
        }, status=status.HTTP_201_CREATED)


class ExamDutyAssignmentInput(serializers.Serializer):
    centre_id = serializers.IntegerField(min_value=1)
    room_number = serializers.CharField(max_length=80, allow_blank=False)
    centre_address = serializers.CharField(max_length=2000, allow_blank=False)

    def validate(self, attrs):
        application = self.context["application"]
        from exams.models import ExamCentre
        centre = ExamCentre.objects.filter(pk=attrs["centre_id"], is_active=True).first()
        if centre is None or not application.exam.centres.filter(pk=attrs["centre_id"]).exists():
            raise serializers.ValidationError({"centre_id": "Choose an active centre assigned to this examination."})
        attrs["centre"] = centre
        attrs["room_number"] = attrs["room_number"].strip()
        attrs["centre_address"] = attrs["centre_address"].strip()
        if not attrs["room_number"]:
            raise serializers.ValidationError({"room_number": "Enter the assigned room number."})
        if not attrs["centre_address"]:
            raise serializers.ValidationError({"centre_address": "Enter the centre address."})
        return attrs


def exam_duty_application_data(application):
    return {
        "id": application.pk,
        "full_name": application.full_name,
        "email": application.email,
        "mobile": application.mobile,
        "institution": application.institution,
        "designation": application.designation,
        "qualification": application.qualification,
        "experience_years": application.experience_years,
        "district": application.district,
        "state": application.state,
        "duty_role": application.duty_role,
        "duty_role_label": application.get_duty_role_display(),
        "exam": {"id": application.exam_id, "name": application.exam.name},
        "duty_id": application.duty_id,
        "status": application.status,
        "assigned_centre_id": application.assigned_centre_id,
        "assigned_school_name": application.assigned_school_name,
        "room_number": application.room_number,
        "assigned_centre_address": application.assigned_centre_address,
        "email_status": application.email_status,
        "email_error": application.email_error,
        "created_at": application.created_at,
        "issued_at": application.issued_at,
    }


class StaffExamDutyApplicationsView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request):
        records = ExamDutyApplication.objects.select_related("exam", "assigned_centre").order_by("-created_at")
        exam_id = request.query_params.get("exam_id")
        if exam_id:
            records = records.filter(exam_id=exam_id)
        return Response([exam_duty_application_data(item) for item in records])


class StaffIssueExamDutyCardView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        application = get_object_or_404(
            ExamDutyApplication.objects.select_related("exam__session", "assigned_centre"), pk=pk,
        )
        assignment = ExamDutyAssignmentInput(data=request.data, context={"application": application})
        assignment.is_valid(raise_exception=True)
        centre = assignment.validated_data["centre"]
        session_name = application.exam.session.name if application.exam.session_id else ""
        year_match = re.search(r"20\d{2}", session_name)
        year = year_match.group(0) if year_match else str(application.created_at.year)
        application.duty_id = application.duty_id or f"HBPL-ED-{year}-{application.pk:05d}"
        application.assigned_centre = centre
        application.assigned_school_name = centre.name
        application.room_number = assignment.validated_data["room_number"]
        application.assigned_centre_address = assignment.validated_data["centre_address"]
        application.status = "issued"
        application.issued_at = timezone.now()

        try:
            previous_card_name = application.id_card.name if application.id_card else ""
            pdf = render_exam_duty_card(application)
            application.id_card.save(f"{application.duty_id}.pdf", ContentFile(pdf), save=False)
            application.save(update_fields=[
                "duty_id", "assigned_centre", "assigned_school_name", "room_number",
                "assigned_centre_address", "status", "issued_at", "id_card",
            ])
            if previous_card_name and previous_card_name != application.id_card.name:
                application.id_card.storage.delete(previous_card_name)
        except Exception:
            logger.exception("Unable to generate exam-duty ID card for application %s", application.pk)
            return Response({"detail": "ID card generation failed. Please check the photo and signature and retry."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            if (
                get_active_email_service() is None
                and settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend"
            ):
                raise RuntimeError("No SMTP email service is configured on this backend.")
            sent = send_configured_email(
                subject="Your final HBPL examination duty ID card",
                body=(
                    f"Dear {application.full_name},\n\n"
                    f"Your final examination duty ID card is attached. Duty ID: {application.duty_id}.\n"
                    f"Examination: {application.exam.name}\n"
                    f"Duty centre: {application.assigned_school_name}\n"
                    f"Room: {application.room_number}\n"
                    f"Address: {application.assigned_centre_address}\n\n"
                    "Please carry the attached ID card when reporting for duty.\n\nHBPL Examination Team"
                ),
                recipients=[application.email],
                attachments=[(f"{application.duty_id}-ID-card.pdf", pdf, "application/pdf")],
            )
            if not sent:
                raise RuntimeError("Email transport did not accept the message.")
            application.email_status = "sent"
            application.email_error = ""
        except Exception as exc:
            logger.exception("Unable to email exam-duty ID card for application %s", application.pk)
            application.email_status = "failed"
            if str(exc) == "No SMTP email service is configured on this backend.":
                application.email_error = "No SMTP email service is configured on this local backend. Add SMTP settings to backend/.env and restart the backend."
            else:
                application.email_error = "Final ID card email could not be delivered. Check the active SMTP settings, then retry from staff panel."
        application.save(update_fields=["email_status", "email_error"])
        return Response(exam_duty_application_data(application), status=status.HTTP_200_OK)


class StaffExamDutyCardsA4View(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request):
        exam_id = request.query_params.get("exam_id")
        if not exam_id:
            return Response({"detail": "Choose an examination before downloading its ID cards."}, status=status.HTTP_400_BAD_REQUEST)
        records = list(ExamDutyApplication.objects.filter(
            exam_id=exam_id, status="issued", assigned_centre__isnull=False,
        ).select_related("exam", "assigned_centre").order_by("assigned_school_name", "room_number", "full_name"))
        if not records:
            return Response({"detail": "No issued ID cards are available for this examination."}, status=status.HTTP_404_NOT_FOUND)
        response = HttpResponse(render_exam_duty_sheet(records), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="HBPL-exam-duty-cards-{exam_id}-A4.pdf"'
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
