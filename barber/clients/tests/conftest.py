"""Fixtures for the Clients and Messages tests: the booking fixture Shops, each with a domain.

``shop`` is Shop A, the current Shop. ``other_shop`` is Shop B, an identical Shop that is not.
"""

from contextlib import contextmanager

import pytest

from barber.booking.tests.factories import make_fixture_shop
from barber.shops.tests.factories import ShopDomainFactory
from barber.tenancy.context import shop_context


@pytest.fixture(autouse=True)
def capture_sent(monkeypatch):
    """Note what the recording backend is handed (the real, unblanked text of every Message)."""
    from barber.notifications import backends as real
    from barber.notifications.tests import backends as recorder

    recorder.SENT.clear()
    monkeypatch.setattr(real.RecordingBackend, "send", recorder.recording_send)
    yield recorder.SENT
    recorder.SENT.clear()


@pytest.fixture
def shop(db):
    world = make_fixture_shop()
    ShopDomainFactory(shop=world.shop, domain="kiezschnitt.localhost", is_primary=True)
    with shop_context(world.shop):
        yield world


@pytest.fixture
def other_shop(shop):
    world = make_fixture_shop(name="Fadenlicht Fixture", slug="other-fixture-shop")
    ShopDomainFactory(shop=world.shop, domain="fadenlicht.localhost", is_primary=True)
    return world


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    """``with committed(): ...`` runs the code and then the after-commit work it queued.

    Tests run inside a transaction that is never committed, so Messages sent "after commit"
    would otherwise never go out.
    """

    @contextmanager
    def run():
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            yield callbacks

    return run
