"""M4 spec 13: the seed_demo command."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from barber.booking.models import Absence, Appointment, Closure
from barber.clients.models import Client, ClientNote
from barber.counter.models import CounterLogin
from barber.queue.models import WalkIn
from barber.shops.models import Barber, OpeningHours, Service, Shop, ShopDomain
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


def demo_counts():
    """What the Booking Plan demo Shop holds, which re-running must leave unchanged."""
    with shop_context(Shop.objects.get(slug="kiezschnitt")):
        return {
            "appointments": Appointment.objects.count(),
            "clients": Client.objects.count(),
            "notes": ClientNote.objects.count(),
            "walk_ins": WalkIn.objects.count(),
            "barbers": Barber.objects.count(),
            "closures": Closure.objects.count(),
            "absences": Absence.objects.count(),
            "counter_logins": CounterLogin.objects.count(),
        }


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


def test_seed_is_idempotent_for_the_booking_demo(db, settings):
    """Re-running replaces the demo Appointments, Walk-ins and Clients instead of adding more."""
    settings.DEBUG = True
    seed()
    first = demo_counts()
    seed()
    assert demo_counts() == first
    assert first["clients"] == first["notes"] == 8
    assert first["walk_ins"] == 3
    assert first["appointments"] > 0


def test_kiezschnitt_is_a_booking_plan_shop_and_fadenlicht_a_site_plan_shop(db, settings):
    settings.DEBUG = True
    seed()
    kiezschnitt = Shop.objects.get(slug="kiezschnitt")
    assert kiezschnitt.plan == Shop.Plan.BOOKING
    assert Shop.objects.get(slug="fadenlicht").plan == Shop.Plan.SITE
    with shop_context(kiezschnitt):
        assert [b.name for b in Barber.objects.all()] == ["Ali", "Ben", "Cem"]
        assert CounterLogin.objects.get().check_password("kiezschnitt-demo")
        assert Service.objects.get(name_de="Färben").staff_entry_only
        assert Closure.objects.count() == 1
        assert Absence.objects.get().barber.name == "Cem"


def test_seeded_booking_and_counter_pages_render(client, db, settings):
    """The booking start page is public; the Counter Screen opens after logging in."""
    from barber.booking_site.tests.support import url as reverse

    settings.DEBUG = True
    seed()
    host = "kiezschnitt.localhost"
    assert get(client, host, reverse("booking:services")).status_code == 200
    login = reverse("counter:login")
    assert get(client, host, login).status_code == 200
    response = client.post(login, {"password": "kiezschnitt-demo"}, HTTP_HOST=host)
    assert response.status_code == 302
    assert get(client, host, reverse("counter:today")).status_code == 200
    assert get(client, host, reverse("counter:queue")).status_code == 200
    assert get(client, host, reverse("counter:clients")).status_code == 200


def test_seed_refuses_without_debug(db, settings):
    """Spec 13: with DEBUG False it raises CommandError and writes nothing."""
    settings.DEBUG = False
    with pytest.raises(CommandError):
        seed()
    assert Shop.objects.count() == 0
    assert ShopDomain.objects.count() == 0
