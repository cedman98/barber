"""Hashing and checking of the secrets Clients hold: codes, link tokens and device tokens.

Only a keyed hash (HMAC-SHA256 with the project's SECRET_KEY) is stored. Each kind of secret has
its own purpose string, so a value of one kind never matches another.
"""

import datetime
import hashlib
import hmac
import secrets

from django.conf import settings
from django.utils import timezone


def hash_secret(purpose, value):
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def same(first, second):
    """Compare two hashes in constant time."""
    return hmac.compare_digest(first.encode(), second.encode())


def new_token():
    return secrets.token_urlsafe(32)


def new_code():
    return f"{secrets.randbelow(10**6):06d}"


def aware_utc(moment):
    """A moment in UTC. A naive datetime is no moment at all, so it is refused."""
    if timezone.is_naive(moment):
        raise ValueError("A naive datetime is not a moment; pass an aware datetime.")
    return moment.astimezone(datetime.UTC)
