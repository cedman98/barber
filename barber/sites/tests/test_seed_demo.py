"""M4 spec 13: the seed_demo command."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from barber.shops.models import OpeningHours, Service, Shop, ShopDomain
from barber.sites.tests.conftest import get
from barber.tenancy.context import shop_context


def seed():
    call_command("seed_demo", stdout=open("/dev/null", "w"))  # noqa: SIM115


def counts():
    result = {}
    for shop in Shop.objects.order_by("slug"):
        with shop_context(shop):
            result[shop.slug] = (Service.objects.count(), OpeningHours.objects.count())
    return result


def test_seed_is_idempotent(db, settings):
    """Spec 13: running twice leaves the same Shops, Services and Opening Hours."""
    settings.DEBUG = True
    seed()
    first = counts()
    domains = ShopDomain.objects.count()
    seed()
    assert Shop.objects.count() == 2
    assert counts() == first
    assert ShopDomain.objects.count() == domains == 3
    assert set(first) == {"kiezschnitt", "fadenlicht"}
    assert all(services >= 3 and hours > 0 for services, hours in first.values())


def test_seeded_operator_created_once(db, settings):
    """Spec 13: the demo Operator is a superuser and is not duplicated."""
    from django.contrib.auth import get_user_model

    settings.DEBUG = True
    seed()
    seed()
    demo = get_user_model().objects.get(username="demo")
    assert demo.is_superuser and demo.check_password("demo")


def test_seeded_shops_render_in_both_languages(client, db, settings):
    """Spec 13: both Shops render on their domains, in German and English."""
    settings.DEBUG = True
    seed()
    for host, name in (
        ("kiezschnitt.localhost", "Kiezschnitt"),
        ("fadenlicht.localhost", "Fadenlicht"),
    ):
        for path, lang in (("/", "de"), ("/en/", "en")):
            response = get(client, host, path)
            assert response.status_code == 200
            assert name in response.content.decode()
            assert f'<html lang="{lang}">' in response.content.decode()
    assert get(client, "www.kiezschnitt.localhost").status_code == 301


def test_seeded_shops_differ(client, db, settings):
    """Spec 13 and 3: each seeded Shop uses its own design and shows its own Services."""
    settings.DEBUG = True
    seed()
    k = get(client, "kiezschnitt.localhost").content.decode()
    f = get(client, "fadenlicht.localhost").content.decode()
    assert "sites/kiezschnitt/site.css" in k and "sites/fadenlicht/site.css" in f
    assert "Rasur" in k and "Herrenschnitt" not in k
    assert "Herrenschnitt" in f and "Kiezschnitt" not in f


def test_seed_refuses_without_debug(db, settings):
    """Spec 13: with DEBUG False it raises CommandError and writes nothing."""
    settings.DEBUG = False
    with pytest.raises(CommandError):
        seed()
    assert Shop.objects.count() == 0
    assert ShopDomain.objects.count() == 0
