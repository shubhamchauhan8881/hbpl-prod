from django.contrib.auth import authenticate
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.shortcuts import get_object_or_404
from django.http import FileResponse, HttpResponse, Http404
from pathlib import Path
from io import BytesIO
from types import SimpleNamespace
import json
import logging
import secrets
import base64
import hashlib
import hmac
import re
import shutil
import tempfile
from urllib import error as urllib_error, request as urllib_request
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Coalesce, NullIf, Trim
from django.db.models import F, Value
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.text import slugify
from rest_framework import generics, serializers, status
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.parsers import FormParser, MultiPartParser, JSONParser
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from .models import (
    ApplicationDocument,
    ApplicationEvent,
    ApplicationNumberSequence,
    CashfreeExamPayment,
    Exam,
    ExamApplication,
    ExamCentre,
    ExamGrievance,
    ExamResult,
    ExamSeatingPlan,
    ExamPrize,
    ExamSamplePaper,
    ExaminationSession,
    School,
    StudentEmailVerification,
    StudentProfile,
)
from .result_uploads import MARKS_COLUMNS, publish_staged_result, read_marks_workbook, read_uploaded_pdfs, save_marks_omr, score_snapshot, validate_score, validate_pdf_bytes
from core.models import EmailServiceConfiguration, MediaAsset
from core.emailing import get_email_connection, send_configured_email, send_templated_email
from api.models import ExamRegistration
from api.admit_card import generate_admit_card
from api.certificate import generate_participation_certificate


logger = logging.getLogger(__name__)


class IsStaffUser(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)


class SessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExaminationSession
        fields = [
            "id", "code", "name", "description",
            "is_active", "is_published", "sort_order", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"code": {"required": False}}

    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", ""))
        if not attrs.get("code") and name:
            attrs["code"] = slugify(name)[:60]
        return attrs


class ExamSerializer(serializers.ModelSerializer):
    session = SessionSerializer(read_only=True)
    session_id = serializers.PrimaryKeyRelatedField(
        source="session", queryset=ExaminationSession.objects.all(), write_only=True,
    )
    application_count = serializers.SerializerMethodField()

    class Meta:
        model = Exam
        fields = [
            "id", "session", "session_id", "category", "code", "name", "short_name", "slug",
            "status", "description", "subtitle", "application_prefix", "is_published", "fee",
            "ranking_scope",
            "allowed_classes",
            "max_registrations", "exam_date", "result_date", "certificate_completion_date", "registration_start", "registration_end",
            "reporting_time", "exam_start_time", "exam_end_time", "admit_card_template", "certificate_template",
            "application_count",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "application_count", "created_at", "updated_at"]
        extra_kwargs = {"slug": {"required": False}}

    def get_application_count(self, obj):
        return obj.applications.exclude(status=ExamApplication.Status.DRAFT).count()

    def validate_allowed_classes(self, value):
        if not isinstance(value, (list, str)):
            raise serializers.ValidationError("Provide eligible classes as a list.")
        return self.normalize_allowed_classes(value)

    @classmethod
    def normalize_allowed_classes(cls, value):
        if isinstance(value, list):
            return [item for entry in value for item in cls.normalize_allowed_classes(entry)]
        if isinstance(value, (int, float)):
            return [str(value)]
        if not isinstance(value, str) or not value.strip():
            return []
        value = value.strip()
        if value.startswith("["):
            try:
                parsed = json.loads(value)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, list):
                return cls.normalize_allowed_classes(parsed)
        return [item.strip().replace("\\", "").strip("'\"[]") for item in value.split(",") if item.strip().replace("\\", "").strip("'\"[]")]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["allowed_classes"] = self.normalize_allowed_classes(data.get("allowed_classes"))
        return data

    def validate_admit_card_template(self, value):
        if value and Path(value.name).suffix.lower() not in {".pdf", ".html", ".htm"}:
            raise serializers.ValidationError("Upload an admit card template as PDF, HTML, or HTM.")
        return value

    def validate_certificate_template(self, value):
        if value and Path(value.name).suffix.lower() not in {".pdf", ".html", ".htm"}:
            raise serializers.ValidationError("Upload a certificate template as PDF, HTML, or HTM.")
        return value

    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", ""))
        if not attrs.get("slug") and name:
            attrs["slug"] = slugify(name)
        if not attrs.get("code") and name:
            attrs["code"] = slugify(name)[:60]
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data.setdefault("created_by", request.user)
        return super().create(validated_data)


class ExamSamplePaperDetailSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = ExamSamplePaper
        fields = ["id", "title", "caption", "file_url"]

    def get_file_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url


class PublicExamDetailSerializer(ExamSerializer):
    sample_papers = ExamSamplePaperDetailSerializer(many=True, read_only=True)
    prizes = serializers.SerializerMethodField()

    class Meta(ExamSerializer.Meta):
        fields = ExamSerializer.Meta.fields + ["sample_papers", "prizes"]

    def get_prizes(self, obj):
        entries = obj.prizes.filter(is_published=True)
        return PublicExamPrizeSerializer(entries, many=True, context=self.context).data


class PublicExamPrizeSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = ExamPrize
        fields = ["id", "eligibility_type", "rank_start", "rank_end", "title", "description", "image_url", "image_alt_text", "sort_order"]

    def get_image_url(self, obj):
        if not obj.image:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.image.url) if request else obj.image.url


class StaffExamPrizeSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = ExamPrize
        fields = ["id", "exam", "eligibility_type", "rank_start", "rank_end", "title", "description", "image", "image_url", "image_alt_text", "sort_order", "is_published", "created_at", "updated_at"]
        read_only_fields = ["id", "exam", "image_url", "created_at", "updated_at"]

    def get_image_url(self, obj):
        if not obj.image:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.image.url) if request else obj.image.url

    def validate_image(self, value):
        if not value:
            return value
        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Image must be 5 MB or smaller.")
        from PIL import Image, UnidentifiedImageError
        try:
            image = Image.open(value)
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise serializers.ValidationError("Upload a JPEG, PNG, or WebP image.")
            if image.width * image.height > 25_000_000:
                raise serializers.ValidationError("Image dimensions are too large.")
            image.verify()
            value.seek(0)
        except (UnidentifiedImageError, OSError, ValueError):
            raise serializers.ValidationError("The uploaded file is not a valid image.")
        return value

    def validate(self, attrs):
        obj = self.instance or ExamPrize(exam=self.context["exam"])
        for key, value in attrs.items():
            setattr(obj, key, value)
        try:
            obj.clean()
        except Exception as exc:
            from django.core.exceptions import ValidationError
            if isinstance(exc, ValidationError):
                raise serializers.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
            raise
        return attrs


class ExamCentreSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamCentre
        fields = [
            "id", "name", "code", "address", "city", "district", "state", "postal_code",
            "capacity", "contact_person", "contact_phone", "contact_email", "facilities",
            "internal_notes", "is_active", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class SchoolSuggestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = School
        fields = ["id", "name"]


class StaffExamSerializer(ExamSerializer):
    centre_ids = serializers.PrimaryKeyRelatedField(
        source="centres", queryset=ExamCentre.objects.all(), many=True, required=False,
    )

    class Meta(ExamSerializer.Meta):
        fields = ExamSerializer.Meta.fields + ["centre_ids"]

    def to_internal_value(self, data):
        raw_centres = data.get("centre_ids") if hasattr(data, "get") else None
        if isinstance(raw_centres, str):
            import json

            try:
                centre_ids = json.loads(raw_centres)
            except (TypeError, ValueError) as exc:
                raise serializers.ValidationError({"centre_ids": "Provide a list of centre IDs."}) from exc
            if not isinstance(centre_ids, list):
                raise serializers.ValidationError({"centre_ids": "Provide a list of centre IDs."})
            normalized = {key: data.get(key) for key in data.keys()}
            normalized["centre_ids"] = centre_ids
            data = normalized
        return super().to_internal_value(data)


class StudentProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.SerializerMethodField()
    photo_url = serializers.SerializerMethodField()
    signature_url = serializers.SerializerMethodField()
    aadhaar_number = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False)
    aadhaar_masked = serializers.SerializerMethodField()

    def validate_aadhaar_number(self, value):
        normalized = value.replace(" ", "").replace("-", "")
        if normalized and not re.fullmatch(r"[0-9]{12}", normalized, flags=re.ASCII):
            raise serializers.ValidationError("Enter exactly 12 digits. Spaces and hyphens are allowed.")
        return normalized

    def update(self, instance, validated_data):
        aadhaar_number = validated_data.pop("aadhaar_number", None)
        instance = super().update(instance, validated_data)
        if aadhaar_number is not None:
            instance.set_aadhaar_number(aadhaar_number)
            instance.save(update_fields=["encrypted_aadhaar_number", "updated_at"])
        return instance

    def validate_photo(self, value):
        if value and value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("Photo must be 2 MB or smaller.")
        if value and not value.content_type.startswith("image/"):
            raise serializers.ValidationError("Upload an image file for your photo.")
        return value

    def validate_signature(self, value):
        if value and value.size > 1 * 1024 * 1024:
            raise serializers.ValidationError("Signature must be 1 MB or smaller.")
        if value and not value.content_type.startswith("image/"):
            raise serializers.ValidationError("Upload an image file for your signature.")
        return value

    class Meta:
        model = StudentProfile
        fields = [
            "id", "username", "email", "full_name", "gender", "phone", "date_of_birth", "father_name", "mother_name",
            "school_name", "class_name", "address", "photo", "photo_url", "signature", "signature_url", "aadhaar_number", "aadhaar_masked", "email_verified",
        ]
        read_only_fields = ["id", "username", "email", "email_verified", "full_name", "photo_url", "signature_url"]

    def get_full_name(self, obj):
        return obj.user.get_full_name()

    def _file_url(self, obj, field):
        stored = getattr(obj, field)
        if not stored:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(stored.url) if request else stored.url

    def get_photo_url(self, obj):
        return self._file_url(obj, "photo")

    def get_signature_url(self, obj):
        return self._file_url(obj, "signature")

    def get_aadhaar_masked(self, obj):
        last_four = obj.get_aadhaar_last_four()
        return f"•••• •••• {last_four}" if last_four else None


class ApplicationDocumentSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    max_sizes = {
        "photo": 2 * 1024 * 1024,
        "signature": 1 * 1024 * 1024,
        "id_proof": 5 * 1024 * 1024,
        "other": 5 * 1024 * 1024,
    }

    def validate(self, attrs):
        uploaded_file = attrs.get("file")
        document_type = attrs.get("document_type")
        if uploaded_file and document_type in self.max_sizes and uploaded_file.size > self.max_sizes[document_type]:
            limit_mb = self.max_sizes[document_type] // (1024 * 1024)
            raise serializers.ValidationError({"file": f"This file is too large. Maximum size for {document_type.replace('_', ' ')} is {limit_mb} MB."})
        return attrs

    class Meta:
        model = ApplicationDocument
        fields = [
            "id", "document_type", "file", "file_url", "status", "review_note", "uploaded_at",
        ]
        read_only_fields = ["id", "file_url", "status", "review_note", "uploaded_at"]

    def get_file_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url


class AssignedExamCentreSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamCentre
        fields = ["id", "name", "address", "city", "district", "state", "postal_code"]


