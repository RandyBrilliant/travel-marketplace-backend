"""
Copy every uploaded file from the server disk to DigitalOcean Spaces.

Safe to run while the site is live and safe to repeat: files already copied
are skipped, and nothing is ever deleted from the disk. Works before
MEDIA_STORAGE is switched, as long as the SPACES_* settings are filled in.
"""
import os
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db.models import FileField
from django.utils.module_loading import import_string

from backend.spaces import spaces_storages
from backend.storage import is_private


class Command(BaseCommand):
    help = "Copy uploaded files from MEDIA_ROOT to DigitalOcean Spaces (never deletes)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only show what would be copied.")

    def handle(self, *args, dry_run, **options):
        config = spaces_storages(
            **settings.SPACES, link_seconds=settings.PRIVATE_MEDIA_URL_SECONDS
        )
        # Same names as on disk, so the database does not change.
        self.targets = {
            key: import_string(entry["BACKEND"])(**{**entry["OPTIONS"], "file_overwrite": True})
            for key, entry in config.items()
        }

        copied = skipped = 0
        failed = []
        on_disk = set()
        for path, name in self.local_files():
            on_disk.add(name)
            target = self.target(name)
            size = path.stat().st_size
            try:
                if self.remote_size(target, name) == size:
                    skipped += 1
                    continue
                if not dry_run:
                    with path.open("rb") as handle:
                        target.save(name, File(handle))
                    if self.remote_size(target, name) != size:
                        raise OSError("size differs after the upload")
                copied += 1
                self.stdout.write(f"{'would copy' if dry_run else 'copied'} {name}")
            except Exception as error:
                failed.append(name)
                self.stderr.write(f"FAILED {name}: {error}")

        # Every file the database points to must be readable after the switch.
        missing = [
            (label, name)
            for label, name in self.database_files()
            if not (dry_run and name in on_disk)
            and self.remote_size(self.target(name), name) is None
        ]
        for label, name in missing:
            where = "copy failed" if name in on_disk else "not on this disk either"
            self.stderr.write(f"MISSING {name} ({label}, {where})")

        self.stdout.write(
            f"{'To copy' if dry_run else 'Copied'}: {copied}. Already on Spaces: {skipped}. "
            f"Failed: {len(failed)}. In the database but not on Spaces: {len(missing)}."
        )
        if failed:
            raise CommandError("Some files were not copied. Fix the cause and run this again.")

    def target(self, name):
        return self.targets["private" if is_private(name) else "default"]

    @staticmethod
    def remote_size(target, name):
        return target.size(name) if target.exists(name) else None

    @staticmethod
    def local_files():
        root = Path(settings.MEDIA_ROOT)
        for folder, _, filenames in os.walk(root):
            for filename in sorted(filenames):
                if not filename.startswith("."):
                    path = Path(folder, filename)
                    yield path, path.relative_to(root).as_posix()

    @staticmethod
    def database_files():
        for model in apps.get_models():
            for field in model._meta.concrete_fields:
                if isinstance(field, FileField):
                    values = model._base_manager.exclude(**{field.name: ""}).exclude(
                        **{f"{field.name}__isnull": True}
                    )
                    for name in values.values_list(field.name, flat=True).iterator():
                        yield model.__name__, name
