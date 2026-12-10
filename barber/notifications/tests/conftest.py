"""The Clients fixtures (Shops, ``committed``) plus a backend that can be made to fail."""

import pytest

from barber.clients.tests.conftest import (  # noqa: F401
    capture_sent,
    committed,
    other_shop,
    shop,
)

FLAKY = "barber.notifications.tests.backends.FlakyBackend"


@pytest.fixture
def flaky(settings):
    """Make the backend fail ``flaky.failures_left`` times, then work like the recording one."""
    from barber.notifications.tests import backends

    settings.NOTIFICATION_BACKEND = FLAKY
    backend = backends.FlakyBackend
    backend.failures_left = 0
    backend.calls = 0
    yield backend
    backend.failures_left = 0
    backend.calls = 0
