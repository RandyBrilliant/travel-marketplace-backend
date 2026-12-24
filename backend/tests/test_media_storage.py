"""
Uploaded files: private ones are only reachable through expiring signed links,
and everything works the same on the server disk and on DigitalOcean Spaces.

The Spaces tests need `pip install "moto[s3]"` (a local fake of the S3 API) and
are skipped without it.
"""
import mimetypes
import shutil
import tempfile
from io import BytesIO, StringIO
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.apps import apps
from django.conf import settings
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.db.models import FileField
from django.test import SimpleTestCase, override_settings
from django.urls import path
from django.utils import timezone
from django.utils.module_loading import import_string
from PIL import Image

from backend.media_views import moved_media
from backend.spaces import spaces_storages
from backend.storage import PRIVATE_PREFIXES, PrivateMediaStorage
from backend.tests.test_after_commit import AfterCommitTestCase
from backend.uploads import DOCUMENT_EXTENSIONS, IMAGE_FORMAT_EXTENSIONS
from travel.models import Booking, Payment, SeatSlot, TourImage
from travel.services import cancel_booking

try:
    import boto3
    from moto import mock_aws
except ImportError:
    mock_aws = None

MEDIA_ROOT = tempfile.mkdtemp(prefix="media-storage-tests-")
SPACES = {
    "bucket": "goholiday",
    "region": "sgp1",
    "access_key": "test-key",
    "secret_key": "test-secret",
    "public_domain": "",
}
PUBLIC_BASE = "https://goholiday.sgp1.digitaloceanspaces.com/"
# moto intercepts every request to AWS addresses. Requests to a Spaces address
# would leave the machine, so the fake bucket is used through an AWS one.
FAKE_ENDPOINT = "https://s3.ap-southeast-1.amazonaws.com"
FAKE_SPACES = {**SPACES, "endpoint_url": FAKE_ENDPOINT}

urlpatterns = [path("media/<path:path>", moved_media)]


def tearDownModule():
    shutil.rmtree(MEDIA_ROOT, ignore_errors=True)


def image_bytes(image_format="PNG"):
    output = BytesIO()
    Image.new("RGB", (8, 8), (200, 10, 10)).save(output, format=image_format)
    return output.getvalue()


def image_file(name="photo.png"):
    return ContentFile(image_bytes(), name=name)


class ConfigurationTests(SimpleTestCase):
    def test_private_fields_use_private_storage_and_blocked_folders(self):
        """A private field outside PRIVATE_PREFIXES would be served by nginx."""
        private = {"SeatSlot.passport", "Payment.proof_image", "ItineraryTransaction.payment_proof_image"}
        found = set()
        for model in apps.get_models():
            for field in model._meta.concrete_fields:
                if isinstance(field, FileField):
                    name = field.generate_filename(None, "a.png")
                    is_private = isinstance(field.storage, PrivateMediaStorage)
                    self.assertEqual(name.startswith(PRIVATE_PREFIXES), is_private, field)
                    if is_private:
                        found.add(f"{model.__name__}.{field.name}")
        self.assertEqual(found, private)

    def test_nginx_blocks_the_private_folders(self):
        folders = "|".join(prefix.rstrip("/") for prefix in PRIVATE_PREFIXES)
        for config in ("data.goholiday.id.conf", "data.goholiday.id.http-only.conf"):
            text = (Path(settings.BASE_DIR) / "nginx" / config).read_text()
            self.assertIn(f"location ~ ^/media/({folders})/ {{\n        return 404;", text)

    def test_every_allowed_upload_type_is_known(self):
        """Unknown types are stored as application/octet-stream (a download)."""
        for extension in {*IMAGE_FORMAT_EXTENSIONS.values(), *DOCUMENT_EXTENSIONS}:
            self.assertIsNotNone(mimetypes.guess_type(f"a{extension}")[0], extension)

    def test_missing_spaces_settings_are_named(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "SPACES_SECRET_KEY"):
            spaces_storages(**{**SPACES, "secret_key": ""})

    def test_spaces_addresses(self):
        """Links are made offline, so the real Spaces address can be checked."""
        for public_domain in ("", "goholiday.sgp1.cdn.digitaloceanspaces.com"):
            config = spaces_storages(**{**SPACES, "public_domain": public_domain}, link_seconds=600)
            public, private = (
                import_string(config[key]["BACKEND"])(**config[key]["OPTIONS"])
                for key in ("default", "private")
            )
            base = f"https://{public_domain}/" if public_domain else PUBLIC_BASE
            self.assertEqual(public.url("tours/gallery/a.webp"), f"{base}tours/gallery/a.webp")
            link = private.url("passports/a.webp")
            # Signed links must use the Spaces address, never the CDN.
            self.assertTrue(link.startswith(f"{PUBLIC_BASE}passports/a.webp?"), link)
            self.assertIn("X-Amz-Expires=600", link)


