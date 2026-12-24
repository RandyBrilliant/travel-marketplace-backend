import logging
import mimetypes
import uuid

from django.conf import settings
from django.core.files.storage import default_storage, storages
from django.core.signing import BadSignature
from django.http import FileResponse, Http404, HttpResponseRedirect
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from backend.storage import is_private, read_private_link_token
from backend.uploads import detect_image_extension

logger = logging.getLogger(__name__)

MAX_RICHTEXT_IMAGE_BYTES = 5 * 1024 * 1024


class MediaUploadView(APIView):
    """Generic media upload endpoint for images used in rich text content."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        uploaded_file = request.FILES.get('file')

        if not uploaded_file:
            return Response(
                {"error": "No file provided"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if uploaded_file.size > MAX_RICHTEXT_IMAGE_BYTES:
            return Response(
                {"error": "File size must be less than 5MB"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # The client's filename and Content-Type are not trusted: the format is
        # read from the file itself and only JPEG/PNG/WEBP/GIF are accepted.
        # This keeps HTML/SVG and other browser-executable files off /media/.
        try:
            extension = detect_image_extension(uploaded_file)
        except serializers.ValidationError:
            return Response(
                {"error": "File must be a JPG, PNG, WEBP or GIF image"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            unique_filename = f"{uuid.uuid4().hex}{extension}"
            saved_path = default_storage.save(f"media/richtext/{unique_filename}", uploaded_file)
            file_url = request.build_absolute_uri(default_storage.url(saved_path))
        except Exception:
            logger.exception("Rich-text image upload failed")
            return Response(
                {"error": "Failed to upload file"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        return Response({
            "file_url": file_url,
            "filename": unique_filename,
            "size": uploaded_file.size,
            "content_type": f"image/{extension.lstrip('.').replace('jpg', 'jpeg')}",
        })


def private_media(request, token):
    """
    Serve a passport or payment proof from the server disk through a signed
    link. The API only hands these links to users who may see the record; the
    link itself needs no login, like a signed Spaces link.
    """
    try:
        name = read_private_link_token(token)
        file = storages["private"].open(name, "rb")
    except (BadSignature, FileNotFoundError):  # includes expired links
        raise Http404
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response = FileResponse(file, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'"
    return response


def moved_media(request, path):
    """
    Old /media/ links (saved inside rich text, shared or indexed) for files
    that now live on Spaces. nginx sends requests here only when the file is
    not on the server disk.
    """
    if settings.MEDIA_STORAGE != "spaces" or is_private(path):
        raise Http404
    response = HttpResponseRedirect(default_storage.url(path))
    response["Cache-Control"] = "public, max-age=86400"
    return response
