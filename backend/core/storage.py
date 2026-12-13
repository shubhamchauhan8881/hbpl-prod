from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateMediaStorage(FileSystemStorage):
    """Filesystem storage whose private root is configured per deployment."""

    def __init__(self):
        super().__init__(location=settings.PRIVATE_MEDIA_ROOT)
