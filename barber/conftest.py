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


# --- Internal admin (M3) -------------------------------------------------------------------------


class AdminSession:
    """A test client that talks to the admin on the platform domain, as the product does.

    The admin is only routed on ``settings.PLATFORM_DOMAIN``; any other host is a 404 from
    ShopMiddleware. Selecting a Shop goes through the real selector view.
    """

    def __init__(self, client):
        self.client = client

    def get(self, path, **extra):
        return self.client.get(path, **self._with_host(extra))

    def post(self, path, data=None, **extra):
        return self.client.post(path, data or {}, **self._with_host(extra))

    def select(self, shop, **extra):
        """Pick the Shop to edit, the way the Operator does (POST to the selector)."""
        from django.urls import reverse

        return self.post(reverse("admin_select_shop"), {"shop": shop.pk}, **extra)

    @property
    def selected_shop_id(self):
        return self.client.session.get("selected_shop_id")

    @staticmethod
    def _with_host(extra):
        from django.conf import settings

        return {"HTTP_HOST": settings.PLATFORM_DOMAIN} | extra


def _make_operator(username):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_superuser(
        username=username, email=f"{username}@example.com", password="pw-not-used"
    )


@pytest.fixture
def operator(db):
    return _make_operator("operator-one")


@pytest.fixture
def second_operator(db):
    return _make_operator("operator-two")


@pytest.fixture
def non_staff_user(db):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username="not-staff", password="pw-not-used")


@pytest.fixture
def admin_session(client, operator):
    """A logged-in Operator with no Shop selected yet."""
    client.force_login(operator)
    return AdminSession(client)


@pytest.fixture
def second_admin_session(second_operator):
    """A second Operator in a separate browser session."""
    from django.test import Client

    other = Client()
    other.force_login(second_operator)
    return AdminSession(other)
