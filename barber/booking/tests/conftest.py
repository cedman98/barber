"""Fixtures for the booking tests: the spec's fixture Shop, with its context already entered."""

import pytest

from barber.booking.tests.factories import make_dst_shop, make_fixture_shop
from barber.tenancy.context import shop_context


@pytest.fixture
def shop(db):
    """Shop A: the fixture Shop of the spec (section 10). The test runs inside its context."""
    world = make_fixture_shop()
    with shop_context(world.shop):
        yield world


@pytest.fixture
def other_shop(shop):
    """Shop B: an identical Shop with its own Barbers, Services and Rota. Not the current Shop."""
    return make_fixture_shop(name="Fadenlicht Fixture", slug="other-fixture-shop")


@pytest.fixture
def dst_shop(db):
    """The daylight-saving fixture Shop (examples 26 and 27), with its context entered."""
    world = make_dst_shop()
    with shop_context(world.shop):
        yield world