class ApplicationSerializer(serializers.ModelSerializer):
    exam = ExamSerializer(read_only=True)
    exam_id = serializers.PrimaryKeyRelatedField(source="exam", queryset=Exam.objects.all(), write_only=True, required=False)
    documents = ApplicationDocumentSerializer(many=True, read_only=True)
    events = serializers.SerializerMethodField()
    result = serializers.SerializerMethodField()
    centre = AssignedExamCentreSerializer(read_only=True)
    admit_card_url = serializers.SerializerMethodField()
    certificate_url = serializers.SerializerMethodField()
    admit_card_available = serializers.SerializerMethodField()
    admit_card_generation_status = serializers.SerializerMethodField()
    admit_card_email_status = serializers.SerializerMethodField()
    certificate_available = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    payment_order_id = serializers.SerializerMethodField()

    class Meta:
        model = ExamApplication
        fields = [
            "id", "exam", "exam_id", "application_number", "roll_number", "status", "admit_card_published", "results_published", "full_name", "father_name",
            "mother_name", "date_of_birth", "phone", "email", "school_name", "class_name", "address",
            "notes", "submitted_at", "reviewed_at", "review_notes", "documents", "events", "result",
            "centre", "admit_card_url", "admit_card_available", "admit_card_generation_status", "admit_card_email_status", "admit_card_issued_at", "certificate_url", "certificate_available", "certificate_number", "certificate_issued_at",
            "admit_card_email_sent_at", "admit_card_email_last_error", "certificate_email_sent_at", "certificate_email_last_error",
            "payment_status", "payment_order_id", "created_at", "updated_at",
        ]

        read_only_fields = [
            "id", "exam", "application_number", "roll_number", "status", "admit_card_published", "results_published", "submitted_at", "reviewed_at",
            "review_notes", "documents", "events", "created_at", "updated_at",
            "centre", "admit_card_url", "admit_card_issued_at", "certificate_url", "certificate_number", "certificate_issued_at",
            "admit_card_email_sent_at", "admit_card_email_last_error", "certificate_email_sent_at", "certificate_email_last_error",
            "email",
        ]

    def validate(self, attrs):
        """Keep an application snapshot complete before a payment can start."""
        snapshot_fields = {"full_name", "father_name", "date_of_birth", "phone", "school_name", "class_name", "address"}
        # Staff may update an assigned centre or review metadata without rewriting a
        # historical student's personal snapshot.
        if self.instance and not snapshot_fields.intersection(attrs):
            return attrs
        request = self.context.get("request")
        profile = getattr(getattr(request, "user", None), "student_profile", None)
        profile_values = {
            "full_name": request.user.get_full_name() if request and profile else "",
            "father_name": getattr(profile, "father_name", ""),
            "date_of_birth": getattr(profile, "date_of_birth", None),
            "phone": getattr(profile, "phone", ""),
            "school_name": getattr(profile, "school_name", ""),
            "class_name": getattr(profile, "class_name", ""),
            "address": getattr(profile, "address", ""),
        }
        values = {
            field: attrs.get(field, getattr(self.instance, field, profile_values[field]))
            for field in ["full_name", "father_name", "date_of_birth", "phone", "school_name", "class_name", "address"]
        }
        errors = {}
        labels = {
            "full_name": "Student name", "father_name": "Father's name", "date_of_birth": "Date of birth",
            "phone": "Mobile number", "school_name": "School name", "class_name": "Class", "address": "Address",
        }
        for field, value in values.items():
            if value in (None, "") or (isinstance(value, str) and not value.strip()):
                errors[field] = f"{labels[field]} is required."
        phone = str(values.get("phone") or "")
        phone_digits = "".join(character for character in phone if character.isdigit())
        if phone and not 10 <= len(phone_digits) <= 15:
            errors["phone"] = "Enter a valid mobile number."
        class_name = str(values.get("class_name") or "").strip()
        if class_name and class_name not in {str(number) for number in range(1, 13)}:
            errors["class_name"] = "Select a class from Class 1 to Class 12."
        date_of_birth = values.get("date_of_birth")
        if date_of_birth and date_of_birth > timezone.localdate():
            errors["date_of_birth"] = "Date of birth cannot be in the future."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def get_result(self, obj):
        result = ExamResult.objects.filter(application=obj).first()
        if not result or not obj.results_published:
            return None
        return {
            "id": result.id,
            "obtained_marks": result.obtained_marks,
            "total_marks": result.total_marks,
            "percentage": result.percentage,
            "rank": result.rank,
            "grade": result.grade,
            "is_pass": result.is_pass,
            "remarks": result.remarks,
        }

    def get_payment_status(self, obj):
        latest_payment = obj.cashfree_payments.first()
        if latest_payment:
            return latest_payment.status
        if obj.exam.fee <= 0:
            return "not_required"
        return "unpaid"

    def get_payment_order_id(self, obj):
        payment = obj.cashfree_payments.first()
        return payment.order_id if payment and payment.payment_method == CashfreeExamPayment.Method.CASHFREE else None

    def _file_url(self, obj, field):
        stored = getattr(obj, field)
        if not stored:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(stored.url) if request else stored.url

    def get_admit_card_url(self, obj):
        if not self.get_admit_card_available(obj):
            return None
        request = self.context.get("request")
        url = f"/api/v1/applications/{obj.pk}/admit-card/"
        return request.build_absolute_uri(url) if request else url

    def get_admit_card_available(self, obj):
        return bool(
            obj.status == ExamApplication.Status.APPROVED
            and obj.admit_card_published
            and (not obj.exam.centres.exists() or obj.centre_id)
            and self.get_admit_card_generation_status(obj) == "ready"
        )

    def get_admit_card_generation_status(self, obj):
        if not obj.admit_card_published:
            return "not_published"
        if obj.exam.centres.exists() and not obj.centre_id:
            return "centre_missing"
        if not obj.admit_card_file:
            return "generation_failed" if obj.admit_card_generation_last_error else "needs_generation"
        try:
            if obj.admit_card_file.storage.exists(obj.admit_card_file.name):
                return "ready"
            return "generation_failed" if obj.admit_card_generation_last_error else "needs_generation"
        except OSError:
            return "needs_generation"

    def get_admit_card_email_status(self, obj):
        if obj.admit_card_email_sent_at:
            return "accepted"
        if obj.admit_card_email_last_error:
            return "failed"
        if obj.admit_card_published and obj.email and self.get_admit_card_generation_status(obj) == "ready":
            return "pending"
        return "not_queued"

    def get_certificate_url(self, obj):
        if not obj.results_published:
            return None
        return self._file_url(obj, "certificate_file")

    def get_certificate_available(self, obj):
        return bool(
            obj.status == ExamApplication.Status.APPROVED
            and obj.results_published
            and ExamResult.objects.filter(application=obj).exists()
        )

    def get_events(self, obj):
        return [
            {
                "id": event.id,
                "event_type": event.event_type,
                "from_status": event.from_status,
                "to_status": event.to_status,
                "note": event.note,
                "actor": event.actor.username if event.actor else None,
                "created_at": event.created_at,
            }
            for event in obj.events.select_related("actor").all()
        ]


class PublicApplicationLookupSerializer(serializers.Serializer):
    roll_number = serializers.CharField(max_length=80, required=False)
    application_number = serializers.CharField(max_length=80, required=False)
    date_of_birth = serializers.DateField()

    def validate(self, attrs):
        identifier = (attrs.get("roll_number") or attrs.get("application_number") or "").strip()
        if not identifier:
            raise serializers.ValidationError({"roll_number": "Enter your roll number."})
        attrs["identifier"] = identifier
        return attrs


class ExamGrievanceSerializer(serializers.ModelSerializer):
    application_id = serializers.PrimaryKeyRelatedField(source="application", queryset=ExamApplication.objects.all())
    application_number = serializers.CharField(source="application.application_number", read_only=True)
    exam_name = serializers.CharField(source="application.exam.name", read_only=True)
    attachment_url = serializers.SerializerMethodField()
    responded_by_name = serializers.CharField(source="responded_by.username", read_only=True, allow_null=True)

    class Meta:
        model = ExamGrievance
        fields = [
            "id", "application_id", "application_number", "exam_name", "message", "attachment",
            "attachment_url", "status", "response", "responded_by_name", "responded_at", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "attachment_url", "responded_by_name", "responded_at", "created_at", "updated_at"]

    def validate_attachment(self, value):
        if value and value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("Attachment must be 10 MB or smaller.")
        return value

    def get_attachment_url(self, obj):
        if not obj.attachment:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.attachment.url) if request else obj.attachment.url


class StudentExamGrievanceSerializer(ExamGrievanceSerializer):
    class Meta(ExamGrievanceSerializer.Meta):
        read_only_fields = ExamGrievanceSerializer.Meta.read_only_fields + ["status", "response"]

    def validate_application_id(self, application):
        profile, _ = StudentProfile.objects.get_or_create(user=self.context["request"].user)
        if application.student_id != profile.id:
            raise serializers.ValidationError("Choose one of your own exam applications.")
        if application.status == ExamApplication.Status.DRAFT:
            raise serializers.ValidationError("Submit the application before raising a grievance.")
        return application


class StaffExamGrievanceSerializer(ExamGrievanceSerializer):
    class Meta(ExamGrievanceSerializer.Meta):
        read_only_fields = ExamGrievanceSerializer.Meta.read_only_fields + ["application_id", "message", "attachment"]


class StaffApplicationSerializer(ApplicationSerializer):
    exam = StaffExamSerializer(read_only=True)
    centre_id = serializers.PrimaryKeyRelatedField(
        source="centre", queryset=ExamCentre.objects.all(), required=False, allow_null=True,
    )
    grievance_count = serializers.SerializerMethodField()

    class Meta(ApplicationSerializer.Meta):
        fields = ApplicationSerializer.Meta.fields + ["centre_id", "grievance_count"]

    def get_grievance_count(self, obj):
        return getattr(obj, "grievance_count", obj.grievances.count())

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["class_name"] = getattr(instance, "recorded_class", instance.class_name) or ""
        data["school_name"] = getattr(instance, "recorded_school", instance.school_name) or ""
        return data

    def validate_centre_id(self, centre):
        if centre is None:
            return centre
        exam = self.instance.exam if self.instance else self.initial_data.get("exam_id")
        if isinstance(exam, str):
            exam = Exam.objects.filter(pk=exam).first()
        if exam and not exam.centres.filter(pk=centre.pk).exists():
            raise serializers.ValidationError("Select a centre assigned to this examination.")
        if not centre.is_active and (not self.instance or self.instance.centre_id != centre.pk):
            raise serializers.ValidationError("This centre is inactive and cannot be newly assigned.")
        if centre.capacity and exam and centre.applications.filter(exam=exam).exclude(pk=getattr(self.instance, "pk", None)).count() >= centre.capacity:
            raise serializers.ValidationError("This centre has reached its seating capacity.")
        return centre


class StaffCashfreeExamPaymentSerializer(serializers.ModelSerializer):
    application_number = serializers.CharField(source="application.application_number", read_only=True, allow_null=True)
    student_name = serializers.CharField(source="application.full_name", read_only=True)
    student_email = serializers.EmailField(source="application.email", read_only=True)
    exam_name = serializers.CharField(source="application.exam.name", read_only=True)
    session_name = serializers.CharField(source="application.exam.session.name", read_only=True, allow_null=True)
    manually_accepted_by_name = serializers.CharField(source="manually_accepted_by.username", read_only=True, allow_null=True)

    class Meta:
        model = CashfreeExamPayment
        fields = [
            "id", "application_number", "student_name", "student_email", "exam_name", "session_name",
            "order_id", "amount", "currency", "status", "payment_method", "cf_payment_id",
            "manual_reference", "manually_accepted_by_name", "manually_accepted_at", "paid_at", "created_at",
        ]


