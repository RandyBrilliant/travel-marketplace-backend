"""
Where uploaded files live.

Public files (tour images, itinerary PDFs, profile photos) use the "default"
storage. Private files (passports, payment proofs) use the "private" storage,
whose links are signed and expire.

MEDIA_STORAGE selects the backend for both: "local" (server disk) or "spaces"
(DigitalOcean Spaces). File names in the database are the same in both, so
switching only needs the files copied: `manage.py copy_media_to_spaces`.
"""
from django.conf import settings
from django.core import signing
from django.core.files.storage import FileSystemStorage, Storage, storages
from django.urls import reverse
from django.utils.deconstruct import deconstructible

# Folders holding private files. nginx refuses to serve these from /media/.
PRIVATE_PREFIXES = ("passports/", "payments/", "itinerary_payments/")

_LINK_SALT = "private-media"


def is_private(name):
    return name.startswith(PRIVATE_PREFIXES)


def read_private_link_token(token):
    """Return the file name in a signed local link, or raise BadSignature."""
    return signing.loads(token, salt=_LINK_SALT, max_age=settings.PRIVATE_MEDIA_URL_SECONDS)


class SignedFileSystemStorage(FileSystemStorage):
    """Private files on the server disk, linked through PrivateMediaView."""

    def url(self, name):
        return reverse("private_media", args=[signing.dumps(name, salt=_LINK_SALT)])


@deconstructible
class PrivateMediaStorage(Storage):
    """
    Storage for private model fields; forwards to STORAGES["private"].

    Resolving it on each use keeps migrations the same in every environment.
    """

    @property
    def _target(self):
        return storages["private"]

    def open(self, name, mode="rb"):
        return self._target.open(name, mode)

    def save(self, name, content, max_length=None):
        return self._target.save(name, content, max_length=max_length)

    def path(self, name):
        return self._target.path(name)

    def delete(self, name):
        return self._target.delete(name)

    def exists(self, name):
        return self._target.exists(name)

    def size(self, name):
        return self._target.size(name)

    def url(self, name):
        return self._target.url(name)

    def get_modified_time(self, name):
        return self._target.get_modified_time(name)
