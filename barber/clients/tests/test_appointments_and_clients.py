"""Spec section 2: Appointments and Clients. An online Appointment has a Client; a Staff Entry may
have one or none; Walk-ins never have one. The Client's Appointments survive the Client."""

import pytest

from barber.clients.tests.support import (
    NOW,
    at,
    av,
    booking,
    cl,
    make_client,
    retention,
)
from barber.tenancy.context import CrossShopAccess


def test_an_online_appointment_is_linked_to_the_client_who_booked_it(shop):
    client = make_client(shop.shop)

    appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)

    assert appointment.client == client
    appointment.refresh_from_db()
    assert appointment.client_id == client.pk


def test_an_appointment_remembers_the_language_of_the_client_who_booked_it(shop):
    english = make_client(shop.shop, language="en")

    appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=english)

    assert appointment.language == "en"


def test_a_staff_entry_can_be_made_for_a_client(shop):
    client = make_client(shop.shop)

    result = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client)

    assert result.appointment.client == client


def test_a_staff_entry_can_be_made_without_a_client(shop):
    result = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    assert result.appointment.client is None


def test_booking_without_a_client_still_works_as_before(shop):
    appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW)

    assert appointment.client is None
    assert appointment.status == booking.Appointment.Status.BOOKED


def test_one_client_can_have_many_appointments(shop):
    client = make_client(shop.shop)

    first = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)
    second = av.book_online(shop.skin_fade, at("11:00"), shop.ali, now=NOW, client=client)

    assert first.client == second.client == client
    assert first.pk != second.pk


def test_walk_ins_are_never_linked_to_clients(shop):
    from barber.queue.models import WalkIn

    assert "client" not in {f.name for f in WalkIn._meta.get_fields()}


def test_an_appointment_outlives_its_client_and_keeps_all_its_details(shop):
    client = make_client(shop.shop)
    appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)

    retention.delete_client(client)

    appointment.refresh_from_db()
    assert appointment.client is None
    assert (appointment.starts_at, appointment.barber, appointment.service) == (
        at("10:00"),
        shop.ali,
        shop.skin_fade,
    )
    assert appointment.status == booking.Appointment.Status.BOOKED


def test_deleting_a_client_with_the_orm_also_leaves_their_appointments(shop):
    client = make_client(shop.shop)
    appointment = av.book_by_staff(
        shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client
    ).appointment

    client.delete()

    appointment.refresh_from_db()
    assert appointment.client is None


def test_another_shops_client_cannot_be_put_on_this_shops_appointment(shop, other_shop):
    foreign = make_client(other_shop.shop)

    with pytest.raises((av.WrongShop, CrossShopAccess)):
        av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=foreign)

    assert booking.Appointment.objects.count() == 0


def test_another_shops_client_cannot_be_put_on_a_staff_entry_either(shop, other_shop):
    foreign = make_client(other_shop.shop)

    with pytest.raises((av.WrongShop, CrossShopAccess)):
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=foreign)

    assert booking.Appointment.objects.count() == 0


def test_the_client_model_is_the_one_the_appointment_links_to(shop):
    link = booking.Appointment._meta.get_field("client")

    assert link.related_model is cl.Client
    assert link.null is True
