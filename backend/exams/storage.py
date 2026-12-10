from django.conf import settings
from django.core.files.storage import FileSystemStorage


# Admit cards contain student profile data and must stay outside public MEDIA_URL.
private_admit_card_storage = FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)
private_omr_storage = FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)
