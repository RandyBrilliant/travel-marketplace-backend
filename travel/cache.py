"""Cache helpers for the public tour list."""
from django.core.cache import cache
from django.db import transaction

# PublicTourPackageListView stores one entry per viewer and query string.
TOUR_LIST_CACHE_PREFIX = "tours_list_"


def clear_tour_list_cache_after_commit():
    """
    Drop every cached tour list once the current transaction has committed, so
    a list rebuilt in between cannot store the old data again.

    If Redis is unavailable the error is logged and the entries simply expire
    through their TTL.
    """
    transaction.on_commit(_clear_tour_list_cache, robust=True)


def _clear_tour_list_cache():
    cache.delete_pattern(f"{TOUR_LIST_CACHE_PREFIX}*")
