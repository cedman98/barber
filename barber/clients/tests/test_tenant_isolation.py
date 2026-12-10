"""Spec section 8, ADR-0005, ADR-0007: nothing about Clients crosses from one Shop to another.

``shop`` is Shop A and the current Shop. ``other_shop`` is Shop B, with identical Barbers and
Services. A Verification, Verified Device or Manage Link from one Shop never works at the other.
"""

import pytest

from barber.booking.availability import WrongShop
from barber.clients.tests.support import (
    MINUTE,
    NOW,
    PHONE,
    PHONE_LOCAL,
    appointment_of,
    cl,
    clients_of,
    code_in,
    make_client,
    manage_links,
    messages,
    only_message,
    redeem_link,
    refusals,
    retention,
    start_verification,
    verification,
)
from barber.tenancy.context import CrossShopAccess, shop_context

CROSS_SHOP = (CrossShopAccess, WrongShop)


def in_shop_b(other_shop, function, *args, **kwargs):
    with shop_context(other_shop.shop):
        return function(*args, **kwargs)


# --- Clients ------------------------------------------------------------------------------------


def test_this_shop_sees_only_its_own_clients(shop, other_shop):
    mine = make_client(shop.shop, name="Mine", phone=PHONE)
    make_client(other_shop.shop, name="Theirs", phone="+4915187654321")

    assert [c.pk for c in cl.Client.objects.all()] == [mine.pk]


def test_another_shops_client_cannot_be_looked_up_by_phone(shop, other_shop):
    make_client(other_shop.shop, phone=PHONE)

    assert cl.Client.objects.filter(phone=PHONE).count() == 0


def test_the_same_person_at_two_shops_is_two_clients_with_separate_data(shop, other_shop):
    mine = make_client(shop.shop, name="Kai", phone=PHONE, language="de")
    theirs = make_client(other_shop.shop, name="Kai K.", phone=PHONE, language="en")

    mine.name = "Changed at Shop A"
    mine.save()

    theirs.refresh_from_db()
    assert theirs.name == "Kai K."
    assert mine.pk != theirs.pk


def test_another_shops_client_cannot_be_deleted_from_this_shop(shop, other_shop):
    theirs = make_client(other_shop.shop)

    with pytest.raises(CROSS_SHOP):
        retention.delete_client(theirs)

    assert [c.pk for c in clients_of(other_shop.shop)] == [theirs.pk]


# --- Verification -------------------------------------------------------------------------------


def test_verifying_at_shop_a_creates_a_client_only_at_shop_a(shop, other_shop):
    started = start_verification()
    verification.check_code(started, code_in(only_message(shop.shop, "VERIFICATION")), now=NOW)

    assert len(clients_of(shop.shop)) == 1
    assert clients_of(other_shop.shop) == []


def test_a_verification_started_at_shop_a_cannot_be_completed_at_shop_b(shop, other_shop):
    started = start_verification()
    code = code_in(only_message(shop.shop, "VERIFICATION"))

    with pytest.raises((*refusals(), *CROSS_SHOP)):
        in_shop_b(other_shop, verification.check_code, started, code, now=NOW + MINUTE)

    assert clients_of(other_shop.shop) == []
    assert clients_of(shop.shop) == []


def test_an_emailed_link_from_shop_a_does_not_work_at_shop_b(shop, other_shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    message = only_message(shop.shop, "VERIFICATION")

    with pytest.raises(refusals()):
        in_shop_b(other_shop, redeem_link, message, now=NOW + MINUTE)

    assert clients_of(other_shop.shop) == []


def test_after_that_the_link_still_works_at_the_shop_it_came_from(shop, other_shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    message = only_message(shop.shop, "VERIFICATION")
    with pytest.raises(refusals()):
        in_shop_b(other_shop, redeem_link, message, now=NOW + MINUTE)

    assert redeem_link(message, now=NOW + 2 * MINUTE) is not None


def test_codes_sent_at_one_shop_do_not_use_up_the_hourly_limit_at_another(shop, other_shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    in_shop_b(other_shop, start_verification, now=NOW + 3 * MINUTE)

    assert len(messages(other_shop.shop, "VERIFICATION")) == 1


def test_a_code_started_at_shop_b_does_not_replace_the_one_at_shop_a(shop, other_shop):
    started = start_verification(phone=PHONE_LOCAL)
    code = code_in(only_message(shop.shop, "VERIFICATION"))

    in_shop_b(other_shop, start_verification, phone=PHONE_LOCAL, now=NOW + MINUTE)

    assert verification.check_code(started, code, now=NOW + 2 * MINUTE) is not None


# --- Verified Devices ---------------------------------------------------------------------------


def test_a_device_verified_at_shop_b_is_a_stranger_at_shop_a(shop, other_shop):
    theirs = make_client(other_shop.shop)
    token = in_shop_b(other_shop, verification.remember_device, theirs, now=NOW)

    assert verification.client_for_device(token, now=NOW + MINUTE) is None


def test_the_same_device_token_still_works_at_the_shop_that_issued_it(shop, other_shop):
    theirs = make_client(other_shop.shop)
    token = in_shop_b(other_shop, verification.remember_device, theirs, now=NOW)

    found = in_shop_b(other_shop, verification.client_for_device, token, now=NOW + MINUTE)

    assert found == theirs


def test_a_device_verified_at_shop_a_does_not_identify_the_same_person_at_shop_b(shop, other_shop):
    mine = make_client(shop.shop, phone=PHONE)
    make_client(other_shop.shop, phone=PHONE)
    token = verification.remember_device(mine, now=NOW)

    assert in_shop_b(other_shop, verification.client_for_device, token, now=NOW + MINUTE) is None


def test_a_device_cannot_be_remembered_for_another_shops_client(shop, other_shop):
    theirs = make_client(other_shop.shop)

    with pytest.raises(CROSS_SHOP):
        verification.remember_device(theirs, now=NOW)


# --- Manage Links -------------------------------------------------------------------------------


def test_a_manage_link_of_shop_b_opens_nothing_at_shop_a(shop, other_shop):
    theirs = appointment_of(other_shop, make_client(other_shop.shop))
    token = in_shop_b(other_shop, manage_links.create, theirs, now=NOW)

    assert manage_links.appointment_for(token, now=NOW) is None


def test_a_manage_link_still_opens_its_appointment_at_the_shop_that_issued_it(shop, other_shop):
    theirs = appointment_of(other_shop, make_client(other_shop.shop))
    token = in_shop_b(other_shop, manage_links.create, theirs, now=NOW)

    assert in_shop_b(other_shop, manage_links.appointment_for, token, now=NOW) == theirs


def test_a_manage_link_of_shop_a_opens_nothing_at_shop_b(shop, other_shop):
    mine = appointment_of(shop, make_client(shop.shop))
    token = manage_links.create(mine, now=NOW)

    assert in_shop_b(other_shop, manage_links.appointment_for, token, now=NOW) is None


def test_a_manage_link_cannot_be_made_for_another_shops_appointment(shop, other_shop):
    theirs = appointment_of(other_shop, make_client(other_shop.shop))

    with pytest.raises(CROSS_SHOP):
        manage_links.create(theirs, now=NOW)
