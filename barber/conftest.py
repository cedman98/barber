"""Shared fixtures: two Shops with their own domains, and both kinds of Shop-owned model.

Imports of the Shop models are done inside the fixtures, so tests for other apps (for example
``barber/accounts``) do not depend on this module importing cleanly.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal

import pytest


@pytest.fixture
def shop_a(db):
    from barber.shops.tests.factories import ShopDomainFactory, ShopFactory

    shop = ShopFactory(name="Kiezschnitt", slug="kiezschnitt")
    ShopDomainFactory(shop=shop, domain="kiezschnitt.localhost", is_primary=True)
    return shop


@pytest.fixture
def shop_b(db):
    from barber.shops.tests.factories import ShopDomainFactory, ShopFactory

    shop = ShopFactory(name="Fadenlicht", slug="fadenlicht")
    ShopDomainFactory(shop=shop, domain="fadenlicht.localhost", is_primary=True)
    return shop


@dataclass(frozen=True)
class OwnedCase:
    """One Shop-owned model, with a way to make rows and a harmless change to apply to them."""

    model: type
    factory: type
    valid_kwargs: dict
    change: dict
    changed_field: str


@pytest.fixture(params=["service", "opening_hours"])
def owned(request, db):
    """Runs a test once for Service and once for OpeningHours."""
    from barber.shops.models import OpeningHours, Service
    from barber.shops.tests.factories import (
        OpeningHoursFactory,
        ServiceFactory,
        opening_hours_kwargs,
        service_kwargs,
    )

    if request.param == "service":
        return OwnedCase(
            model=Service,
            factory=ServiceFactory,
            valid_kwargs=service_kwargs(),
            change={"default_price": Decimal("99.00")},
            changed_field="default_price",
        )
    return OwnedCase(
        model=OpeningHours,
        factory=OpeningHoursFactory,
        valid_kwargs=opening_hours_kwargs(),
        change={"closes": datetime.time(23, 0)},
        changed_field="closes",
    )
