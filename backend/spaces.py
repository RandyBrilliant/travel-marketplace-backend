"""
DigitalOcean Spaces (S3-compatible) configuration for Django's STORAGES.

Imported by settings.py, so this module must not import Django settings.
"""
from django.core.exceptions import ImproperlyConfigured

BACKEND = "storages.backends.s3.S3Storage"


def spaces_storages(
    *, bucket, region, access_key, secret_key, public_domain="", endpoint_url="", link_seconds=3600
):
    """Return the "default" (public) and "private" entries for STORAGES."""
    required = {
        "SPACES_BUCKET": bucket,
        "SPACES_REGION": region,
        "SPACES_ACCESS_KEY": access_key,
        "SPACES_SECRET_KEY": secret_key,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise ImproperlyConfigured(f"Spaces storage needs these settings: {', '.join(missing)}")

    # Imported here so that local-disk installs do not load the S3 library.
    from boto3.s3.transfer import TransferConfig
    from botocore.config import Config

    common = {
        "bucket_name": bucket,
        "region_name": region,
        "access_key": access_key,
        "secret_key": secret_key,
        "endpoint_url": endpoint_url or f"https://{region}.digitaloceanspaces.com",
        # Never replace an existing file that has the same name.
        "file_overwrite": False,
        # One upload thread keeps memory low on the small server.
        "transfer_config": TransferConfig(use_threads=False),
        "client_config": Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            # Newer S3 libraries add checksums that are specific to AWS.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    }
    return {
        "default": {
            "BACKEND": BACKEND,
            "OPTIONS": {
                **common,
                "default_acl": "public-read",
                "querystring_auth": False,
                "custom_domain": public_domain or f"{bucket}.{region}.digitaloceanspaces.com",
                "object_parameters": {"CacheControl": "public, max-age=604800"},
            },
        },
        "private": {
            "BACKEND": BACKEND,
            "OPTIONS": {
                **common,
                "default_acl": "private",
                "querystring_auth": True,
                "querystring_expire": link_seconds,
                "object_parameters": {"CacheControl": "private, no-store"},
            },
        },
    }
