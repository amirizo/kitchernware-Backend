"""
Cached product lists (the POS and the Products page load these the most).

Each shop has a "version" stamp. Every cached list is stored under the shop's current stamp, so
changing anything a list shows (a product, its stock, a photo, an offer, a category) just gives
the shop a new stamp: old entries are never read again and expire on their own. The short
expiry also covers what changes with time alone, such as an offer starting or ending.

Uses Django's cache: Redis when REDIS_CACHE_URL is set, otherwise memory (see settings).
"""
import time
import uuid

from django.core.cache import cache

# How long a cached list may be served, at most, in seconds
LIST_TTL = 120
# The stamp lives longer than any list stored under it
VERSION_TTL = 24 * 60 * 60


def _version_key(vendor_id):
    return f'products:version:{vendor_id}'


def list_version(vendor_id):
    """The shop's current stamp, created if it has none yet."""
    key = _version_key(vendor_id)
    version = cache.get(key)
    if version is None:
        version = f'{time.time_ns()}'
        # add() keeps a stamp another request set in the meantime
        if not cache.add(key, version, VERSION_TTL):
            version = cache.get(key) or version
    return version


def invalidate(vendor_id):
    """Something a product list shows changed: stop serving this shop's cached lists."""
    if vendor_id:
        cache.set(_version_key(vendor_id), uuid.uuid4().hex, VERSION_TTL)


def list_key(vendor_id, request):
    """One entry per shop, stamp, role, host and exact query (page, filters, search, ordering)."""
    query = '&'.join(f'{k}={v}' for k, v in sorted(request.query_params.lists()))
    role = getattr(request.user, 'role', '')
    # The host is part of the key because the response's next/previous links are absolute
    return f'products:list:{vendor_id}:{list_version(vendor_id)}:{role}:{request.get_host()}:{query}'
