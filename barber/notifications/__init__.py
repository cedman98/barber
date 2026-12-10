"""Messages to Clients. The functions below import lazily, because this package is imported
while Django is still loading apps (before any model may be imported)."""


def send(kind, **kwargs):
    """Render, store and deliver a Message (see ``barber.notifications.sending.send``)."""
    from .sending import send as _send

    return _send(kind, **kwargs)


def retry_failed(*, now):
    """Retry FAILED Messages (see ``barber.notifications.sending.retry_failed``)."""
    from .sending import retry_failed as _retry_failed

    return _retry_failed(now=now)
