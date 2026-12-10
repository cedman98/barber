"""Fixtures for the Counter Screen page tests (docs/specs/counter.md).

Shop A (``world``, kiezschnitt.localhost) and Shop B (``other_world``, fadenlicht.localhost) are the
Booking Plan fixture Shops of the online booking tests, and so is the fixed clock: views read the
time from ``barber.booking.clock.now`` and tests move it with ``clock.set(...)``.

``counter`` is a browser that has logged in to Shop A's Counter Screen through the real login page.
``monday`` sets the clock to Monday 2027-03-08 08:30 Berlin, the day most tests look at.
"""

import pytest
from django.test import Client

from barber.booking_site.tests.conftest import (  # noqa: F401 - re-exported fixtures
    capture_sent,
    clock,
    committed,
    fresh_cache,
    other_shop,
    other_world,
    shop,
    web,
    world,
)

from .support import A_HOST, B_HOST, PASSWORD, at, post, set_counter_password, url


@pytest.fixture
def monday(clock):  # noqa: F811
    clock.set(at("08:30"))
    return clock


@pytest.fixture
def counter(world, web):  # noqa: F811
    """A browser logged in to Shop A's Counter Screen."""
    set_counter_password(world.shop)
    response = post(web, url("counter:login"), {"password": PASSWORD}, host=A_HOST)
    assert response.status_code == 302, "logging in with the right password must redirect"
    return web


@pytest.fixture
def counter_b(other_world):  # noqa: F811
    """A second browser, logged in to Shop B's Counter Screen."""
    set_counter_password(other_world.shop, "password-of-shop-b")
    browser = Client()
    response = post(browser, url("counter:login"), {"password": "password-of-shop-b"}, host=B_HOST)
    assert response.status_code == 302
    return browser
