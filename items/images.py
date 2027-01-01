from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from rest_framework import serializers

MAX_IMAGES_PER_ITEM = 5
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_SIDE = 1600


def clean_photo(upload):
    """Return the photo as a resized JPEG.

    Saving a fresh copy also drops hidden details such as GPS location, which
    phones store inside photos and which would reveal where the owner lives.
    """
    try:
        upload.seek(0)
        with Image.open(upload) as original:
            photo = ImageOps.exif_transpose(original).convert('RGB')
        photo.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        photo.info.clear()
        output = BytesIO()
        photo.save(output, format='JPEG', quality=85)
    except (OSError, ValueError, SyntaxError):
        raise serializers.ValidationError(
            {'images': ['One of the photos could not be read.']}
        )
    return ContentFile(output.getvalue(), name='photo.jpg')
