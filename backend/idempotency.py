"""
Safe retries for requests that create something.

The client sends the same `Idempotency-Key` header with every attempt at one
action. The key is saved on the created record, and a unique constraint per
owner lets the database accept it only once. A repeated request returns the
record that already exists instead of creating a second one.

The header is optional: without it a request behaves as before.
"""
from django.db import models
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

MAX_KEY_LENGTH = 64


class IdempotencyKeyField(models.CharField):
    """Nullable key column. NULLs never conflict in a unique constraint."""

    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", MAX_KEY_LENGTH)
        kwargs.setdefault("null", True)
        kwargs.setdefault("blank", True)
        kwargs.setdefault("editable", False)
        super().__init__(**kwargs)


def get_idempotency_key(request):
    key = request.headers.get("Idempotency-Key", "").strip()
    if len(key) > MAX_KEY_LENGTH:
        raise ValidationError(
            {"detail": f"Idempotency-Key maksimal {MAX_KEY_LENGTH} karakter."}
        )
    return key or None


def create_once(request, queryset, create):
    """
    Call `create()` unless `queryset` (the owner's records) already holds one
    with this request's key. Returns `(record, created)`.

    The lookup runs before `create()`, so validation cannot reject a retry
    because of what the first attempt did (seats now taken, promo used up).
    """
    key = get_idempotency_key(request)
    if key is None:
        return create(), True

    existing = queryset.filter(idempotency_key=key).first()
    if existing is not None:
        return existing, False
    try:
        return create(), True
    except Exception:
        # An identical request may have finished while this one was running.
        # Depending on timing that shows up as an IntegrityError or as a
        # validation error, so check for its record whatever the error was.
        existing = queryset.filter(idempotency_key=key).first()
        if existing is None:
            raise
        return existing, False


class IdempotentCreateMixin:
    """
    `create()` for viewsets whose get_queryset() returns the user's own
    records. perform_create() must save `idempotency_key`.
    """

    def create(self, request, *args, **kwargs):
        def create():
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            self.perform_create(serializer)
            return serializer.instance

        record, created = create_once(request, self.get_queryset(), create)
        return Response(
            self.get_serializer(record).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