class MediaTestCase(AfterCommitTestCase):
    def setUp(self):
        super().setUp()
        for folder in Path(MEDIA_ROOT).iterdir():
            shutil.rmtree(folder)

    def book_with_passport(self):
        """Returns the booking as the customer sees it."""
        self.api.force_authenticate(self.customer.user)
        response = self.api.post(
            "/api/v1/customers/me/bookings/",
            {
                "tour_date": self.date.id,
                "seat_slots": '[{"passenger_name": "P1", "visa_required": true}]',
                "passport_0": image_file(),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        url = f"/api/v1/customers/me/bookings/{response.data['id']}/"
        response = self.api.patch(
            f"{url}payment/",
            {"amount": 1, "transfer_date": str(timezone.localdate()), "proof_image": image_file()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.data)
        return self.api.get(url).data


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class LocalPrivateMediaTests(MediaTestCase):
    def links(self, booking):
        return [
            booking["seat_slots"][0]["passport_url"],
            booking["seat_slots"][0]["passport"],
            booking["payments"][0]["proof_image"],
            booking["payment_proof_image"],
        ]

    def test_links_are_signed_and_open_the_file(self):
        self.api.force_authenticate(None)
        for link in self.links(self.book_with_passport()):
            with self.subTest(link=link):
                self.assertNotIn("passports/", link)
                self.api.logout()
                response = self.api.get(urlparse(link).path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(response["Content-Type"], ("image/png", "image/webp"))
                self.assertEqual(response["Cache-Control"], "private, no-store")
                Image.open(BytesIO(b"".join(response.streaming_content))).verify()

    def test_expired_changed_and_forged_links_fail(self):
        link = urlparse(self.links(self.book_with_passport())[0]).path
        with override_settings(PRIVATE_MEDIA_URL_SECONDS=-1):
            self.assertEqual(self.api.get(link).status_code, 404)
        name = SeatSlot.objects.exclude(passport="").exclude(passport=None).get().passport.name
        for token in (link.split("/")[-2] + "x", signing.dumps(name), signing.dumps("../db.sqlite3", salt="private-media")):
            with self.subTest(token=token):
                self.assertIn(self.api.get(f"/api/v1/media/private/{token}/").status_code, (400, 404))

    def test_images_are_still_converted_and_originals_removed(self):
        image = TourImage.objects.create(package=self.tour, image=image_file())
        image.refresh_from_db()
        self.assertTrue(image.image.name.endswith(".webp"))
        names = [p.suffix for p in Path(MEDIA_ROOT).rglob("*") if p.is_file()]
        self.assertEqual(names, [".webp"])

    def test_cancelling_deletes_the_passport_even_if_storage_fails(self):
        self.book_with_passport()
        slot = SeatSlot.objects.exclude(passport="").exclude(passport=None).get()
        with patch.object(PrivateMediaStorage, "delete", side_effect=OSError("down")) as delete:
            with self.assertLogs("django.db.backends.base", "ERROR"):
                cancel_booking(Booking.objects.get())
        delete.assert_called_once_with(slot.passport.name)
        slot.refresh_from_db()
        self.assertFalse(slot.passport)

    @override_settings(ROOT_URLCONF=__name__, MEDIA_STORAGE="local")
    def test_old_links_do_not_redirect_while_files_are_local(self):
        self.assertEqual(self.client.get("/media/tours/gallery/a.webp").status_code, 404)


@skipUnless(mock_aws, "moto is not installed")
@override_settings(
    MEDIA_ROOT=MEDIA_ROOT,
    MEDIA_STORAGE="spaces",
    SPACES=FAKE_SPACES,
    STORAGES={**settings.STORAGES, **(spaces_storages(**FAKE_SPACES) if mock_aws else {})},
)
class SpacesTests(MediaTestCase):
    def setUp(self):
        mock = mock_aws()
        mock.start()
        self.addCleanup(mock.stop)
        self.s3 = boto3.client(
            "s3", region_name="ap-southeast-1", endpoint_url=FAKE_ENDPOINT,
            aws_access_key_id="k", aws_secret_access_key="s",
        )
        self.s3.create_bucket(
            Bucket="goholiday", CreateBucketConfiguration={"LocationConstraint": "ap-southeast-1"}
        )
        super().setUp()

    def keys(self):
        return {o["Key"] for o in self.s3.list_objects_v2(Bucket="goholiday").get("Contents", [])}

    def is_public(self, key):
        grants = self.s3.get_object_acl(Bucket="goholiday", Key=key)["Grants"]
        return any("AllUsers" in grant["Grantee"].get("URI", "") for grant in grants)

    def test_private_files_have_private_acl_and_expiring_links(self):
        booking = self.book_with_passport()
        for link in (
            booking["seat_slots"][0]["passport_url"],
            booking["seat_slots"][0]["passport"],
            booking["payments"][0]["proof_image"],
            booking["payment_proof_image"],
        ):
            query = parse_qs(urlparse(link).query)
            self.assertTrue(link.startswith("https://goholiday.s3."), link)
            self.assertEqual(query["X-Amz-Expires"], ["3600"])
            self.assertIn("X-Amz-Signature", query)
        self.assertEqual(len(self.keys()), 2)
        self.assertFalse(any(self.is_public(key) for key in self.keys()))
        # The payment proof was converted and its original removed.
        self.assertTrue(Payment.objects.get().proof_image.name.endswith(".webp"))

        cancel_booking(Booking.objects.get())
        self.assertFalse([key for key in self.keys() if key.startswith("passports/")])

    def test_tour_image_is_public_and_converted(self):
        TourImage.objects.create(package=self.tour, image=image_file())
        (key,) = self.keys()
        self.assertTrue(key.endswith(".webp"))
        self.assertTrue(self.is_public(key))
        head = self.s3.head_object(Bucket="goholiday", Key=key)
        self.assertEqual(head["ContentType"], "image/webp")
        self.assertIn("max-age", head["CacheControl"])
        images = self.api.get("/api/v1/tours/").data[0]
        self.assertIn(PUBLIC_BASE + key, str(images))

    def test_same_name_does_not_replace_a_file(self):
        first = default_storage.save("itinerary/attachments/hotel.pdf", ContentFile(b"a"))
        second = default_storage.save("itinerary/attachments/hotel.pdf", ContentFile(b"b"))
        self.assertNotEqual(first, second)

    @override_settings(ROOT_URLCONF=__name__)
    def test_old_links_redirect_except_private_ones(self):
        response = self.client.get("/media/media/richtext/a b.png")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], PUBLIC_BASE + "media/richtext/a%20b.png")
        for prefix in PRIVATE_PREFIXES:
            self.assertEqual(self.client.get(f"/media/{prefix}a.png").status_code, 404)

    # ---------------------------------------------------------- copy command

    def write(self, name, content=b"data"):
        target = Path(MEDIA_ROOT, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def copy(self, **options):
        out, err = StringIO(), StringIO()
        call_command("copy_media_to_spaces", stdout=out, stderr=err, **options)
        return out.getvalue(), err.getvalue()

    def test_copy_keeps_names_and_access_and_can_be_repeated(self):
        names = {"tours/gallery/a.webp", "passports/old name.jpg", "payments/proof/p.png", "media/richtext/r.png"}
        for name in names:
            self.write(name, name.encode())
        self.write("tours/.DS_Store")
        SeatSlot.objects.filter(pk=self.date.seat_slots.first().pk).update(passport="passports/lost.jpg")

        self.assertIn("To copy: 4.", self.copy(dry_run=True)[0])
        self.assertEqual(self.keys(), set())

        with override_settings(MEDIA_STORAGE="local"):  # before the switch
            out, err = self.copy()
        self.assertIn("Copied: 4. Already on Spaces: 0. Failed: 0. In the database but not on Spaces: 1.", out)
        self.assertIn("MISSING passports/lost.jpg", err)
        self.assertEqual(self.keys(), names)
        self.assertEqual(
            {key for key in names if self.is_public(key)}, {"tours/gallery/a.webp", "media/richtext/r.png"}
        )
        body = self.s3.get_object(Bucket="goholiday", Key="passports/old name.jpg")["Body"].read()
        self.assertEqual(body, b"passports/old name.jpg")

        self.write("tours/gallery/new.webp")
        self.assertIn("Copied: 1. Already on Spaces: 4.", self.copy()[0])
        self.assertTrue(all(Path(MEDIA_ROOT, name).exists() for name in names))