class StaffExamResultSerializer(serializers.ModelSerializer):
    application_id = serializers.PrimaryKeyRelatedField(
        source="application", queryset=ExamApplication.objects.select_related("exam"), required=False,
    )
    application_number = serializers.CharField(source="application.application_number", read_only=True)
    student_name = serializers.CharField(source="application.full_name", read_only=True)
    exam_name = serializers.CharField(source="exam.name", read_only=True)
    copy_file_name = serializers.SerializerMethodField()
    copy_file_url = serializers.SerializerMethodField()
    pending_correction = serializers.SerializerMethodField()

    class Meta:
        model = ExamResult
        fields = [
            "id", "exam", "exam_name", "application_id", "application_number", "student_name",
            "roll_number", "total_marks", "obtained_marks", "percentage", "rank", "grade",
            "is_pass", "copy_status", "copy_file_name", "copy_file_url", "pending_correction", "remarks", "updated_at",
        ]
        read_only_fields = ["id", "exam", "exam_name", "application_number", "student_name", "updated_at"]

    def get_copy_file_name(self, obj):
        return Path(obj.omr_file.name).name if obj.omr_file else (obj.copy_file.name if obj.copy_file_id else None)

    def get_copy_file_url(self, obj):
        if obj.omr_file:
            request = self.context.get("request")
            url = f"/api/v1/staff/exam-results/{obj.pk}/omr/"
            return request.build_absolute_uri(url) if request else url
        if not obj.copy_file_id or not obj.copy_file.file:
            return None
        request = self.context.get("request")
        url = obj.copy_file.file.url
        return request.build_absolute_uri(url) if request else url

    def get_pending_correction(self, obj):
        return bool(obj.pending_data or obj.pending_omr_file)

    def validate_application_id(self, application):
        if application.status != ExamApplication.Status.APPROVED:
            raise serializers.ValidationError("Results can only be entered for approved applications.")
        return application

    def validate(self, attrs):
        if not self.instance and not attrs.get("application"):
            raise serializers.ValidationError({"application_id": "Choose an approved application."})
        if self.instance and attrs.get("application") and attrs["application"] != self.instance.application:
            raise serializers.ValidationError({"application_id": "A result cannot be moved to another enrollment."})
        total = attrs.get("total_marks", getattr(self.instance, "total_marks", None))
        obtained = attrs.get("obtained_marks", getattr(self.instance, "obtained_marks", None))
        if total is not None and total < 0:
            raise serializers.ValidationError({"total_marks": "Total marks cannot be negative."})
        if obtained is not None and obtained < 0:
            raise serializers.ValidationError({"obtained_marks": "Obtained marks cannot be negative."})
        if total is not None and obtained is not None and obtained > total:
            raise serializers.ValidationError({"obtained_marks": "Obtained marks cannot exceed total marks."})
        if total:
            from decimal import Decimal, ROUND_HALF_UP

            attrs["percentage"] = (Decimal(obtained or 0) * 100 / Decimal(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        elif total == 0:
            attrs["percentage"] = None
        return attrs

    def create(self, validated_data):
        application = validated_data["application"]
        validated_data.setdefault("exam", application.exam)
        validated_data.setdefault("roll_number", application.roll_number or "")
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("application", None)
        if instance.application_id:
            validated_data["roll_number"] = instance.application.roll_number or ""
        return super().update(instance, validated_data)


class LegacyRegistrationHistorySerializer(serializers.ModelSerializer):
    examination_name = serializers.SerializerMethodField()
    admit_card_url = serializers.SerializerMethodField()
    result_url = serializers.SerializerMethodField()
    certificate_url = serializers.SerializerMethodField()

    class Meta:
        model = ExamRegistration
        fields = [
            "id", "examination_name", "full_name", "roll_number", "date_of_birth", "school_name",
            "class_name", "examination_center", "center_address", "result_status", "marks_obtained",
            "total_marks", "rank", "remarks", "admit_card_url", "result_url", "certificate_url", "created_at",
        ]

    def get_examination_name(self, obj):
        return "Legacy HBPL Examination"

    def _file_url(self, obj, field_name, is_published):
        file_field = getattr(obj, field_name)
        if not is_published or not file_field:
            return None
        try:
            url = file_field.url
        except (ValueError, OSError):
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def get_admit_card_url(self, obj):
        return self._file_url(obj, "admit_card_file", obj.publish_admit_card)

    def get_result_url(self, obj):
        return self._file_url(obj, "result_file", obj.result_status == ExamRegistration.ResultStatus.PUBLISHED)

    def get_certificate_url(self, obj):
        return self._file_url(obj, "participation_certificate_file", obj.publish_participation_certificate)


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=8, write_only=True)
    full_name = serializers.CharField(max_length=200)
    gender = serializers.ChoiceField(choices=StudentProfile.Gender.choices)
    phone = serializers.CharField(max_length=30)
    date_of_birth = serializers.DateField()
    father_name = serializers.CharField(max_length=200)
    mother_name = serializers.CharField(max_length=200)
    school_name = serializers.CharField(max_length=300)
    class_name = serializers.CharField(max_length=100)
    address = serializers.CharField()
    aadhaar_number = serializers.CharField(write_only=True, trim_whitespace=False)
    photo = serializers.ImageField()
    signature = serializers.ImageField()

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(Q(username__iexact=value) | Q(email__iexact=value)).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_full_name(self, value):
        value = " ".join(value.split())
        if not value:
            raise serializers.ValidationError("Enter your full name.")
        return value

    def validate_photo(self, value):
        return StudentProfileSerializer().validate_photo(value)

    def validate_signature(self, value):
        return StudentProfileSerializer().validate_signature(value)

    def validate_aadhaar_number(self, value):
        return StudentProfileSerializer().validate_aadhaar_number(value)

    def create(self, validated_data):
        aadhaar_number = validated_data.pop("aadhaar_number")
        profile_fields = (
            "gender", "phone", "date_of_birth", "father_name", "mother_name", "school_name",
            "class_name", "address", "photo", "signature",
        )
        profile_data = {field: validated_data.pop(field) for field in profile_fields}
        full_name = validated_data.pop("full_name")
        email = validated_data["email"]
        first_name, _, last_name = full_name.partition(" ")
        with transaction.atomic():
            user = User.objects.create_user(
                username=email,
                email=email,
                first_name=first_name,
                last_name=last_name,
                password=validated_data["password"],
            )
            profile = StudentProfile.objects.create(user=user, email_verified=False, **profile_data)
            profile.set_aadhaar_number(aadhaar_number)
            profile.save(update_fields=["encrypted_aadhaar_number", "updated_at"])
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        identifier = attrs["email"].strip().lower()
        user = authenticate(username=identifier, password=attrs["password"])
        if user is None:
            user = User.objects.filter(email__iexact=identifier).first()
            if user:
                user = authenticate(username=user.username, password=attrs["password"])
        if user is None or not user.is_active:
            raise serializers.ValidationError("Invalid email or password.")
        profile = StudentProfile.objects.filter(user=user).first()
        if profile and not profile.email_verified:
            raise serializers.ValidationError("Please verify your email before logging in.")
        attrs["user"] = user
        return attrs


def _send_verification_code(user):
    code = f"{secrets.randbelow(1_000_000):06d}"
    StudentEmailVerification.objects.update_or_create(
        user=user,
        defaults={
            "code_hash": make_password(code),
            "expires_at": timezone.now() + timedelta(minutes=15),
            "attempts": 0,
            "verified_at": None,
        },
    )
    send_templated_email(
        subject="Verify your HBPL student account",
        recipients=[user.email],
        template_name="core/emails/student_email_verification",
        context={"code": code},
        fail_silently=True,
    )


class PublicSessionListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = SessionSerializer
    queryset = ExaminationSession.objects.filter(is_active=True, is_published=True)


class PublicResultSessionListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        sessions = ExaminationSession.objects.filter(is_published=True).order_by("-sort_order", "-created_at")
        data = [{"id": session.id, "code": session.code, "name": session.name} for session in sessions]
        from api.models import ExamRegistration
        if ExamRegistration.objects.filter(result_status=ExamRegistration.ResultStatus.PUBLISHED).exists():
            data.append({"id": "legacy", "code": "legacy-2026", "name": "2026 · Legacy results"})
        return Response(data)


class PublicSchoolListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = SchoolSuggestionSerializer
    queryset = School.objects.filter(is_active=True).only("id", "name")


class PublicExamListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicExamDetailSerializer

    def get_queryset(self):
        return Exam.objects.filter(
            is_published=True,
            session__is_active=True,
            session__is_published=True,
        ).select_related("session", "category").prefetch_related("sample_papers", "prizes")


class PublicExamDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicExamDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return Exam.objects.filter(
            is_published=True,
            session__is_active=True,
            session__is_published=True,
        ).select_related("session", "category").prefetch_related("sample_papers")


def _public_application_from_lookup(data):
    from django.db.models import Q
    matches = list(
        ExamApplication.objects.select_related("exam", "exam__session", "student", "centre", "result__copy_file")
        .prefetch_related("documents").filter(
            Q(roll_number__iexact=data["identifier"]) | Q(application_number__iexact=data["identifier"]),
            date_of_birth=data["date_of_birth"],
        )[:2]
    )
    if len(matches) != 1:
        raise Http404
    return matches[0]


def _render_and_store_admit_card(application, force=False):
    previous_file_name = application.admit_card_file.name if application.admit_card_file else ""
    if application.admit_card_file and application.roll_number and not force:
        try:
            with application.admit_card_file.storage.open(application.admit_card_file.name, "rb") as stored:
                pdf = stored.read()
            if application.admit_card_generation_last_error:
                application.admit_card_generation_last_error = ""
                application.save(update_fields=["admit_card_generation_last_error", "updated_at"])
            return pdf
        except (OSError, ValueError):
            logger.exception("Could not read stored admit card for application id=%s", application.pk)
    try:
        documents = {document.document_type: document.file for document in application.documents.all() if document.file}
        centre = application.centre
        published_plan = ExamSeatingPlan.objects.filter(
            exam=application.exam, centre=centre, status="published",
        ).first() if centre else None
        draft_plan_exists = bool(centre and ExamSeatingPlan.objects.filter(
            exam=application.exam, centre=centre, status="draft",
        ).exists())
        if draft_plan_exists and not published_plan:
            raise ValueError("Publish this centre's seating plan before generating the admit card so room, desk, and seat details are included.")
        assignment = next(
            (row for row in published_plan.assignments if row.get("application_id") == application.pk),
            None,
        ) if published_plan else None
        if published_plan and not assignment:
            raise ValueError("This student has no seat in the published seating plan. Update and publish the plan before generating the admit card.")
        room = published_plan.rooms[assignment["room"]] if assignment else {}
        desk = room.get("desks", [])[assignment["desk"]] if assignment else {}
        roll_number = application.roll_number or _issue_exam_roll_number(application)
        registration = SimpleNamespace(
            full_name=application.full_name, date_of_birth=application.date_of_birth,
            enrollment_number=application.application_number or "",
            roll_number=roll_number, class_name=application.class_name,
            school_name=application.school_name, examination_center=centre.name if centre else "", center_address="",
            centre=centre, seat_assignment={
                "room": room.get("label", ""), "desk": desk.get("label", ""), "seat": assignment.get("seat", ""),
            } if assignment else {},
            student_photo=documents.get(ApplicationDocument.DocumentType.PHOTO) or application.student.photo,
            student_signature=documents.get(ApplicationDocument.DocumentType.SIGNATURE) or application.student.signature,
        )
        centre_address = ", ".join(filter(None, [
            getattr(centre, "address", ""), getattr(centre, "city", ""), getattr(centre, "district", ""),
            getattr(centre, "state", ""), getattr(centre, "postal_code", ""),
        ]))
        registration.center_address = centre_address
        pdf = generate_admit_card(
            registration,
            template_path=application.exam.admit_card_template.path if application.exam.admit_card_template else None,
            exam=application.exam,
        )
        application.admit_card_file.save(
            f"HBPL-{application.application_number or application.pk}-admit-card.pdf",
            ContentFile(pdf), save=False,
        )
        application.admit_card_issued_at = timezone.now()
        application.admit_card_generation_last_error = ""
        application.roll_number = roll_number
        application.save(update_fields=["roll_number", "admit_card_file", "admit_card_issued_at", "admit_card_generation_last_error", "updated_at"])
        if previous_file_name and previous_file_name != application.admit_card_file.name:
            application.admit_card_file.storage.delete(previous_file_name)
        return pdf
    except Exception as exc:
        application.admit_card_generation_last_error = f"PDF generation failed ({type(exc).__name__}). Check Django logs for this enrollment."
        application.save(update_fields=["admit_card_generation_last_error", "updated_at"])
        raise


def _admit_card_download_response(application):
    if application.status != ExamApplication.Status.APPROVED:
        return Response({"detail": "Your enrollment must be approved before its admit card can be downloaded."}, status=status.HTTP_400_BAD_REQUEST)
    if not application.admit_card_published:
        return Response({"detail": "This admit card has not been released yet."}, status=status.HTTP_400_BAD_REQUEST)
    if application.exam.centres.exists() and not application.centre_id:
        return Response({"detail": "Your examination centre has not been assigned yet."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        pdf = _render_and_store_admit_card(application)
    except Exception:
        logger.exception("Could not render admit card for application id=%s", application.pk)
        return Response({"detail": "We could not generate your admit card right now. Please try again shortly."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="HBPL-{application.application_number or application.pk}-admit-card.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


def _certificate_download_response(application):
    result = ExamResult.objects.filter(application=application).first()
    if application.status != ExamApplication.Status.APPROVED or not application.results_published or not result:
        return Response({"detail": "This certificate has not been released yet."}, status=status.HTTP_400_BAD_REQUEST)
    certificate_number = application.certificate_number or f"{(application.exam.code or 'HBPL').upper()}-CERT-{application.application_number or application.pk}"
    issued_at = application.certificate_issued_at or timezone.now()
    try:
        pdf = generate_participation_certificate(
            SimpleNamespace(full_name=application.full_name, class_name=application.class_name, school_name=application.school_name,
                            student_photo=application.student.photo, certificate_issued_at=issued_at),
            template_path=application.exam.certificate_template.path if application.exam.certificate_template else None,
            exam=application.exam, result=result, certificate_number=certificate_number,
        )
    except Exception:
        logger.exception("Could not render certificate for application id=%s", application.pk)
        return Response({"detail": "We could not generate your certificate right now. Please try again shortly."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if not application.certificate_number:
        application.certificate_number = certificate_number
        application.certificate_issued_at = issued_at
        application.save(update_fields=["certificate_number", "certificate_issued_at", "updated_at"])
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="HBPL-{certificate_number}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


class PublicApplicationLookupView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "student_login"

    def post(self, request):
        serializer = PublicApplicationLookupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = _public_application_from_lookup(serializer.validated_data)
        result = ExamResult.objects.filter(application=application).select_related("copy_file").first()
        result_is_available = bool(application.status == ExamApplication.Status.APPROVED and application.results_published and result)
        admit_card_available = bool(application.status == ExamApplication.Status.APPROVED and application.admit_card_published and (not application.exam.centres.exists() or application.centre_id))
        return Response({
            "application_number": application.application_number,
            "roll_number": application.roll_number,
            "student_name": application.full_name,
            "exam_name": application.exam.name,
            "session_name": application.exam.session.name if application.exam.session_id else "",
            "class_name": application.class_name,
            "date_of_birth": application.date_of_birth,
            "admit_card_available": admit_card_available,
            "results_published": result_is_available,
            "certificate_available": result_is_available,
            "exam_copy_available": bool(result_is_available and result.copy_file_id and result.copy_file.file),
            "result": {
                "obtained_marks": result.obtained_marks, "total_marks": result.total_marks, "percentage": result.percentage,
                "rank": result.rank, "grade": result.grade, "is_pass": result.is_pass, "remarks": result.remarks,
            } if result_is_available else None,
        })


class PublicApplicationDocumentDownloadView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "student_login"

    def post(self, request, document):
        serializer = PublicApplicationLookupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = _public_application_from_lookup(serializer.validated_data)
        if document == "admit-card":
            return _admit_card_download_response(application)
        if document == "certificate":
            return _certificate_download_response(application)
        result = ExamResult.objects.filter(application=application).select_related("copy_file").first()
        if not result or application.status != ExamApplication.Status.APPROVED or not application.results_published or not result.copy_file_id or not result.copy_file.file:
            return Response({"detail": "No checked exam copy has been uploaded yet."}, status=status.HTTP_404_NOT_FOUND)
        result.copy_file.file.open("rb")
        response = FileResponse(result.copy_file.file, as_attachment=True, filename=Path(result.copy_file.file.name).name)
        response["Cache-Control"] = "private, no-store"
        return response


def _class_number(value):
    text = str(value or "").strip().lower().replace("grade", "").replace("class", "").strip()
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def is_student_eligible(exam, profile):
    allowed = exam.allowed_classes or []
    if not allowed:
        return True
    student_class = _class_number(profile.class_name)
    if student_class is None:
        return False
    return student_class in {_class_number(item) for item in allowed if _class_number(item) is not None}


def missing_exam_profile_items(profile):
    missing = []
    if not profile.photo:
        missing.append("student photo")
    if not profile.signature:
        missing.append("signature")
    if not profile.get_aadhaar_last_four():
        missing.append("Aadhaar number")
    return missing


def is_exam_registration_open(exam, now=None):
    """Use the configured aware timestamps as the source of truth for the window."""
    now = now or timezone.now()
    if (
        not exam.is_published
        or not exam.session
        or not exam.session.is_active
        or not exam.session.is_published
        or exam.status in {Exam.Status.REGISTRATION_CLOSED, Exam.Status.ONGOING, Exam.Status.COMPLETED}
    ):
        return False
    if exam.status != Exam.Status.REGISTRATION_OPEN and not (exam.registration_start and exam.registration_end):
        return False
    return not (
        (exam.registration_start and now < exam.registration_start)
        or (exam.registration_end and now > exam.registration_end)
    )


def registration_unavailable_message(exam, now=None):
    now = now or timezone.now()
    if exam.registration_start and now < exam.registration_start:
        return "Registration has not opened yet."
    if exam.registration_end and now > exam.registration_end:
        return "Registration is closed."
    return "This exam is not accepting applications."


class MyEligibleExamListView(generics.ListAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ExamSerializer

    def get_queryset(self):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        submitted_exam_ids = ExamApplication.objects.filter(student=profile).exclude(
            status__in=[ExamApplication.Status.DRAFT, ExamApplication.Status.CORRECTION_REQUIRED]
        ).values_list("exam_id", flat=True)
        exams = Exam.objects.filter(
            is_published=True,
            session__is_active=True,
            session__is_published=True,
        ).exclude(id__in=submitted_exam_ids).select_related("session", "category")
        return [exam for exam in exams if is_student_eligible(exam, profile)]


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        _send_verification_code(user)
        return Response({"detail": "Account created. Check your email for the verification code.", "user": StudentProfileSerializer(user.student_profile).data}, status=status.HTTP_201_CREATED)


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        code = str(request.data.get("code", "")).strip()
        user = User.objects.filter(email__iexact=email).first()
        verification = StudentEmailVerification.objects.filter(user=user).first() if user else None
        if not verification or verification.verified_at or verification.expires_at < timezone.now():
            return Response({"detail": "This verification code is invalid or expired."}, status=status.HTTP_400_BAD_REQUEST)
        if verification.attempts >= 5:
            return Response({"detail": "Too many attempts. Request a new code."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        verification.attempts += 1
        verification.save(update_fields=["attempts"])
        if not check_password(code, verification.code_hash):
            return Response({"detail": "Incorrect verification code."}, status=status.HTTP_400_BAD_REQUEST)
        verification.verified_at = timezone.now()
        verification.save(update_fields=["verified_at"])
        StudentProfile.objects.filter(user=user).update(email_verified=True)
        send_templated_email(
            subject="Your HBPL student registration is complete",
            recipients=[user.email],
            template_name="core/emails/student_registration_success",
            context={"student_name": user.get_full_name() or "student"},
            fail_silently=True,
        )
        return Response({"detail": "Email verified. Your registration is complete; you can now log in."})


class ResendVerificationView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        user = User.objects.filter(email__iexact=email).first()
        if user:
            profile = StudentProfile.objects.filter(user=user).first()
            if profile and not profile.email_verified:
                _send_verification_code(user)
        return Response({"detail": "If the account exists and is unverified, a new code has been sent."})


class StudentPasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "student_password_reset"

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True).first() if email else None
        if user and StudentProfile.objects.filter(user=user, email_verified=True).exists():
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            from .tasks import send_student_password_reset_email

            try:
                send_student_password_reset_email.delay(user.pk, uid, token)
            except Exception:
                # Keep the response indistinguishable for known and unknown addresses.
                import logging
                logging.getLogger(__name__).exception("Could not queue student password-reset email")
        return Response({"detail": "If a verified account exists for that email, password reset instructions have been sent."})


class StudentPasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "student_password_reset_confirm"

    def post(self, request):
        uid = str(request.data.get("uid", ""))
        token = str(request.data.get("token", ""))
        password = str(request.data.get("password", ""))
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            user = None
        if not user or not default_token_generator.check_token(user, token):
            return Response({"detail": "This password reset link is invalid or has expired."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            return Response({"password": list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(password)
        user.save(update_fields=["password"])
        Token.objects.filter(user=user).delete()
        return Response({"detail": "Password updated. Please log in with your new password."})


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token, _ = Token.objects.get_or_create(user=user)
        profile, _ = StudentProfile.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": StudentProfileSerializer(profile).data})


class MeView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        return Response(StudentProfileSerializer(profile, context={"request": request}).data)

    def patch(self, request):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        serializer = StudentProfileSerializer(profile, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if "full_name" in request.data:
            parts = request.data.get("full_name", "").strip().split(maxsplit=1)
            request.user.first_name = parts[0] if parts else ""
            request.user.last_name = parts[1] if len(parts) > 1 else ""
            request.user.save(update_fields=["first_name", "last_name"])
        return Response(StudentProfileSerializer(profile, context={"request": request}).data)


class MyApplicationListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ApplicationSerializer

    def get_queryset(self):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        return ExamApplication.objects.filter(student=profile).select_related("exam", "exam__session", "student")

    def perform_create(self, serializer):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        exam = serializer.validated_data.get("exam")
        if not exam:
            raise serializers.ValidationError({"exam_id": "This field is required."})
        if not is_exam_registration_open(exam):
            raise serializers.ValidationError({"exam_id": registration_unavailable_message(exam)})
        values = serializer.validated_data
        original_class = profile.class_name
        profile.class_name = values.get("class_name") or profile.class_name
        if not is_student_eligible(exam, profile):
            profile.class_name = original_class
            raise serializers.ValidationError({"exam_id": "This examination is not available for your class."})
        for field in ["phone", "father_name", "mother_name", "date_of_birth", "school_name", "class_name", "address"]:
            value = values.get(field)
            if value not in (None, ""):
                setattr(profile, field, value)
        profile.save(update_fields=["phone", "father_name", "mother_name", "date_of_birth", "school_name", "class_name", "address", "updated_at"])
        serializer.save(
            student=profile,
            email=values.get("email") or profile.user.email,
            phone=values.get("phone") or profile.phone,
            father_name=values.get("father_name") or profile.father_name,
            mother_name=values.get("mother_name") or profile.mother_name,
            date_of_birth=values.get("date_of_birth") or profile.date_of_birth,
            school_name=values.get("school_name") or profile.school_name,
            class_name=values.get("class_name") or profile.class_name,
            address=values.get("address") or profile.address,
            full_name=values.get("full_name") or profile.user.get_full_name() or profile.user.username,
        )


class MyApplicationHistoryView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        applications = ExamApplication.objects.filter(student=profile).select_related("exam", "exam__session", "student")
        session_id = request.query_params.get("session")
        if session_id:
            applications = applications.filter(exam__session_id=session_id)
        legacy = ExamRegistration.objects.filter(email__iexact=request.user.email).order_by("-created_at")
        return Response({
            "applications": ApplicationSerializer(applications, many=True, context={"request": request}).data,
            "legacy_registrations": LegacyRegistrationHistorySerializer(legacy, many=True, context={"request": request}).data,
        })


class MyResultListView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        results = ExamResult.objects.filter(
            application__student=profile,
            application__results_published=True,
        ).select_related("exam", "exam__session", "application")
        session_id = request.query_params.get("session")
        if session_id:
            results = results.filter(exam__session_id=session_id)
        return Response([
            {
                "id": result.id,
                "exam": result.exam.name,
                "session": result.exam.session.name if result.exam.session else "",
                "session_id": result.exam.session_id,
                "application_number": result.application.application_number if result.application else None,
                "obtained_marks": result.obtained_marks,
                "total_marks": result.total_marks,
                "percentage": result.percentage,
                "rank": result.rank,
                "grade": result.grade,
                "is_pass": result.is_pass,
                "remarks": result.remarks,
                "omr_available": bool(result.omr_file),
            }
            for result in results
        ])


class MyResultOMRDownloadView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        result = get_object_or_404(
            ExamResult.objects.select_related("application"), pk=pk,
            application__student__user=request.user,
            application__status=ExamApplication.Status.APPROVED,
            application__results_published=True,
        )
        if not result.omr_file:
            return Response({"detail": "No OMR copy has been released."}, status=status.HTTP_404_NOT_FOUND)
        result.omr_file.open("rb")
        response = FileResponse(result.omr_file, as_attachment=True, filename=f"{result.application.application_number}-OMR.pdf", content_type="application/pdf")
        response["Cache-Control"] = "private, no-store"
        return response


class MyGrievanceListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = StudentExamGrievanceSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        return ExamGrievance.objects.filter(application__student=profile).select_related("application__exam", "responded_by")

    def perform_create(self, serializer):
        serializer.save()


class MyApplicationDetailView(generics.RetrieveUpdateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ApplicationSerializer

    def get_queryset(self):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        return ExamApplication.objects.filter(student=profile).select_related("exam", "exam__session", "student")

    def perform_update(self, serializer):
        application = self.get_object()
        if application.status not in [ExamApplication.Status.DRAFT, ExamApplication.Status.CORRECTION_REQUIRED]:
            raise serializers.ValidationError("Only draft or correction-required applications can be edited.")
        updated = serializer.save()
        profile = updated.student
        for field in ["phone", "father_name", "mother_name", "date_of_birth", "school_name", "class_name", "address"]:
            value = getattr(updated, field)
            if value not in (None, ""):
                setattr(profile, field, value)
        profile.save(update_fields=["phone", "father_name", "mother_name", "date_of_birth", "school_name", "class_name", "address", "updated_at"])


class MyApplicationFormDownloadView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        application = get_object_or_404(
            ExamApplication.objects.select_related("exam", "exam__session", "student", "centre")
            .prefetch_related("documents"),
            pk=pk,
            student=profile,
        )
        if not application.application_number:
            return Response({"detail": "Submit your enrollment before downloading its form."}, status=status.HTTP_400_BAD_REQUEST)

        buffer = BytesIO()
        page_width, page_height = A4
        pdf = canvas.Canvas(buffer, pagesize=A4)
        navy = colors.HexColor("#172438")
        gold = colors.HexColor("#b57a19")
        muted = colors.HexColor("#687486")
        ink = colors.HexColor("#243247")
        line = colors.HexColor("#dce2e8")
        left, right = 42, page_width - 42
        content_width = right - left
        y = page_height - 42

        def clean(value):
            return str(value or "- ").replace("\r", " ").replace("\n", " ").encode("latin-1", "replace").decode("latin-1")

        def new_page():
            nonlocal y
            pdf.setFillColor(navy)
            pdf.roundRect(left, page_height - 124, content_width, 82, 10, fill=1, stroke=0)
            pdf.setFillColor(gold)
            pdf.roundRect(left, page_height - 124, 6, 82, 3, fill=1, stroke=0)
            pdf.setFillColor(colors.white)
            pdf.setFont("Helvetica-Bold", 17)
            pdf.drawString(left + 20, page_height - 75, "HBPL | STUDENT EXAMINATION PORTAL")
            pdf.setFont("Helvetica", 10)
            pdf.setFillColor(colors.HexColor("#d5deea"))
            pdf.drawString(left + 20, page_height - 96, "EXAMINATION APPLICATION FORM")
            pdf.setFillColor(colors.white)
            pdf.setFont("Helvetica-Bold", 9)
            pdf.drawRightString(right - 16, page_height - 75, clean(application.application_number))
            y = page_height - 150

        def ensure_space(height):
            nonlocal y
            if y - height < 48:
                footer()
                pdf.showPage()
                new_page()

        def footer():
            pdf.setStrokeColor(line)
            pdf.line(left, 38, right, 38)
            pdf.setFillColor(muted)
            pdf.setFont("Helvetica", 8)
            pdf.drawString(left, 25, "Generated from the HBPL student portal")
            pdf.drawRightString(right, 25, clean(application.application_number))

        def section(title):
            nonlocal y
            ensure_space(34)
            y -= 8
            pdf.setFillColor(gold)
            pdf.setFont("Helvetica-Bold", 9)
            pdf.drawString(left, y, title.upper())
            y -= 8
            pdf.setStrokeColor(line)
            pdf.line(left, y, right, y)
            y -= 18

        def field(label, value, x, top, width):
            value_lines = simpleSplit(clean(value), "Helvetica", 10, width - 4) or ["-"]
            value_lines = value_lines[:3]
            pdf.setFillColor(muted)
            pdf.setFont("Helvetica-Bold", 7)
            pdf.drawString(x, top, clean(label).upper())
            pdf.setFillColor(ink)
            pdf.setFont("Helvetica", 10)
            for index, value_line in enumerate(value_lines):
                pdf.drawString(x, top - 15 - 13 * index, value_line)
            return 23 + (len(value_lines) - 1) * 13

        def two_fields(first, second):
            nonlocal y
            first_height = field(first[0], first[1], left + 2, y, content_width / 2 - 12)
            second_height = field(second[0], second[1], left + content_width / 2, y, content_width / 2 - 4)
            y -= max(first_height, second_height) + 8

        new_page()
        section("Enrollment summary")
        two_fields(("Application number", application.application_number), ("Enrollment status", application.get_status_display()))
        two_fields(("Submitted on", timezone.localtime(application.submitted_at).strftime("%d %B %Y, %I:%M %p") if application.submitted_at else "-"), ("Class", application.class_name))

        section("Examination details")
        two_fields(("Examination", application.exam.name), ("Academic session", application.exam.session.name if application.exam.session else "-"))
        two_fields(("Examination date", application.exam.exam_date.strftime("%d %B %Y") if application.exam.exam_date else "To be announced"), ("Reporting time", application.exam.reporting_time or "To be announced"))
        exam_time = " - ".join(filter(None, [application.exam.exam_start_time, application.exam.exam_end_time])) or "To be announced"
        two_fields(("Examination time", exam_time), ("Application fee", f"INR {application.exam.fee}" if application.exam.fee else "No fee"))
        centre = application.centre
        centre_address = ", ".join(filter(None, [centre.address, centre.city, centre.district, centre.state, centre.postal_code])) if centre else "To be assigned"
        two_fields(("Examination centre", centre.name if centre else "To be assigned"), ("Centre address", centre_address))

        ensure_space(135)
        section("Payment details")
        payment = (
            application.cashfree_payments.filter(status=CashfreeExamPayment.Status.PAID).order_by("-paid_at", "-created_at").first()
            or application.cashfree_payments.order_by("-created_at").first()
        )
        payment_status = (
            "Paid" if payment and payment.status == CashfreeExamPayment.Status.PAID
            else "Not required" if application.exam.fee <= 0
            else payment.get_status_display() if payment else "Unpaid"
        )
        amount_paid = f"{payment.currency} {payment.amount:.2f}" if payment and payment.status == CashfreeExamPayment.Status.PAID else "INR 0.00"
        two_fields(("Payment status", payment_status), ("Amount paid", amount_paid))
        payment_reference = (
            payment.manual_reference if payment.payment_method == CashfreeExamPayment.Method.MANUAL
            else "No payment required" if payment.payment_method == CashfreeExamPayment.Method.NO_CHARGE
            else payment.cf_payment_id or payment.order_id
        ) if payment else "-"
        two_fields(("Payment order ID", payment.order_id if payment else "-"), ("Payment method", payment.get_payment_method_display() if payment else "-"))
        paid_at = timezone.localtime(payment.paid_at).strftime("%d %B %Y, %I:%M %p") if payment and payment.paid_at else "-"
        two_fields(("Payment reference", payment_reference), ("Paid on", paid_at))

        section("Student details")
        photo_doc = next((doc for doc in application.documents.all() if doc.document_type == ApplicationDocument.DocumentType.PHOTO), None)
        signature_doc = next((doc for doc in application.documents.all() if doc.document_type == ApplicationDocument.DocumentType.SIGNATURE), None)
        photo_field = (photo_doc.file if photo_doc and photo_doc.file else application.student.photo)
        signature_field = (signature_doc.file if signature_doc and signature_doc.file else application.student.signature)
        image_x, image_y, image_w, image_h = right - 88, y - 106, 76, 96
        pdf.setStrokeColor(line)
        pdf.roundRect(image_x, image_y, image_w, image_h, 4, fill=0, stroke=1)
        try:
            if photo_field:
                photo_field.open("rb")
                image = ImageReader(BytesIO(photo_field.read()))
                photo_field.close()
                image_width, image_height = image.getSize()
                scale = min((image_w - 6) / image_width, (image_h - 6) / image_height)
                pdf.drawImage(image, image_x + (image_w - image_width * scale) / 2, image_y + (image_h - image_height * scale) / 2, image_width * scale, image_height * scale, preserveAspectRatio=True, mask="auto")
        except (OSError, ValueError, TypeError):
            pass
        info_width = content_width - 104
        field("Full name", application.full_name, left + 2, y, info_width)
        y -= 34
        field("Date of birth", application.date_of_birth.strftime("%d %B %Y") if application.date_of_birth else "-", left + 2, y, info_width)
        y -= 34
        field("Father's name", application.father_name, left + 2, y, info_width)
        y -= 34
        field("Mother's name", application.mother_name, left + 2, y, info_width)
        y -= 34
        field("Phone number", application.phone, left + 2, y, info_width)
        y -= 34
        two_fields(("Email address", application.email), ("School", application.school_name))
        address_height = field("Residential address", application.address, left + 2, y, content_width)
        y -= address_height + 8

        section("Student declaration")
        declaration = "I confirm that the information provided in this examination enrollment is correct to the best of my knowledge."
        for text_line in simpleSplit(declaration, "Helvetica", 9, content_width):
            pdf.setFillColor(ink)
            pdf.setFont("Helvetica", 9)
            pdf.drawString(left + 2, y, text_line)
            y -= 14
        y -= 42
        ensure_space(72)
        pdf.setStrokeColor(muted)
        pdf.line(right - 178, y, right, y)
        if signature_field:
            try:
                signature_field.open("rb")
                signature_image = ImageReader(BytesIO(signature_field.read()))
                signature_field.close()
                sig_w, sig_h = signature_image.getSize()
                scale = min(145 / sig_w, 34 / sig_h)
                pdf.drawImage(signature_image, right - 170, y + 4, sig_w * scale, sig_h * scale, preserveAspectRatio=True, mask="auto")
            except (OSError, ValueError, TypeError):
                pass
        pdf.setFillColor(muted)
        pdf.setFont("Helvetica", 8)
        pdf.drawRightString(right, y - 13, "Student signature")
        footer()
        pdf.save()

        response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="HBPL-{application.application_number}-application-form.pdf"'
        response["Cache-Control"] = "private, no-store"
        return response


class MyApplicationAdmitCardView(APIView):
    """Render the current exam template directly into the download response."""

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        application = get_object_or_404(
            ExamApplication.objects.select_related("exam", "exam__session", "student", "centre")
            .prefetch_related("documents"),
            pk=pk,
            student=profile,
        )
        return _admit_card_download_response(application)


class MyApplicationCertificateView(APIView):
    """Render the current certificate template directly into the download response."""

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        application = get_object_or_404(
            ExamApplication.objects.select_related("exam", "exam__session", "student"),
            pk=pk,
            student=profile,
        )
        return _certificate_download_response(application)


def _issue_application_number(exam):
    sequence, _ = ApplicationNumberSequence.objects.select_for_update().get_or_create(exam=exam)
    number = sequence.next_number
    sequence.next_number = number + 1
    sequence.save(update_fields=["next_number"])
    year = getattr(getattr(exam, "exam_date", None), "year", None) or timezone.localdate().year
    default_prefix = f"HBPL{year % 100:02d}"
    raw_prefix = exam.application_prefix or default_prefix
    prefix = re.sub(r"[^A-Z0-9]", "", raw_prefix.upper())[:20] or default_prefix
    return f"{prefix}{number:04d}"


def _issue_exam_roll_number(application):
    """Issue a stable, separator-free roll number when the admit card is generated."""
    from django.db import transaction
    with transaction.atomic():
        sequence, _ = ApplicationNumberSequence.objects.select_for_update().get_or_create(exam=application.exam)
        year = getattr(getattr(application.exam, "exam_date", None), "year", None) or timezone.localdate().year
        default_prefix = f"HBPL{year % 100:02d}"
        raw_prefix = application.exam.application_prefix or default_prefix
        prefix = re.sub(r"[^A-Z0-9]", "", raw_prefix.upper())[:20] or default_prefix
        number = sequence.next_number
        while True:
            candidate = f"{prefix}{number:04d}"
            if not ExamApplication.objects.filter(Q(application_number=candidate) | Q(roll_number=candidate)).exists():
                break
            number += 1
        sequence.next_number = number + 1
        sequence.save(update_fields=["next_number"])
        return candidate


def _cashfree_request(method, path, payload=None):
    app_id = settings.CASHFREE_APP_ID
    secret = settings.CASHFREE_SECRET_KEY
    if not app_id or not secret:
        raise RuntimeError("Cashfree credentials are not configured on the server.")
    base_url = "https://api.cashfree.com/pg" if settings.CASHFREE_ENV == "production" else "https://sandbox.cashfree.com/pg"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib_request.Request(
        f"{base_url}{path}",
        data=body,
        headers={
            "x-client-id": app_id,
            "x-client-secret": secret,
            "x-api-version": "2025-01-01",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method=method,
    )
    try:
        with urllib_request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib_error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ValueError(f"Cashfree returned HTTP {exc.code}: {detail[:500]}") from exc
    except urllib_error.URLError as exc:
        raise ValueError("Could not connect to Cashfree. Please retry.") from exc


def _create_cashfree_payment_order(application, request):
    if application.exam.fee <= 0:
        raise ValueError("No payment is due for this examination.")
    existing = application.cashfree_payments.filter(status=CashfreeExamPayment.Status.PAID).first()
    if existing:
        _finalize_paid_application(application, application.student.user)
        return {"already_paid": True, "application_id": application.pk}
    if application.status not in {
        ExamApplication.Status.DRAFT,
        ExamApplication.Status.CORRECTION_REQUIRED,
        ExamApplication.Status.RESUBMITTED,
    }:
        raise ValueError("Only an incomplete enrollment can start a payment.")
    recent_pending = application.cashfree_payments.filter(
        status=CashfreeExamPayment.Status.PENDING,
        created_at__gte=timezone.now() - timedelta(minutes=25),
    ).first()
    if recent_pending:
        return {
            "order_id": recent_pending.order_id,
            "payment_session_id": recent_pending.payment_session_id,
            "mode": "production" if settings.CASHFREE_ENV == "production" else "sandbox",
        }

    order_id = f"hbpl-{application.pk}-{secrets.token_hex(8)}"
    portal_url = settings.EXAM_PORTAL_URL
    response = _cashfree_request("POST", "/orders", {
        "order_id": order_id,
        "order_amount": float(application.exam.fee),
        "order_currency": "INR",
        "customer_details": {
            "customer_id": f"student-{application.student_id}",
            "customer_name": application.full_name,
            "customer_email": application.email or application.student.user.email,
            "customer_phone": application.phone,
        },
        "order_meta": {
            "return_url": f"{portal_url}/exams/payment/return?application_id={application.pk}&order_id={order_id}",
            "notify_url": f"{portal_url}/api/v1/cashfree/webhook/",
        },
        "order_note": f"Exam enrollment {application.pk}",
    })
    session_id = response.get("payment_session_id")
    if not session_id:
        raise ValueError("Cashfree did not return a payment session. Please retry.")
    CashfreeExamPayment.objects.create(
        application=application,
        order_id=order_id,
        payment_session_id=session_id,
        amount=application.exam.fee,
    )
    return {
        "order_id": order_id,
        "payment_session_id": session_id,
        "mode": "production" if settings.CASHFREE_ENV == "production" else "sandbox",
    }


def _finalize_paid_application(application, user):
    """Turn a paid draft into a submitted enrollment exactly once.

    Payment has already been accepted at this point, so a later registration-window
    or capacity change must not strand a paid student's enrollment in Draft.
    """
    with transaction.atomic():
        # Do not join the nullable exam.session relation in a FOR UPDATE query;
        # PostgreSQL cannot lock the nullable side of that outer join.
        application = ExamApplication.objects.select_for_update().get(pk=application.pk)
        if application.status not in {
            ExamApplication.Status.DRAFT,
            ExamApplication.Status.CORRECTION_REQUIRED,
            ExamApplication.Status.RESUBMITTED,
        }:
            return application
        if not application.cashfree_payments.filter(status=CashfreeExamPayment.Status.PAID).exists():
            raise ValueError("There is no completed payment record for this enrollment yet.")
        if not application.full_name or not application.date_of_birth:
            raise ValueError("Full name and date of birth are required before enrollment.")
        exam = application.exam
        previous = application.status
        application.application_number = application.application_number or _issue_application_number(exam)
        application.status = ExamApplication.Status.SUBMITTED
        application.submitted_at = timezone.now()
        application.save(update_fields=["application_number", "status", "submitted_at", "updated_at"])
        ApplicationEvent.objects.create(
            application=application,
            event_type="submitted",
            from_status=previous,
            to_status=application.status,
            actor=user,
        )
        return application


def _ensure_no_charge_payment(application):
    if application.exam.fee > 0:
        return None
    payment, _ = CashfreeExamPayment.objects.get_or_create(
        application=application,
        payment_method=CashfreeExamPayment.Method.NO_CHARGE,
        defaults={
            "order_id": f"free-{application.pk}",
            "payment_session_id": "",
            "amount": Decimal("0.00"),
            "currency": "INR",
            "status": CashfreeExamPayment.Status.PAID,
            "paid_at": timezone.now(),
        },
    )
    return payment


def _confirm_cashfree_order(payment):
    """Fetch and validate the authoritative Cashfree order state without mutating ours."""
    order = _cashfree_request("GET", f"/orders/{payment.order_id}")
    if order.get("order_id") != payment.order_id:
        raise ValueError("Cashfree order reference did not match.")
    if order.get("order_currency") != payment.currency or Decimal(str(order.get("order_amount", "0"))) != payment.amount:
        raise ValueError("Cashfree order amount did not match the enrollment fee.")
    return order if order.get("order_status") == "PAID" else None


def _record_paid_cashfree_order(payment, user, cf_payment_id=""):
    """Persist the gateway payment and submitted enrollment as one atomic operation."""
    with transaction.atomic():
        # Lock only the payment row. Joining the nullable exam.session relation
        # makes PostgreSQL reject SELECT ... FOR UPDATE on the outer-join side.
        payment = CashfreeExamPayment.objects.select_for_update().get(pk=payment.pk)
        payment.status = CashfreeExamPayment.Status.PAID
        payment.paid_at = payment.paid_at or timezone.now()
        if cf_payment_id:
            payment.cf_payment_id = str(cf_payment_id)
        payment.save(update_fields=["status", "paid_at", "cf_payment_id", "updated_at"])
        application = _finalize_paid_application(payment.application, user)
        if not payment.payment_confirmation_email_sent_at:
            transaction.on_commit(lambda payment_id=payment.pk: _queue_payment_confirmation_email(payment_id))
        return payment, application


def _queue_payment_confirmation_email(payment_id):
    try:
        from .tasks import send_exam_payment_confirmation_email

        send_exam_payment_confirmation_email.delay(payment_id)
    except Exception as exc:
        CashfreeExamPayment.objects.filter(pk=payment_id).update(
            payment_confirmation_email_last_error=f"Could not queue payment confirmation email: {exc}"[:4000],
        )


class CashfreePaymentOrderView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        application = get_object_or_404(
            ExamApplication.objects.select_related("exam", "exam__session", "student"),
            pk=pk,
            student=profile,
        )
        missing = missing_exam_profile_items(profile)
        if missing:
            return Response(
                {"detail": f"Complete your profile before continuing. Missing: {', '.join(missing)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        now = timezone.now()
        if not is_exam_registration_open(application.exam, now):
            return Response({"detail": registration_unavailable_message(application.exam, now)}, status=status.HTTP_400_BAD_REQUEST)
        if not is_student_eligible(application.exam, profile):
            return Response({"detail": "This examination is not available for your class."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            order = _create_cashfree_payment_order(application, request)
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(order)


class CashfreePaymentVerifyView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        order_id = str(request.data.get("order_id", "")).strip()
        if not order_id:
            return Response({"detail": "A payment order ID is required."}, status=status.HTTP_400_BAD_REQUEST)
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        payment = get_object_or_404(CashfreeExamPayment.objects.select_related("application"), order_id=order_id, application__student=profile)
        try:
            order = _confirm_cashfree_order(payment)
            paid = bool(order)
            if paid:
                payment, application = _record_paid_cashfree_order(payment, request.user)
            else:
                application = payment.application
        except RuntimeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            logger.exception("Cashfree verification failed for order %s", order_id)
            return Response({"detail": "Payment is received but enrollment confirmation is temporarily unavailable. Please check again shortly; do not pay again."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        application = ExamApplication.objects.select_related("exam", "exam__session", "student").get(pk=application.pk)
        return Response({
            "paid": paid,
            "application": ApplicationSerializer(application, context={"request": request}).data,
        })


class CashfreeWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        signature = request.headers.get("x-webhook-signature", "")
        timestamp = request.headers.get("x-webhook-timestamp", "")
        secret_value = settings.CASHFREE_SECRET_KEY
        if not secret_value:
            logger.error("Cashfree webhook received but CASHFREE_SECRET_KEY is not configured")
            return Response({"detail": "Cashfree webhook is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        secret = secret_value.encode("utf-8")
        raw_body = request._request.body
        expected = base64.b64encode(hmac.new(secret, timestamp.encode("utf-8") + raw_body, hashlib.sha256).digest()).decode("ascii")
        if not signature or not timestamp or not hmac.compare_digest(expected, signature):
            return Response({"detail": "Invalid webhook signature."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
            order_id = payload["data"]["order"]["order_id"]
            payment = CashfreeExamPayment.objects.select_related("application__student__user").get(order_id=order_id)
        except (ValueError, KeyError, TypeError, CashfreeExamPayment.DoesNotExist):
            return Response({"detail": "Unknown or invalid Cashfree order."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            order = _confirm_cashfree_order(payment)
            paid = bool(order)
            payment_data = payload.get("data", {}).get("payment", {})
            if paid:
                _record_paid_cashfree_order(
                    payment,
                    payment.application.student.user,
                    payment_data.get("cf_payment_id", ""),
                )
            elif not paid and payment.status == CashfreeExamPayment.Status.PENDING:
                status_map = {
                    "FAILED": CashfreeExamPayment.Status.FAILED,
                    "USER_DROPPED": CashfreeExamPayment.Status.USER_DROPPED,
                }
                next_status = status_map.get(payment_data.get("payment_status"))
                if next_status:
                    payment.status = next_status
                    payment.save(update_fields=["status", "updated_at"])
        except (RuntimeError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            logger.exception("Cashfree webhook processing failed for order %s", order_id)
            return Response({"detail": "Webhook could not be processed."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"received": True})


class SubmitApplicationView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        with transaction.atomic():
            # Lock only the enrollment row. Its optional exam session relation
            # makes a broad SELECT ... FOR UPDATE invalid on PostgreSQL.
            application = ExamApplication.objects.select_for_update(of=("self",)).select_related("exam", "exam__session").get(pk=pk, student=profile)
            missing = missing_exam_profile_items(profile)
            if missing:
                return Response(
                    {"detail": f"Complete your profile before submitting. Missing: {', '.join(missing)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if application.exam.fee > 0 and not application.cashfree_payments.filter(status=CashfreeExamPayment.Status.PAID).exists():
                return Response({"detail": "Complete the examination fee payment before submitting this enrollment."}, status=status.HTTP_402_PAYMENT_REQUIRED)
            if application.status not in [ExamApplication.Status.DRAFT, ExamApplication.Status.CORRECTION_REQUIRED, ExamApplication.Status.RESUBMITTED]:
                return Response({"detail": "This application cannot be submitted in its current state."}, status=status.HTTP_400_BAD_REQUEST)
            now = timezone.now()
            exam = application.exam
            if not is_exam_registration_open(exam, now):
                return Response({"detail": registration_unavailable_message(exam, now)}, status=status.HTTP_400_BAD_REQUEST)
            if not is_student_eligible(exam, profile):
                return Response({"detail": "This examination is not available for your class."}, status=status.HTTP_400_BAD_REQUEST)
            if exam.max_registrations is not None and exam.applications.exclude(status=ExamApplication.Status.DRAFT).count() >= exam.max_registrations:
                return Response({"detail": "This exam has reached its application limit."}, status=status.HTTP_400_BAD_REQUEST)
            if not application.full_name or not application.date_of_birth:
                return Response({"detail": "Full name and date of birth are required before submission."}, status=status.HTTP_400_BAD_REQUEST)
            _ensure_no_charge_payment(application)
            previous = application.status
            if not application.application_number:
                application.application_number = _issue_application_number(exam)
            application.status = ExamApplication.Status.SUBMITTED
            application.submitted_at = now
            application.save(update_fields=["application_number", "status", "submitted_at", "updated_at"])
            ApplicationEvent.objects.create(
                application=application,
                event_type="submitted",
                from_status=previous,
                to_status=application.status,
                actor=request.user,
            )
        return Response(ApplicationSerializer(application, context={"request": request}).data)


class QuickApplyView(APIView):
    """Create an exam-specific enrollment from the student's one-time profile."""
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        exam = Exam.objects.filter(pk=request.data.get("exam_id"), is_published=True).select_related("session").first()
        if not exam or not exam.session or not exam.session.is_active:
            return Response({"detail": "This exam is not accepting applications."}, status=status.HTTP_400_BAD_REQUEST)

        required = {
            "full_name": request.user.get_full_name().strip(),
            "phone": profile.phone,
            "date_of_birth": profile.date_of_birth,
            "father_name": profile.father_name,
            "school_name": profile.school_name,
            "class_name": profile.class_name,
            "address": profile.address,
            "photo": profile.photo,
            "signature": profile.signature,
            "Aadhaar number": profile.get_aadhaar_last_four(),
        }
        missing = [key for key, value in required.items() if not value]
        if missing:
            return Response({"detail": "Complete your student profile before applying.", "missing_fields": missing}, status=status.HTTP_400_BAD_REQUEST)
        if not is_student_eligible(exam, profile):
            return Response({"detail": "This examination is not available for your class."}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        if not is_exam_registration_open(exam, now):
            return Response({"detail": registration_unavailable_message(exam, now)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            application = ExamApplication.objects.select_for_update().filter(exam=exam, student=profile).first()
            if application and application.status != ExamApplication.Status.DRAFT:
                if application.status in {
                    ExamApplication.Status.CORRECTION_REQUIRED,
                    ExamApplication.Status.REJECTED,
                    ExamApplication.Status.WITHDRAWN,
                }:
                    return Response(
                        {"detail": "This enrollment needs attention. Open it from your dashboard to continue."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                return Response(ApplicationSerializer(application, context={"request": request}).data)
            if not application:
                if exam.max_registrations is not None and exam.applications.exclude(status=ExamApplication.Status.DRAFT).count() >= exam.max_registrations:
                    return Response({"detail": "This exam has reached its application limit."}, status=status.HTTP_400_BAD_REQUEST)
                application = ExamApplication.objects.create(
                    exam=exam, student=profile, full_name=required["full_name"],
                    father_name=profile.father_name, mother_name=profile.mother_name,
                    date_of_birth=profile.date_of_birth, phone=profile.phone, email=request.user.email,
                    school_name=profile.school_name, class_name=profile.class_name, address=profile.address,
                )
            else:
                for field, value in required.items():
                    if field not in {"photo", "signature"}:
                        setattr(application, field, value)
                application.mother_name = profile.mother_name
                application.email = request.user.email
                application.save()

            if exam.fee > 0:
                return Response(ApplicationSerializer(application, context={"request": request}).data, status=status.HTTP_201_CREATED)

            _ensure_no_charge_payment(application)
            previous = application.status
            if not application.application_number:
                application.application_number = _issue_application_number(exam)
            application.status = ExamApplication.Status.SUBMITTED
            application.submitted_at = now
            application.save(update_fields=["application_number", "status", "submitted_at", "updated_at"])
            ApplicationEvent.objects.create(
                application=application, event_type="submitted", from_status=previous,
                to_status=application.status, actor=request.user,
            )
        return Response(ApplicationSerializer(application, context={"request": request}).data, status=status.HTTP_201_CREATED)


class MyApplicationDocumentView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        return Response(
            {"detail": "Exam applications use the photo and signature saved in the student profile. No identity document is required."},
            status=status.HTTP_410_GONE,
        )


class StaffSessionListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = SessionSerializer
    queryset = ExaminationSession.objects.all()


class StaffEmailTestView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "staff_email_test"

    def post(self, request):
        email = serializers.EmailField().run_validation(request.data.get("email"))
        try:
            sent = send_configured_email(
                "HBPL email delivery test",
                "This test message confirms that the configured HBPL email service can send email.",
                [email],
                html_body=(
                    "<p>This test message confirms that the configured HBPL email service "
                    "can send email.</p>"
                ),
                fail_silently=False,
            )
        except Exception as exc:
            return Response(
                {"success": False, "detail": f"Email send failed: {str(exc)[:500]}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        if not sent:
            return Response(
                {"success": False, "detail": "The email backend did not accept the test message."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response({"success": True, "detail": f"Test email accepted for delivery to {email}."})


class StaffEmailSettingsView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    class Input(serializers.Serializer):
        host = serializers.CharField(max_length=255)
        port = serializers.IntegerField(min_value=1, max_value=65535)
        username = serializers.CharField(max_length=255)
        password = serializers.CharField(max_length=500, required=False, allow_blank=True, write_only=True)
        from_email = serializers.EmailField()
        from_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
        use_tls = serializers.BooleanField(default=True)
        use_ssl = serializers.BooleanField(default=False)

        def validate(self, attrs):
            if attrs["use_tls"] and attrs["use_ssl"]:
                raise serializers.ValidationError("Choose either TLS or SSL, not both.")
            return attrs

    @staticmethod
    def _data(configuration):
        if not configuration:
            return {"configured": False, "host": "smtp.gmail.com", "port": 587, "username": "", "from_email": "", "from_name": "", "use_tls": True, "use_ssl": False, "has_password": False}
        return {
            "configured": True, "host": configuration.host, "port": configuration.port,
            "username": configuration.username, "from_email": configuration.from_email,
            "from_name": configuration.from_name, "use_tls": configuration.use_tls,
            "use_ssl": configuration.use_ssl, "has_password": bool(configuration.encrypted_password),
        }

    def get(self, request):
        configuration = EmailServiceConfiguration.objects.filter(is_active=True).first()
        return Response(self._data(configuration))

    def put(self, request):
        serializer = self.Input(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        password = values.pop("password", "")
        configuration = EmailServiceConfiguration.objects.filter(is_active=True).first()
        if configuration is None:
            configuration = EmailServiceConfiguration(name="HBPL SMTP", is_active=True)
        if not password and not configuration.encrypted_password:
            return Response({"password": ["Enter the SMTP password or provider app password."]}, status=status.HTTP_400_BAD_REQUEST)
        for field, value in values.items():
            setattr(configuration, field, value)
        if password:
            configuration.set_smtp_password(password)
        configuration.is_active = True
        configuration.save()
        return Response(self._data(configuration))

    def post(self, request):
        configuration = EmailServiceConfiguration.objects.filter(is_active=True).first()
        if configuration is None:
            return Response({"detail": "Save SMTP settings before testing the connection."}, status=status.HTTP_400_BAD_REQUEST)
        connection = get_email_connection(configuration)
        try:
            connection.open()
        except Exception as exc:
            return Response({"detail": f"SMTP connection failed: {str(exc)[:300]}"}, status=status.HTTP_502_BAD_GATEWAY)
        finally:
            try:
                connection.close()
            except Exception:
                pass
        return Response({"detail": "SMTP connection successful."})


class StaffSessionDetailView(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = SessionSerializer
    queryset = ExaminationSession.objects.all()

    def perform_destroy(self, instance):
        if instance.exams.exists():
            raise serializers.ValidationError("Delete or move the exams in this session before deleting it.")
        instance.delete()


class StaffExamListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return Exam.objects.select_related("session", "category").prefetch_related("centres").all()


class StaffExamDetailView(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    queryset = Exam.objects.select_related("session", "category").prefetch_related("centres").all()

    def perform_destroy(self, instance):
        if instance.applications.exists():
            raise serializers.ValidationError("An examination with applications cannot be deleted.")
        instance.delete()


class StaffExamTemplatePreviewView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, exam_id, kind):
        if kind not in {"admit-card", "certificate"}:
            return Response({"detail": "Choose an admit-card or certificate template."}, status=status.HTTP_400_BAD_REQUEST)
        exam = get_object_or_404(Exam.objects.select_related("session"), pk=exam_id)
        field_name = "admit_card_template" if kind == "admit-card" else "certificate_template"
        upload = request.FILES.get("template")
        saved_template = getattr(exam, field_name)
        if not upload and not saved_template:
            return Response({"detail": "Choose or save a template before previewing it."}, status=status.HTTP_400_BAD_REQUEST)

        template_name = upload.name if upload else saved_template.name
        suffix = Path(template_name).suffix.lower()
        if suffix not in {".pdf", ".html", ".htm"}:
            return Response({"detail": "Upload a PDF, HTML, or HTM template."}, status=status.HTTP_400_BAD_REQUEST)
        if (upload and upload.size > 10 * 1024 * 1024) or (not upload and saved_template.size > 10 * 1024 * 1024):
            return Response({"detail": "Template must be 10 MB or smaller to preview."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            with tempfile.TemporaryDirectory() as template_directory:
                template_path = Path(template_directory) / f"template{suffix}"
                with template_path.open("wb") as template_file:
                    if upload:
                        first_bytes = upload.read(5)
                        upload.seek(0)
                        if suffix == ".pdf" and first_bytes != b"%PDF-":
                            return Response({"detail": "The uploaded file is not a valid PDF."}, status=status.HTTP_400_BAD_REQUEST)
                        for chunk in upload.chunks():
                            template_file.write(chunk)
                    else:
                        with saved_template.open("rb") as source:
                            first_bytes = source.read(5)
                            source.seek(0)
                            if suffix == ".pdf" and first_bytes != b"%PDF-":
                                return Response({"detail": "The saved file is not a valid PDF."}, status=status.HTTP_400_BAD_REQUEST)
                            shutil.copyfileobj(source, template_file)

                if kind == "admit-card":
                    demo_student = SimpleNamespace(
                        full_name="Aarav Sharma", date_of_birth=date(2012, 6, 15),
                        enrollment_number="HBPL27ENR01", roll_number="HBPL27DEMO01",
                        class_name="8", school_name="Demo Public School",
                        examination_center="HBPL Demo Centre", center_address="12 Sample Road, New Delhi",
                        student_image=None, signature_image=None,
                    )
                    pdf = generate_admit_card(demo_student, template_path=str(template_path), exam=exam)
                    download_name = "demo-admit-card.pdf"
                else:
                    demo_student = SimpleNamespace(
                        full_name="Aarav Sharma", class_name="8", school_name="Demo Public School",
                        certificate_issued_at=timezone.now(), certificate_number="HBPL-DEMO-CERT-001",
                        student_photo=None,
                    )
                    pdf = generate_participation_certificate(
                        demo_student, template_path=str(template_path), exam=exam,
                        result=SimpleNamespace(rank=1), certificate_number="HBPL-DEMO-CERT-001",
                    )
                    download_name = "demo-certificate.pdf"
        except Exception:
            logger.exception("Staff template preview failed: exam_id=%s kind=%s", exam_id, kind)
            return Response({"detail": "Could not render this template. Check the HTML markup or PDF file and try again."}, status=status.HTTP_400_BAD_REQUEST)

        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{download_name}"'
        response["Cache-Control"] = "private, no-store"
        return response


class StaffExamPrizeListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamPrizeSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return ExamPrize.objects.filter(exam_id=self.kwargs["exam_id"])

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["exam"] = get_object_or_404(Exam, pk=self.kwargs["exam_id"])
        return context

    def perform_create(self, serializer):
        serializer.save(exam=get_object_or_404(Exam, pk=self.kwargs["exam_id"]))


class StaffExamPrizeDetailView(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamPrizeSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return ExamPrize.objects.filter(exam_id=self.kwargs["exam_id"])

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["exam"] = get_object_or_404(Exam, pk=self.kwargs["exam_id"])
        return context


class StaffExamCentreListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = ExamCentreSerializer
    queryset = ExamCentre.objects.all()


class StaffExamCentreDetailView(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = ExamCentreSerializer
    queryset = ExamCentre.objects.all()

    def perform_destroy(self, instance):
        if instance.exams.exists():
            raise serializers.ValidationError("This centre is assigned to an exam. Deactivate it instead of deleting it.")
        instance.delete()


class StaffExamSamplePaperSerializer(serializers.ModelSerializer):
    exam_id = serializers.PrimaryKeyRelatedField(source="exam", queryset=Exam.objects.all())
    file_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ExamSamplePaper
        fields = ["id", "exam_id", "title", "caption", "file", "file_url"]
        read_only_fields = ["id", "file_url"]
        extra_kwargs = {"file": {"required": False}}

    def validate_file(self, value):
        if value and not value.name.lower().endswith(".pdf"):
            raise serializers.ValidationError("Sample papers must be uploaded as PDF files.")
        if value and value.size > 20 * 1024 * 1024:
            raise serializers.ValidationError("Sample paper files must be 20 MB or smaller.")
        return value

    def validate(self, attrs):
        if not self.instance and not attrs.get("file"):
            raise serializers.ValidationError({"file": "Choose a PDF file to upload."})
        return attrs

    def get_file_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url


class StaffExamSamplePaperListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamSamplePaperSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        exam_id = self.request.query_params.get("exam_id")
        if not exam_id or not exam_id.isdigit():
            return ExamSamplePaper.objects.none()
        return ExamSamplePaper.objects.filter(exam_id=exam_id).select_related("exam")


class StaffExamSamplePaperDetailView(generics.RetrieveDestroyAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamSamplePaperSerializer
    queryset = ExamSamplePaper.objects.select_related("exam").filter(exam__isnull=False)

    def perform_destroy(self, instance):
        if instance.file:
            instance.file.delete(save=False)
        instance.delete()


def _staff_application_base(filters):
    queryset = ExamApplication.objects.select_related(
        "exam", "exam__session", "student", "student__user", "centre"
    ).annotate(
        recorded_class=Coalesce(NullIf(Trim(F("class_name")), Value("")), Trim(F("student__class_name"))),
        recorded_school=Coalesce(NullIf(Trim(F("school_name")), Value("")), Trim(F("student__school_name"))),
    )
    if filters.get("exam"):
        queryset = queryset.filter(exam_id=filters["exam"])
    if filters.get("status"):
        queryset = queryset.filter(status=filters["status"])
    else:
        queryset = queryset.exclude(status__in=[ExamApplication.Status.DRAFT, ExamApplication.Status.WITHDRAWN])
    if filters.get("search"):
        search = filters["search"].strip()
        queryset = queryset.filter(
            Q(application_number__icontains=search) | Q(full_name__icontains=search) |
            Q(email__icontains=search) | Q(recorded_school__icontains=search)
        )
    return queryset


def _school_key(value):
    return " ".join((value or "").split()).casefold()


def _staff_application_options(queryset):
    classes = sorted({value.strip() for value in queryset.values_list("recorded_class", flat=True).distinct() if value and value.strip()}, key=str.casefold)
    schools = {}
    for value in queryset.values_list("recorded_school", flat=True).distinct():
        if value and _school_key(value):
            schools.setdefault(_school_key(value), " ".join(value.split()))
    return {"classes": classes, "schools": sorted(schools.values(), key=str.casefold)}


def _filtered_staff_applications(filters):
    queryset = _staff_application_base(filters)
    if filters.get("class"):
        queryset = queryset.filter(recorded_class=filters["class"].strip())
    if filters.get("school"):
        key = _school_key(filters["school"])
        variants = [value for value in queryset.values_list("recorded_school", flat=True).distinct() if _school_key(value) == key]
        queryset = queryset.filter(recorded_school__in=variants) if variants else queryset.none()
    return queryset


class StaffApplicationPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class StaffApplicationListView(generics.ListAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffApplicationSerializer
    pagination_class = StaffApplicationPagination

    def get_queryset(self):
        return _filtered_staff_applications(self.request.query_params).annotate(grievance_count=Count("grievances")).order_by("-created_at", "-pk")


class StaffApplicationFilterOptionsView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def get(self, request):
        return Response(_staff_application_options(_staff_application_base(request.query_params)))


class StaffApplicationExportView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def get(self, request):
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Applications")
        headings = ["Enrollment number", "Student name", "Class", "School", "Father name", "Mother name", "Registered email", "Phone", "Exam", "Session", "Assigned centre", "Payment status", "Review status", "Admit card published", "Result published", "Submitted date"]

        def text_row(values):
            cells = []
            for value in values:
                cell = WriteOnlyCell(sheet, value=str(value or ""))
                cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)

        text_row(headings)
        for application in _filtered_staff_applications(request.query_params).order_by("-created_at", "-pk").prefetch_related("cashfree_payments").iterator(chunk_size=200):
            payments = list(application.cashfree_payments.all())
            latest = max(payments, key=lambda payment: payment.created_at) if payments else None
            payment_status = latest.status if latest else ("not_required" if application.exam.fee <= 0 else "unpaid")
            text_row([
                application.application_number, application.full_name, application.recorded_class,
                application.recorded_school, application.father_name, application.mother_name,
                application.email, application.phone, application.exam.name,
                application.exam.session.name if application.exam.session else "",
                application.centre.name if application.centre else "", payment_status,
                application.status, "Yes" if application.admit_card_published else "No",
                "Yes" if application.results_published else "No",
                timezone.localtime(application.submitted_at).strftime("%Y-%m-%d %H:%M") if application.submitted_at else "",
            ])
        output = BytesIO()
        workbook.save(output)
        response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="hbpl-applications.xlsx"'
        response["Cache-Control"] = "private, no-store"
        return response


def _marks_upload_scope(data):
    try:
        exam_id = int(data.get("exam_id") or data.get("exam"))
    except (TypeError, ValueError) as exc:
        raise serializers.ValidationError({"exam_id": "Select an exam."}) from exc
    class_name = str(data.get("class_name") or data.get("class") or "").strip()
    if not class_name:
        raise serializers.ValidationError({"class_name": "Select a class."})
    school = str(data.get("school") or "").strip()
    return _filtered_staff_applications({"exam": exam_id, "class": class_name, "school": school, "status": "approved"})


class StaffMarksOMRTemplateView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def get(self, request):
        queryset = _marks_upload_scope(request.query_params).order_by("application_number")
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Marks and OMR")
        sheet.append(MARKS_COLUMNS)
        def text_cell(value):
            cell = WriteOnlyCell(sheet, value=str(value or ""))
            cell.data_type = "s"
            return cell
        for application in queryset:
            result = ExamResult.objects.filter(application=application).first()
            score = score_snapshot(result)
            sheet.append([
                text_cell(application.application_number), text_cell(application.full_name), text_cell(application.recorded_class),
                text_cell(score["total_marks"]), text_cell(score["obtained_marks"]), text_cell(score["rank"]), text_cell(score["grade"]),
                text_cell("Yes" if score["is_pass"] is True else "No" if score["is_pass"] is False else ""),
                text_cell(score["remarks"]),
            ])
        output = BytesIO()
        workbook.save(output)
        response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="hbpl-marks-omr-template.xlsx"'
        response["Cache-Control"] = "private, no-store"
        return response


class StaffMarksOMRBulkView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        scope = _marks_upload_scope(request.data)
        workbook_file = request.FILES.get("workbook")
        try:
            excel_rows = read_marks_workbook(workbook_file)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        pdfs, file_errors = read_uploaded_pdfs(request.FILES.getlist("files"))
        by_number = {item.application_number.casefold(): item for item in scope if item.application_number}
        matched_files, preview = set(), []
        row_counts = {}
        for _, raw, _ in excel_rows:
            key = str(raw[0] or "").strip().casefold() if raw else ""
            row_counts[key] = row_counts.get(key, 0) + 1
        bad_pdf_keys = {Path(issue["file"]).stem.strip().casefold() for issue in file_errors}
        for row_number, raw, initial_errors in excel_rows:
            row = tuple(raw[:len(MARKS_COLUMNS)]) + (None,) * max(0, len(MARKS_COLUMNS) - len(raw))
            number = str(row[0] or "").strip()
            key = number.casefold()
            errors = list(initial_errors)
            if not number:
                errors.append("Enrollment number is required.")
            if row_counts.get(key, 0) > 1:
                errors.append("Duplicate enrollment row.")
            application = by_number.get(key)
            if not application and number:
                other = ExamApplication.objects.select_related("student").filter(application_number__iexact=number).first()
                if other:
                    if str(other.exam_id) != str(request.data.get("exam_id")):
                        errors.append("Enrollment belongs to a different exam.")
                    elif (other.class_name or other.student.class_name).strip() != str(request.data.get("class_name") or "").strip():
                        errors.append("Enrollment belongs to a different class.")
                    else:
                        errors.append("Enrollment is outside this school or is not approved.")
                else:
                    errors.append("Unknown enrollment number.")
            if application and " ".join(str(row[1] or "").split()).casefold() != " ".join(application.full_name.split()).casefold():
                errors.append("Student name does not match the enrollment.")
            score, score_errors = validate_score(dict(zip(
                ("total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks"), row[3:9]
            )), require_marks=True)
            errors.extend(score_errors)
            pdf = pdfs.get(key)
            if pdf:
                matched_files.add(key)
            else:
                errors.append("Matching OMR PDF is missing.")
            if key in bad_pdf_keys:
                errors.append("Matching PDF has a duplicate or validation error.")
            result = ExamResult.objects.filter(application=application).first() if application else None
            preview.append({
                "row": row_number, "application_id": application.pk if application else None,
                "enrollment_number": number, "student_name": application.full_name if application else "",
                "class_name": application.recorded_class if application else "",
                "marks": score, "pdf_name": pdf[0] if pdf else "",
                "replaces_pdf": bool(result and (result.pending_omr_file or result.omr_file or result.copy_file_id)),
                "status": "error" if errors else "ready", "errors": errors,
            })
        for key, (name, _) in pdfs.items():
            if key not in matched_files:
                file_errors.append({"file": name, "error": "PDF has no matching Excel enrollment row."})
        if request.data.get("mode") != "save":
            return Response({"rows": preview, "file_errors": file_errors, "ready": sum(row["status"] == "ready" for row in preview), "invalid": sum(row["status"] == "error" for row in preview) + len(file_errors)})
        saved, staged, failed = 0, 0, []
        for row in preview:
            if row["status"] != "ready":
                failed.append({"row": row["row"], "enrollment_number": row["enrollment_number"], "errors": row["errors"]})
                continue
            name, data = pdfs[row["enrollment_number"].casefold()]
            application = by_number[row["enrollment_number"].casefold()]
            try:
                save_marks_omr(application, row["marks"], data, name, request.user, require_marks=True)
                if application.results_published:
                    staged += 1
                else:
                    saved += 1
            except ValueError as exc:
                failed.append({"row": row["row"], "enrollment_number": row["enrollment_number"], "errors": [str(exc)]})
            except Exception:
                logger.exception("Could not save marks/OMR for application id=%s", application.pk)
                failed.append({"row": row["row"], "enrollment_number": row["enrollment_number"], "errors": ["Could not save this record. Try again."]})
        return Response({"saved": saved, "staged": staged, "failed": failed, "file_errors": file_errors})


class StaffApplicationMarksOMRView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def _application(self, pk):
        return get_object_or_404(ExamApplication.objects.select_related("exam", "student"), pk=pk)

    def get(self, request, pk):
        application = self._application(pk)
        result = ExamResult.objects.filter(application=application).first()
        return Response({
            "application_id": application.pk, "exam": application.exam.name,
            "class_name": application.class_name or application.student.class_name,
            "enrollment_number": application.application_number,
            "student_name": application.full_name,
            "published": application.results_published,
            "marks": score_snapshot(result),
            "pending_marks": result.pending_data if result else {},
            "omr_filename": Path(result.omr_file.name).name if result and result.omr_file else None,
            "pending_omr_filename": Path(result.pending_omr_file.name).name if result and result.pending_omr_file else None,
        })

    def post(self, request, pk):
        application = self._application(pk)
        values = {key: request.data[key] for key in ("total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks") if key in request.data}
        upload = request.FILES.get("file")
        if not values and not upload:
            return Response({"detail": "Enter marks or choose an OMR PDF."}, status=status.HTTP_400_BAD_REQUEST)
        result = ExamResult.objects.filter(application=application).first()
        if upload and result and (result.omr_file or result.pending_omr_file or result.copy_file_id) and str(request.data.get("confirm_replace", "")).lower() != "true":
            return Response({"detail": "Confirm replacement of the existing OMR PDF."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            data = validate_pdf_bytes(upload.name, upload.read()) if upload else None
            result = save_marks_omr(application, values, data, upload.name if upload else "", request.user, require_marks=bool(values))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Could not save marks/OMR for application id=%s", application.pk)
            return Response({"detail": "Could not save marks and OMR. Try again."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"result": StaffExamResultSerializer(result, context={"request": request}).data, "staged": application.results_published})


class StaffCashfreeExamPaymentListView(generics.ListAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffCashfreeExamPaymentSerializer

    def get_queryset(self):
        queryset = CashfreeExamPayment.objects.select_related(
            "application", "application__exam", "application__exam__session",
        ).order_by("-created_at")
        status_value = self.request.query_params.get("status")
        exam_id = self.request.query_params.get("exam")
        search = self.request.query_params.get("search")
        if status_value:
            queryset = queryset.filter(status=status_value)
        if exam_id:
            queryset = queryset.filter(application__exam_id=exam_id)
        if search:
            queryset = queryset.filter(
                Q(order_id__icontains=search) | Q(cf_payment_id__icontains=search)
                | Q(application__application_number__icontains=search)
                | Q(application__full_name__icontains=search)
                | Q(application__email__icontains=search)
                | Q(application__exam__name__icontains=search)
            )
        return queryset


class StaffAcceptExamPaymentView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def post(self, request, pk):
        reference = str(request.data.get("reference", "")).strip()
        if not reference or len(reference) > 200:
            return Response({"detail": "Enter the offline receipt or transaction reference (up to 200 characters)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                payment = get_object_or_404(
                    CashfreeExamPayment.objects.select_for_update(of=("self",)).select_related(
                        "application__exam__session", "application__student",
                    ), pk=pk,
                )
                if payment.status == CashfreeExamPayment.Status.PAID:
                    return Response({"detail": "This payment is already marked as paid."}, status=status.HTTP_400_BAD_REQUEST)

                payment.status = CashfreeExamPayment.Status.PAID
                payment.payment_method = CashfreeExamPayment.Method.MANUAL
                payment.manual_reference = reference
                payment.manually_accepted_by = request.user
                payment.manually_accepted_at = timezone.now()
                payment.paid_at = payment.manually_accepted_at
                payment.save(update_fields=[
                    "status", "payment_method", "manual_reference", "manually_accepted_by",
                    "manually_accepted_at", "paid_at", "updated_at",
                ])
                _finalize_paid_application(payment.application, request.user)
                ApplicationEvent.objects.create(
                    application=payment.application,
                    event_type="payment_manually_accepted",
                    from_status="unpaid",
                    to_status="paid",
                    note=f"Payment accepted manually by staff. Reference: {reference}",
                    actor=request.user,
                )
                transaction.on_commit(lambda payment_id=payment.pk: _queue_payment_confirmation_email(payment_id))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(StaffCashfreeExamPaymentSerializer(payment).data)


class StaffApplicationDetailView(generics.RetrieveAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffApplicationSerializer
    queryset = ExamApplication.objects.select_related("exam", "exam__session", "student", "student__user", "centre").all()

    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def patch(self, request, *args, **kwargs):
        application = self.get_object()
        serializer = self.get_serializer(application, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class StaffApplicationAdmitCardRegenerateView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def post(self, request, pk):
        application = get_object_or_404(
            ExamApplication.objects.select_related("exam", "exam__session", "student", "student__user", "centre"),
            pk=pk,
        )
        if application.status != ExamApplication.Status.APPROVED:
            return Response({"detail": "Only approved applications can have an admit card generated."}, status=status.HTTP_400_BAD_REQUEST)
        if application.exam.centres.exists() and not application.centre_id:
            return Response({"detail": "Assign an exam centre before generating this admit card."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            _render_and_store_admit_card(application, force=True)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Could not regenerate admit card for application id=%s", application.pk)
            return Response(
                {"detail": "Could not generate the admit card. Check the application details and uploaded template, then try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        application.refresh_from_db()
        ApplicationEvent.objects.create(
            application=application,
            event_type="admit_card_regenerated",
            note="Admit card regenerated by staff.",
            actor=request.user,
        )
        return Response(StaffApplicationSerializer(application, context={"request": request}).data)


class StaffApplicationGrievanceListView(generics.ListAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamGrievanceSerializer

    def get_queryset(self):
        return ExamGrievance.objects.filter(application_id=self.kwargs["pk"]).select_related("application__exam", "responded_by")


class StaffGrievanceDetailView(generics.RetrieveUpdateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamGrievanceSerializer
    queryset = ExamGrievance.objects.select_related("application__exam", "responded_by")

    def patch(self, request, *args, **kwargs):
        grievance = self.get_object()
        previous_response = grievance.response
        serializer = self.get_serializer(grievance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        response_text = serializer.validated_data.get("response", grievance.response).strip()
        if "response" in serializer.validated_data and not response_text:
            return Response({"response": "Enter a response before sending it to the student."}, status=status.HTTP_400_BAD_REQUEST)
        updated = serializer.save(
            response=response_text,
            responded_by=request.user if response_text != previous_response else grievance.responded_by,
            responded_at=timezone.now() if response_text != previous_response else grievance.responded_at,
        )
        if response_text and response_text != previous_response:
            transaction.on_commit(lambda grievance_id=updated.pk: _queue_grievance_response_email(grievance_id))
        return Response(self.get_serializer(updated).data)


class StaffAutoAssignCentresView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def post(self, request):
        try:
            exam_id = int(request.data.get("exam_id"))
        except (TypeError, ValueError):
            return Response({"detail": "Select an exam before assigning centres."}, status=status.HTTP_400_BAD_REQUEST)

        exam = get_object_or_404(Exam, pk=exam_id)
        centres = list(exam.centres.filter(is_active=True).order_by("name"))
        if not centres:
            return Response({"detail": "This exam has no active centres assigned."}, status=status.HTTP_400_BAD_REQUEST)

        assigned = 0
        with transaction.atomic():
            applications = list(
                ExamApplication.objects.select_for_update()
                .filter(exam=exam, status=ExamApplication.Status.APPROVED, centre__isnull=True)
                .order_by("created_at", "id")
            )
            usage = {
                centre.id: ExamApplication.objects.filter(exam=exam, centre=centre).count()
                for centre in centres
            }
            for application in applications:
                available = [
                    centre for centre in centres
                    if not centre.capacity or usage[centre.id] < centre.capacity
                ]
                if not available:
                    break
                centre = min(available, key=lambda item: (usage[item.id], item.name.casefold()))
                application.centre = centre
                application.save(update_fields=["centre", "updated_at"])
                ApplicationEvent.objects.create(
                    application=application,
                    event_type="centre_assigned",
                    note=f"Auto-assigned to {centre.name}",
                    actor=request.user,
                )
                usage[centre.id] += 1
                assigned += 1

            unassigned = ExamApplication.objects.filter(
                exam=exam, status=ExamApplication.Status.APPROVED, centre__isnull=True,
            ).count()

        return Response({"assigned": assigned, "unassigned": unassigned})


class StaffApplicationPublicationView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def post(self, request):
        document = str(request.data.get("document", "")).strip()
        field = {"admit_card": "admit_card_published", "results": "results_published"}.get(document)
        if not field:
            return Response({"detail": "Choose admit_card or results to publish."}, status=status.HTTP_400_BAD_REQUEST)
        application_ids = request.data.get("application_ids") or []
        if not isinstance(application_ids, list):
            return Response({"detail": "application_ids must be a list."}, status=status.HTTP_400_BAD_REQUEST)
        queryset = _filtered_staff_applications(request.data).filter(status=ExamApplication.Status.APPROVED)
        if application_ids:
            queryset = queryset.filter(pk__in=application_ids)
        else:
            try:
                exam_id = int(request.data.get("exam_id"))
            except (TypeError, ValueError):
                return Response({"detail": "Select an exam to publish for all students."}, status=status.HTTP_400_BAD_REQUEST)
            queryset = queryset.filter(exam_id=exam_id)
        if document == "results":
            queryset = queryset.filter(result__isnull=False)

        published = 0
        corrected = 0
        skipped = 0
        already_published = 0
        generation_failed = 0
        published_ids = []
        email_ids = []
        for application in queryset.select_related("exam", "centre", "result"):
            was_published = bool(getattr(application, field))
            if document == "admit_card" and was_published:
                already_published += 1
            if document == "admit_card" and application.exam.centres.exists() and not application.centre_id:
                skipped += 1
                continue
            if document == "admit_card":
                try:
                    _render_and_store_admit_card(application)
                except Exception:
                    generation_failed += 1
                    logger.exception("Could not prepare admit card during publication for application id=%s", application.pk)
                    continue
            if document == "results" and application.results_published and publish_staged_result(application.result):
                corrected += 1
                ApplicationEvent.objects.create(
                    application=application, event_type="results_corrected",
                    note="Published reviewed marks and OMR correction.", actor=request.user,
                )
            if not getattr(application, field):
                setattr(application, field, True)
                application.save(update_fields=[field, "updated_at"])
                ApplicationEvent.objects.create(
                    application=application,
                    event_type=f"{document}_published",
                    note=f"{document.replace('_', ' ').title()} published by staff.",
                    actor=request.user,
                )
                published += 1
                published_ids.append(application.pk)
            if document == "admit_card" and not application.admit_card_email_sent_at and application.email:
                email_ids.append(application.pk)

        def queue_emails():
            try:
                if document == "admit_card":
                    from .tasks import send_exam_application_admit_card_email
                    for application_id in email_ids:
                        try:
                            send_exam_application_admit_card_email.delay(application_id)
                        except Exception:
                            ExamApplication.objects.filter(pk=application_id).update(
                                admit_card_email_last_error="Email could not be queued. Check the Celery broker and worker."
                            )
                            logger.exception("Could not queue admit-card email for application id=%s", application_id)
                else:
                    from .tasks import send_exam_application_result_email
                    for application_id in published_ids:
                        send_exam_application_result_email.delay(application_id)
            except Exception:
                logger.exception("Could not queue %s publication emails", document)

        transaction.on_commit(queue_emails)
        return Response({
            "published": published,
            "corrected": corrected,
            "skipped": skipped,
            "already_published": already_published,
            "generation_failed": generation_failed,
            "email_queued": len(email_ids) if document == "admit_card" else 0,
            "email_missing": sum(1 for application in queryset if document == "admit_card" and not application.email and application.admit_card_published),
        })


class StaffExamResultListCreateView(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamResultSerializer

    def get_queryset(self):
        queryset = ExamResult.objects.select_related("exam", "application").all()
        exam_id = self.request.query_params.get("exam")
        return queryset.filter(exam_id=exam_id) if exam_id else queryset

    def perform_create(self, serializer):
        application = serializer.validated_data["application"]
        existing = ExamResult.objects.filter(application=application).first()
        if existing:
            try:
                serializer.instance = save_marks_omr(
                    application, {key: value for key, value in serializer.validated_data.items() if key in ("total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks")},
                    None, "", self.request.user,
                )
            except ValueError as exc:
                raise serializers.ValidationError({"detail": str(exc)}) from exc
        else:
            try:
                serializer.instance = save_marks_omr(
                    application, {key: value for key, value in serializer.validated_data.items() if key in ("total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks")},
                    None, "", self.request.user,
                )
            except ValueError as exc:
                raise serializers.ValidationError({"detail": str(exc)}) from exc


class StaffExamResultDetailView(generics.RetrieveUpdateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    serializer_class = StaffExamResultSerializer
    queryset = ExamResult.objects.select_related("exam", "application").all()

    def perform_update(self, serializer):
        application = serializer.instance.application
        if application:
            try:
                serializer.instance = save_marks_omr(
                    application, {key: value for key, value in serializer.validated_data.items() if key in ("total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks")},
                    None, "", self.request.user,
                )
            except ValueError as exc:
                raise serializers.ValidationError({"detail": str(exc)}) from exc
        else:
            serializer.save()


MAX_RESULT_COPY_SIZE = 25 * 1024 * 1024


def _save_exam_result_copy(result, uploaded_file, user):
    if result.application_id:
        try:
            save_marks_omr(result.application, {}, validate_pdf_bytes(uploaded_file.name, uploaded_file.read()), uploaded_file.name, user)
        except ValueError as exc:
            raise serializers.ValidationError({"file": str(exc)}) from exc
        result.refresh_from_db()
        return result
    if Path(uploaded_file.name).suffix.lower() != ".pdf":
        raise serializers.ValidationError({"file": "Exam copies must be PDF files."})
    if uploaded_file.size > MAX_RESULT_COPY_SIZE:
        raise serializers.ValidationError({"file": "Each exam copy must be 25 MB or smaller."})
    asset = MediaAsset.objects.create(
        name=uploaded_file.name[:300], file=uploaded_file,
        asset_type=MediaAsset.AssetType.DOCUMENT, mime_type="application/pdf",
        file_size=uploaded_file.size, uploaded_by=user,
    )
    result.copy_file = asset
    result.copy_status = ExamResult.CopyStatus.UPLOADED
    result.save(update_fields=["copy_file", "copy_status", "updated_at"])
    return result


class StaffExamResultCopyUploadView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        result = get_object_or_404(ExamResult.objects.select_related("application"), pk=pk)
        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return Response({"detail": "Choose a PDF exam copy to upload."}, status=status.HTTP_400_BAD_REQUEST)
        _save_exam_result_copy(result, uploaded_file, request.user)
        return Response(StaffExamResultSerializer(result, context={"request": request}).data)


class StaffExamResultOMRDownloadView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def get(self, request, pk):
        result = get_object_or_404(ExamResult, pk=pk)
        field = result.pending_omr_file if request.query_params.get("pending") == "1" else result.omr_file
        if not field:
            return Response({"detail": "No OMR PDF is available."}, status=status.HTTP_404_NOT_FOUND)
        field.open("rb")
        response = FileResponse(field, as_attachment=True, filename=f"{result.roll_number}-OMR.pdf", content_type="application/pdf")
        response["Cache-Control"] = "private, no-store"
        return response


class StaffExamResultCopyImportView(APIView):
    """Attach PDF copies whose filenames match approved enrollment numbers."""

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        try:
            exam_id = int(request.data.get("exam_id"))
        except (TypeError, ValueError):
            return Response({"detail": "Select an exam before importing exam copies."}, status=status.HTTP_400_BAD_REQUEST)
        files = request.FILES.getlist("files")
        if not files:
            return Response({"detail": "Choose one or more PDF exam copies."}, status=status.HTTP_400_BAD_REQUEST)
        applications = ExamApplication.objects.filter(exam_id=exam_id, status=ExamApplication.Status.APPROVED).only("id", "exam_id", "application_number", "roll_number")
        by_roll_number = {}
        for item in applications:
            for value in (item.roll_number, item.application_number):
                if value:
                    by_roll_number[value.strip().casefold()] = item
        uploaded, not_found, rejected = 0, [], []
        for uploaded_file in files:
            roll_number = Path(uploaded_file.name).stem.strip()
            application = by_roll_number.get(roll_number.casefold())
            if not application:
                not_found.append(roll_number or uploaded_file.name)
                continue
            try:
                result, _ = ExamResult.objects.get_or_create(application=application, defaults={"exam_id": exam_id, "roll_number": application.roll_number or ""})
                _save_exam_result_copy(result, uploaded_file, request.user)
                uploaded += 1
            except serializers.ValidationError as exc:
                rejected.append({"file": uploaded_file.name, "error": str(exc.detail.get("file", "Invalid file."))})
        return Response({"uploaded": uploaded, "not_found": not_found, "rejected": rejected})


class StaffExamResultEmailResendView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    def post(self, request):
        attachment_mode = str(request.data.get("attachments", "all")).strip()
        if attachment_mode not in {"all", "certificate", "copy"}:
            return Response({"detail": "Choose certificate, copy, or all attachments."}, status=status.HTTP_400_BAD_REQUEST)
        result_ids = request.data.get("result_ids") or []
        if not isinstance(result_ids, list) or not result_ids:
            return Response({"detail": "Select at least one result email to resend."}, status=status.HTTP_400_BAD_REQUEST)
        application_ids = list(ExamApplication.objects.filter(status=ExamApplication.Status.APPROVED, results_published=True, result__id__in=result_ids).values_list("id", flat=True))
        if not application_ids:
            return Response({"detail": "Select published results to resend."}, status=status.HTTP_400_BAD_REQUEST)

        def queue_emails():
            from .tasks import send_exam_application_result_email
            for application_id in application_ids:
                send_exam_application_result_email.delay(application_id, attachment_mode, True)

        transaction.on_commit(queue_emails)
        return Response({"queued": len(application_ids)})


class StaffApplicationTransitionView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsStaffUser]

    allowed = {
        ExamApplication.Status.SUBMITTED: {ExamApplication.Status.UNDER_REVIEW, ExamApplication.Status.REJECTED},
        ExamApplication.Status.RESUBMITTED: {ExamApplication.Status.UNDER_REVIEW, ExamApplication.Status.REJECTED},
        ExamApplication.Status.UNDER_REVIEW: {ExamApplication.Status.CORRECTION_REQUIRED, ExamApplication.Status.APPROVED, ExamApplication.Status.REJECTED},
        ExamApplication.Status.CORRECTION_REQUIRED: {ExamApplication.Status.UNDER_REVIEW, ExamApplication.Status.REJECTED},
    }

    def post(self, request, pk):
        application = ExamApplication.objects.get(pk=pk)
        to_status = request.data.get("status")
        if to_status not in self.allowed.get(application.status, set()):
            return Response({"detail": f"Cannot move {application.status} to {to_status}."}, status=status.HTTP_400_BAD_REQUEST)
        note = str(request.data.get("note", ""))
        previous = application.status
        application.status = to_status
        application.reviewed_by = request.user
        application.reviewed_at = timezone.now()
        application.review_notes = note
        with transaction.atomic():
            application.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_notes", "updated_at"])
            event = ApplicationEvent.objects.create(
                application=application,
                event_type="status_changed",
                from_status=previous,
                to_status=to_status,
                note=note,
                actor=request.user,
            )
            if to_status in {ExamApplication.Status.CORRECTION_REQUIRED, ExamApplication.Status.APPROVED, ExamApplication.Status.REJECTED}:
                transaction.on_commit(lambda event_id=event.pk: _queue_application_status_email(event_id))
        return Response(ApplicationSerializer(application, context={"request": request}).data)


def _queue_application_status_email(event_id):
    import logging
    from .tasks import send_exam_application_status_email

    try:
        send_exam_application_status_email.delay(event_id)
    except Exception as exc:
        ApplicationEvent.objects.filter(pk=event_id).update(notification_email_last_error=str(exc)[:4000])
        logging.getLogger(__name__).exception("Could not queue application status email")


def _queue_grievance_response_email(grievance_id):
    from .tasks import send_exam_grievance_response_email

    try:
        send_exam_grievance_response_email.delay(grievance_id)
    except Exception:
        logger.exception("Could not queue grievance response email for grievance id=%s", grievance_id)
