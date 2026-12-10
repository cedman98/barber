"""Who gets booking pages (spec 1) and tenant isolation (spec 7)."""

import pytest

from barber.booking_site.tests.support import (
    A_HOST,
    B_HOST,
    at,
    booking,
    details_form,
    details_url,
    get,
    messages,
    post,
    text,
    url,
)

TOKEN = "some-token"

BOOKING_URLS = [
    ("booking:services", ()),
    ("booking:barbers", ()),
    ("booking:days", ()),
    ("booking:slots", ()),
    ("booking:details", ()),
    ("booking:verify", ()),
    ("booking:verify_link", (TOKEN,)),
    ("booking:done", ()),
    ("booking:manage", (TOKEN,)),
    ("booking:manage_cancel", (TOKEN,)),
    ("booking:manage_reschedule", (TOKEN,)),
]


def _make_site_plan(world):
    from barber.shops.models import Shop

    world.shop.plan = Shop.Plan.SITE
    world.shop.save()


def test_a_new_shop_is_on_the_site_plan_until_it_is_upgraded(db):
    from barber.shops.models import Shop
    from barber.shops.tests.factories import ShopFactory

    assert ShopFactory().plan == Shop.Plan.SITE


@pytest.mark.parametrize(("name", "args"), BOOKING_URLS)
@pytest.mark.parametrize("lang", ["de", "en"])
def test_a_site_plan_shop_has_no_booking_pages_at_all(world, web, name, args, lang):
    _make_site_plan(world)
    path = url(name, *args, lang=lang, service=world.skin_fade.pk, barber="any")
    assert get(web, path).status_code == 404


@pytest.mark.parametrize("name", ["booking:details", "booking:verify"])
def test_a_site_plan_shop_refuses_posts_to_booking_pages_and_books_nothing(
    world, web, committed, name
):
    _make_site_plan(world)
    path = url(name, service=world.skin_fade.pk, barber=world.ali.pk, start="2027-03-08T09:00:00Z")
    with committed():
        response = post(web, path, details_form() | {"code": "123456"})
    assert response.status_code == 404
    assert booking.Appointment.objects.count() == 0
    assert messages(world.shop) == []


@pytest.mark.parametrize("design", ["kiezschnitt", "fadenlicht", "placeholder"])
def test_the_site_shows_a_book_button_only_for_a_booking_plan_shop(world, web, design):
    world.shop.design = design
    world.shop.save()
    assert url("booking:services") in text(get(web, "/"))
    assert url("booking:services", lang="en") in text(get(web, "/en/"))

    _make_site_plan(world)
    assert url("booking:services") not in text(get(web, "/"))
    assert url("booking:services", lang="en") not in text(get(web, "/en/"))


def test_one_shops_plan_does_not_switch_on_another_shops_booking_pages(world, other_world, web):
    _make_site_plan(other_world)
    assert get(web, url("booking:services"), host=A_HOST).status_code == 200
    assert get(web, url("booking:services"), host=B_HOST).status_code == 404


def test_the_services_list_shows_only_this_shops_services(world, other_world, web):
    body = text(get(web, url("booking:services")))
    assert "Bartpflege" in body
    assert "Fadenlicht" not in body


def test_another_shops_service_id_is_not_found(world, other_world, web):
    path = url("booking:barbers", service=other_world.skin_fade.pk)
    assert get(web, path).status_code == 404


def test_another_shops_service_id_cannot_list_days_or_slots(world, other_world, web):
    days = url("booking:days", service=other_world.skin_fade.pk, barber="any")
    slots = url("booking:slots", service=other_world.skin_fade.pk, barber="any", date="2027-03-08")
    assert get(web, days).status_code == 404
    assert get(web, slots).status_code == 404


def test_another_shops_barber_id_is_not_found(world, other_world, web):
    days = url("booking:days", service=world.skin_fade.pk, barber=other_world.ali.pk)
    slots = url(
        "booking:slots", service=world.skin_fade.pk, barber=other_world.ali.pk, date="2027-03-08"
    )
    assert get(web, days).status_code == 404
    assert get(web, slots).status_code == 404


@pytest.mark.parametrize("which", ["service", "barber"])
def test_details_with_another_shops_service_or_barber_is_refused(world, other_world, web, which):
    service = other_world.skin_fade if which == "service" else world.skin_fade
    barber = other_world.ali if which == "barber" else world.ali
    path = details_url(world, service=service, barber=barber)
    assert get(web, path).status_code in (400, 404)


@pytest.mark.parametrize("which", ["service", "barber"])
def test_posting_another_shops_service_or_barber_never_books_or_sends_anything(
    world, other_world, web, committed, which
):
    from barber.tenancy.context import shop_context

    service = other_world.skin_fade if which == "service" else world.skin_fade
    barber = other_world.ali if which == "barber" else world.ali
    with committed():
        response = post(web, details_url(world, service=service, barber=barber), details_form())
    assert response.status_code in (200, 400, 404)
    assert response.status_code != 302
    assert messages(world.shop) == []
    assert messages(other_world.shop) == []
    assert booking.Appointment.objects.count() == 0
    with shop_context(other_world.shop):
        assert booking.Appointment.objects.count() == 0


def test_another_shops_manage_link_does_not_work_on_this_shop(world, other_world, web):
    from barber.booking.tests.factories import make_appointment
    from barber.booking_site.tests.support import NOW, attach, make_client
    from barber.clients import manage_links
    from barber.tenancy.context import shop_context

    with shop_context(other_world.shop):
        appointment = make_appointment(other_world.ali, other_world.skin_fade, at("10:00"))
        attach(appointment, make_client(other_world.shop))
        token = manage_links.create(appointment, now=NOW)
    assert get(web, url("booking:manage", token), host=A_HOST).status_code == 404
    assert get(web, url("booking:manage", token), host=B_HOST).status_code == 200


def test_a_verified_device_of_one_shop_does_not_skip_verification_at_another(
    world, other_world, web, committed
):
    from barber.booking_site.tests.support import NOW, make_client
    from barber.clients import verification
    from barber.tenancy.context import shop_context

    with shop_context(other_world.shop):
        client = make_client(other_world.shop)
        token = verification.remember_device(client, now=NOW)
    web.cookies["kamm_device"] = token

    with committed():
        response = post(web, details_url(world), details_form(), host=A_HOST)
    assert response.status_code == 302
    assert response["Location"] == url("booking:verify")
    assert booking.Appointment.objects.count() == 0
