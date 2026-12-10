"""Checks that production settings must pass."""

from django.core.exceptions import ImproperlyConfigured

RECORDING_BACKEND = "barber.notifications.backends.RecordingBackend"
CONSOLE_BACKEND = "barber.notifications.backends.ConsoleBackend"


def require_real_backend(value):
    """Refuse the development backends, which send nothing, so Clients would never be reached."""
    if value in (RECORDING_BACKEND, CONSOLE_BACKEND):
        raise ImproperlyConfigured(
            "NOTIFICATION_BACKEND is the RecordingBackend, which sends nothing. "
            "Set it to a real notification backend in production."
        )
