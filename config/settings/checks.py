"""Checks that production settings must pass."""

from django.core.exceptions import ImproperlyConfigured

RECORDING_BACKEND = "barber.notifications.backends.RecordingBackend"


def require_real_backend(value):
    """Refuse the recording backend, which sends nothing, so Clients would never be reached."""
    if value == RECORDING_BACKEND:
        raise ImproperlyConfigured(
            "NOTIFICATION_BACKEND is the RecordingBackend, which sends nothing. "
            "Set it to a real notification backend in production."
        )
