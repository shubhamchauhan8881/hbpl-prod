"""Staff-managed homepage toppers and event videos."""
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, UnidentifiedImageError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import HomepageTopper, HomepageVideo


class TopperSerializer(serializers.ModelSerializer):
    photo_url = serializers.SerializerMethodField()

    class Meta:
        model = HomepageTopper
        fields = ["id", "competition_year", "rank", "student_name", "class_name", "school_name", "photo", "photo_url", "photo_permission_confirmed", "status"]
        extra_kwargs = {"photo": {"write_only": True}, "status": {"read_only": True}}

    def get_photo_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.photo.url) if obj.photo else None

    def validate_photo(self, file):
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Photo must be 5 MB or smaller.")
        if Path(file.name).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            raise serializers.ValidationError("Use a JPEG, PNG, or WebP filename.")
        try:
            with Image.open(file) as image:
                if image.format not in ("JPEG", "PNG", "WEBP") or image.width * image.height > 25_000_000:
                    raise serializers.ValidationError("Use a JPEG, PNG, or WebP photo up to 25 megapixels.")
                image.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            raise serializers.ValidationError("Upload a readable JPEG, PNG, or WebP photo.")
        finally:
            file.seek(0)
        return file

    def validate(self, attrs):
        year = attrs.get("competition_year", getattr(self.instance, "competition_year", 2026))
        rank = attrs.get("rank", getattr(self.instance, "rank", None))
        if rank is not None and not 1 <= rank <= 10:
            raise serializers.ValidationError({"rank": "Rank must be between 1 and 10."})
        if HomepageTopper.objects.filter(competition_year=year, rank=rank).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError({"rank": "This rank is already used for this competition year."})
        if self.instance and self.instance.status == "published" and attrs.get("photo_permission_confirmed") is False:
            raise serializers.ValidationError({"photo_permission_confirmed": "Unpublish before removing photo permission confirmation."})
        return attrs


def youtube_id(value):
    parts = urlsplit(value)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or parts.username or parts.password or parts.port:
        return None
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        if parts.path == "/watch":
            ids = parse_qs(parts.query).get("v", [])
            candidate = ids[0] if len(ids) == 1 else ""
        elif parts.path.startswith(("/shorts/", "/embed/", "/live/")):
            candidate = parts.path.strip("/").split("/")[-1]
        else:
            return None
    elif host in ("youtu.be", "www.youtu.be"):
        candidate = parts.path.strip("/")
    else:
        return None
    return candidate if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate) else None


class VideoSerializer(serializers.ModelSerializer):
    youtube_url = serializers.CharField(write_only=True, required=False)
    watch_url = serializers.SerializerMethodField()
    embed_url = serializers.SerializerMethodField()

    class Meta:
        model = HomepageVideo
        fields = ["id", "year", "title", "youtube_url", "video_id", "watch_url", "embed_url", "display_order", "status"]
        read_only_fields = ["video_id", "status"]

    def get_watch_url(self, obj):
        return f"https://www.youtube.com/watch?v={obj.video_id}"

    def get_embed_url(self, obj):
        return f"https://www.youtube-nocookie.com/embed/{obj.video_id}"

    def validate(self, attrs):
        url = attrs.pop("youtube_url", None)
        if url is not None:
            video_id = youtube_id(url)
            if not video_id:
                raise serializers.ValidationError({"youtube_url": "Enter a valid youtube.com or youtu.be video link."})
            attrs["video_id"] = video_id
        elif not self.instance:
            raise serializers.ValidationError({"youtube_url": "Enter a YouTube video link."})
        return attrs


class PublicHighlights(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        toppers = HomepageTopper.objects.filter(competition_year=2026, status="published").order_by("rank")
        videos = HomepageVideo.objects.filter(year=2026, status="published").order_by("display_order", "id")
        return Response({
            "toppers": [{"id": t.pk, "rank": t.rank, "student_name": t.student_name, "class_name": t.class_name, "school_name": t.school_name, "photo_url": request.build_absolute_uri(t.photo.url)} for t in toppers if t.photo],
            "videos": [{"id": v.pk, "title": v.title, "video_id": v.video_id, "watch_url": f"https://www.youtube.com/watch?v={v.video_id}", "embed_url": f"https://www.youtube-nocookie.com/embed/{v.video_id}"} for v in videos],
        })


class StaffTopperListCreate(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    serializer_class = TopperSerializer
    pagination_class = None
    queryset = HomepageTopper.objects.all()


class StaffTopperDetail(generics.RetrieveUpdateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    serializer_class = TopperSerializer
    queryset = HomepageTopper.objects.all()


class StaffVideoListCreate(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    serializer_class = VideoSerializer
    pagination_class = None
    queryset = HomepageVideo.objects.all()


class StaffVideoDetail(generics.RetrieveUpdateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    serializer_class = VideoSerializer
    queryset = HomepageVideo.objects.all()


class StaffHighlightStatus(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]
    model = None

    def post(self, request, pk):
        item = get_object_or_404(self.model, pk=pk)
        action = request.data.get("action")
        if action not in ("publish", "unpublish", "archive"):
            return Response({"action": ["Choose Publish, Unpublish, or Archive."]}, status=400)
        if action == "publish" and isinstance(item, HomepageTopper):
            errors = {}
            if not item.photo:
                errors["photo"] = ["Upload a student photo before publishing."]
            if not item.photo_permission_confirmed:
                errors["photo_permission_confirmed"] = ["Confirm permission to publish this student's photo and details."]
            if errors:
                return Response(errors, status=400)
        item.status = {"publish": "published", "unpublish": "draft", "archive": "archived"}[action]
        item.save(update_fields=["status"])
        return Response({"status": item.status})


class StaffTopperStatus(StaffHighlightStatus):
    model = HomepageTopper


class StaffVideoStatus(StaffHighlightStatus):
    model = HomepageVideo
