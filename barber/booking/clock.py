"""The time the booking pages work from. Views call ``clock.now()`` (never ``timezone.now()``)
so tests can move the clock."""

from django.utils import timezone


def now():
    return timezone.now()
