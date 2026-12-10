"""Public sponsor directory and staff-only sponsor editing."""
from urllib.parse import urlsplit
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from rest_framework import generics, serializers, status
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404

from .models import Event, Sponsor


class SponsorSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="event.title", read_only=True)
    logo_url = serializers.SerializerMethodField()
    founder_photo_url = serializers.SerializerMethodField()

    class Meta:
        model = Sponsor
        fields = ["id", "business_name", "logo", "logo_url", "description", "founder_name",
                  "founder_designation", "founder_photo", "founder_photo_url", "event", "event_title",
                  "season", "website_url", "display_order", "status"]
        extra_kwargs = {"logo": {"write_only": True}, "founder_photo": {"write_only": True},
                        "status": {"read_only": True}}

    def get_logo_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.logo.url) if obj.logo else None

    def get_founder_photo_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.founder_photo.url) if obj.founder_photo else None

    def validate_website_url(self, value):
        if value and urlsplit(value).scheme.lower() not in ("http", "https"):
            raise serializers.ValidationError("Use an HTTP or HTTPS website URL.")
        return value

    def validate_event(self, value):
        if value and not Event.objects.filter(pk=value.pk).exists():
            raise serializers.ValidationError("Choose an existing event.")
        return value

    def _validate_image(self, file):
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Image must be 5 MB or smaller.")
        if Path(file.name).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            raise serializers.ValidationError("Use a JPEG, PNG, or WebP filename.")
        try:
            with Image.open(file) as image:
                if image.format not in ("JPEG", "PNG", "WEBP") or image.width * image.height > 25_000_000:
                    raise serializers.ValidationError("Use a JPEG, PNG, or WebP image up to 25 megapixels.")
                image.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            raise serializers.ValidationError("Upload a readable JPEG, PNG, or WebP image.")
        finally:
            file.seek(0)
        return file

    def validate_logo(self, value):
        return self._validate_image(value)

    def validate_founder_photo(self, value):
        return self._validate_image(value)


class PublicSponsorList(generics.ListAPIView):
    serializer_class = SponsorSerializer
    pagination_class = None

    def get_queryset(self):
        return Sponsor.objects.filter(status="published").select_related("event").order_by("display_order", "id")


class StaffSponsorListCreate(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    serializer_class = SponsorSerializer
    pagination_class = None
    queryset = Sponsor.objects.select_related("event").all()


class StaffSponsorDetail(generics.RetrieveUpdateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    serializer_class = SponsorSerializer
    queryset = Sponsor.objects.select_related("event").all()


class StaffSponsorStatus(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        sponsor = get_object_or_404(Sponsor, pk=pk)
        action = request.data.get("action")
        if action not in ("publish", "unpublish", "archive"):
            return Response({"action": ["Choose Publish, Unpublish, or Archive."]}, status=status.HTTP_400_BAD_REQUEST)
        if action == "publish" and (not sponsor.logo or not sponsor.founder_photo):
            return Response({"images": ["Add a logo and founder photo before publishing."]}, status=status.HTTP_400_BAD_REQUEST)
        sponsor.status = {"publish": "published", "unpublish": "draft", "archive": "archived"}[action]
        sponsor.save(update_fields=["status", "updated_at"])
        return Response(SponsorSerializer(sponsor, context={"request": request}).data)


class SponsorEventList(generics.ListAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    pagination_class = None

    def get(self, request):
        return Response(list(Event.objects.order_by("-date").values("id", "title", "date")))
