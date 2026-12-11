"""Gallery drafts, idempotent uploads and permission-checked image delivery."""
from io import BytesIO
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.files.base import ContentFile
from django.db import transaction, IntegrityError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import GalleryImage, Event
from .views import StaffWithModelPermissions

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 25_000_000

def validate_photo(file):
    if file.size > MAX_BYTES:
        raise serializers.ValidationError("Image must be 10 MB or smaller.")
    try:
        with Image.open(file) as im:
            if im.format not in ("JPEG", "PNG", "WEBP"):
                raise serializers.ValidationError("Use JPEG, PNG or WebP.")
            if im.width < 32 or im.height < 32 or im.width > 10000 or im.height > 10000 or im.width * im.height > MAX_PIXELS:
                raise serializers.ValidationError("Dimensions must be 32?10000 pixels per side, up to 25 megapixels.")
            im.verify()
        file.seek(0)
        with Image.open(file) as im:
            im.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise serializers.ValidationError("This file is not a readable image.")
    finally:
        file.seek(0)
    return file

def store_photo(obj, file):
    # Re-encoding removes metadata and gives every stored image a known format.
    with Image.open(file) as source:
        im = ImageOps.exif_transpose(source).convert("RGB")
        original = BytesIO()
        im.save(original, "JPEG", quality=90)
        obj.private_image.save(str(uuid4()) + ".jpg", ContentFile(original.getvalue()), save=False)
        im.thumbnail((640, 640))
        thumb = BytesIO()
        im.save(thumb, "WEBP", quality=80)
        obj.thumbnail.save(str(uuid4()) + ".webp", ContentFile(thumb.getvalue()), save=False)

def privatize_legacy(obj):
    if obj.image and not obj.private_image:
        with obj.image.open("rb") as file:
            store_photo(obj, file)
        obj.save(update_fields=["private_image", "thumbnail"])
    if obj.image:
        obj.image.delete(save=False)
        obj.save(update_fields=["image"])

class GallerySerializer(serializers.ModelSerializer):
    image = serializers.ImageField(write_only=True, required=False)
    image_url = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()
    event_title = serializers.CharField(source="event.title", read_only=True)
    title = serializers.CharField(max_length=200, allow_blank=True, required=False)
    category = serializers.CharField(max_length=50)
    class Meta:
        model = GalleryImage
        fields = ["id", "title", "category", "event", "event_title", "image", "image_url", "thumbnail_url", "is_published", "upload_key"]
        read_only_fields = ["is_published"]
    def get_image_url(self, obj):
        return self.context["request"].build_absolute_uri(f"/api/gallery/{obj.pk}/image/")
    def get_thumbnail_url(self, obj):
        return self.context["request"].build_absolute_uri(f"/api/gallery/{obj.pk}/thumbnail/")
    def validate_image(self, value):
        return validate_photo(value)
    def validate_category(self, value):
        if value.lower() not in ("action", "ceremony", "team", "other"):
            raise serializers.ValidationError("Choose Action, Ceremony, Team or Other.")
        return value.title()
    def create(self, validated_data):
        file = validated_data.pop("image", None)
        if not file:
            raise serializers.ValidationError({"image": "Choose a photo."})
        obj = GalleryImage(**validated_data, is_published=False)
        store_photo(obj, file)
        obj.save()
        return obj
    def update(self, instance, validated_data):
        file = validated_data.pop("image", None)
        validated_data.pop("upload_key", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if file:
            privatize_legacy(instance)
            store_photo(instance, file)
            instance.is_published = False
        instance.save()
        return instance

class PublicGallerySerializer(GallerySerializer):
    class Meta(GallerySerializer.Meta):
        fields = ["id", "title", "category", "event", "event_title", "image_url", "thumbnail_url"]

class PublicGallery(generics.ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = PublicGallerySerializer
    pagination_class = None
    queryset = GalleryImage.objects.filter(is_published=True).select_related("event").order_by("id")

class StaffGallery(generics.ListCreateAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [StaffWithModelPermissions]
    serializer_class = GallerySerializer
    pagination_class = None
    queryset = GalleryImage.objects.select_related("event").order_by("-id")
    def create(self, request, *args, **kwargs):
        key = serializers.UUIDField().run_validation(request.data.get("upload_key")) if request.data.get("upload_key") else None
        # A stable upload UUID lets a lost response be retried without another record.
        try:
            with transaction.atomic():
                if key:
                    existing = GalleryImage.objects.filter(upload_key=key).first()
                    if existing:
                        return Response(self.get_serializer(existing).data)
                return super().create(request, *args, **kwargs)
        except IntegrityError:
            existing = GalleryImage.objects.filter(upload_key=key).first() if key else None
            if existing:
                return Response(self.get_serializer(existing).data)
            raise

class StaffGalleryDetail(generics.RetrieveUpdateDestroyAPIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [StaffWithModelPermissions]
    serializer_class = GallerySerializer
    queryset = GalleryImage.objects.all()
    def perform_destroy(self, instance):
        for field in (instance.image, instance.private_image, instance.thumbnail):
            if field:
                field.delete(save=False)
        instance.delete()

class GalleryPublish(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [StaffWithModelPermissions]
    queryset = GalleryImage.objects.all()
    def patch(self, request):
        ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=500, allow_empty=False).run_validation(request.data.get("ids"))
        published = serializers.BooleanField().run_validation(request.data.get("published"))
        with transaction.atomic():
            items = list(GalleryImage.objects.select_for_update().filter(pk__in=ids))
            if len(items) != len(set(ids)):
                return Response({"detail": "One or more photos no longer exist."}, status=400)
            for item in items:
                if not published:
                    privatize_legacy(item)
                item.is_published = published
                item.save(update_fields=["is_published"])
        return Response({"updated": len(items)})

class GalleryFile(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [AllowAny]
    def get(self, request, pk, thumbnail=False):
        obj = get_object_or_404(GalleryImage, pk=pk)
        if not obj.is_published and not (request.user.is_authenticated and request.user.is_staff):
            raise Http404
        if thumbnail and not obj.thumbnail and obj.image:
            with obj.image.open("rb") as source:
                store_photo(obj, source)
            obj.save(update_fields=["private_image", "thumbnail"])
        field = obj.thumbnail if thumbnail else obj.private_image
        if not field:
            field = obj.private_image or obj.image
        if not field:
            raise Http404
        try:
            response = FileResponse(field.open("rb"), content_type="image/webp" if field.name.endswith(".webp") else ("image/png" if field.name.lower().endswith(".png") else "image/jpeg"))
        except FileNotFoundError:
            raise Http404
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response

class GalleryEvents(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [StaffWithModelPermissions]
    queryset = GalleryImage.objects.all()
    def get(self, request):
        return Response(list(Event.objects.order_by("-date").values("id", "title")))
