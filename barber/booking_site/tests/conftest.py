"""Fixtures for the online booking page tests (docs/specs/online-booking.md).

Shop A (``world``) is a Booking Plan Shop at kiezschnitt.localhost; Shop B (``other_world``) is an
identical Booking Plan Shop at fadenlicht.localhost. The clock is fixed at Monday 2027-03-01 08:00
Berlin and tests move it with ``clock.set(...)``. Requests go through the Django test client with
the Shop's HTTP_HOST, so the tenancy middleware resolves the Shop as in production.
"""

import importlib
import sys
import types

import pytest
from django.core.cache import cache
from django.test import Client

# Re-exported fixtures: the two fixture Shops with domains, the recording backend, ``committed``.
from barber.clients.tests.conftest import (  # noqa: F401
    capture_sent,
    committed,
    other_shop,
    shop,
)

from .support import NOW


class FakeClock:
    def __init__(self):
        self.moment = NOW

    def set(self, moment):
        self.moment = moment

    def __call__(self):
        return self.moment


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Views read the time from ``barber.booking.clock.now`` (never timezone.now directly)."""
    fake = FakeClock()
    try:
        module = importlib.import_module("barber.booking.clock")
    except ModuleNotFoundError:
        # Not built yet: stand in for it, so the tests fail on what is missing (the pages)
        # rather than all erroring on this fixture.
        module = types.ModuleType("barber.booking.clock")
        monkeypatch.setitem(sys.modules, "barber.booking.clock", module)
    monkeypatch.setattr(module, "now", fake, raising=False)
    return fake


@pytest.fixture(autouse=True)
def fresh_cache():
    """The per-IP counters live in the cache; every test starts with none."""
    cache.clear()
    yield
    cache.clear()


def _booking_plan(world):
    from barber.shops.models import Shop

    world.shop.plan = Shop.Plan.BOOKING
    world.shop.save()
    return world


@pytest.fixture
def world(shop):  # noqa: F811
    """Shop A on the Booking Plan (Ali, Ben, Skin fade, Beard trim, staff-entry-only Colour)."""
    return _booking_plan(shop)


@pytest.fixture
def other_world(other_shop):  # noqa: F811
    """Shop B on the Booking Plan."""
    return _booking_plan(other_shop)


@pytest.fixture
def web():
    return Client()
