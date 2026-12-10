"""ADR-0005, ADR-0007: Messages belong to one Shop. One Shop never sees another's Messages, and a
Message never names, links to or is sent for another Shop.

``shop`` is Shop A (Kiezschnitt Fixture) and the current Shop; ``other_shop`` is Shop B
(Fadenlicht Fixture), identical in Barbers and Services.
"""

import pytest

from barber.booking.availability import WrongShop
from barber.clients.tests.support import (
    NOW,
    PHONE,
    appointment_via_link,
    at,
    av,
    make_client,
    messages,
    nm,
    on,
    start_verification,
)
from barber.tenancy.context import CrossShopAccess, shop_context

START = at("10:00")


def book_in(world, client):
    with shop_context(world.shop):
        return av.book_online(world.skin_fade, START, world.ali, now=NOW, client=client)


def test_this_shop_sees_only_its_own_messages(shop, other_shop, committed):
    mine = make_client(shop.shop)
    theirs = make_client(other_shop.shop)
    with committed():
        book_in(shop, mine)
    with committed():
        book_in(other_shop, theirs)

    seen = list(nm.Message.objects.all())

    assert [m.client_id for m in seen] == [mine.pk]


def test_the_same_phone_at_two_shops_gets_each_shops_own_confirmation(shop, other_shop, committed):
    mine = make_client(shop.shop, phone=PHONE)
    theirs = make_client(other_shop.shop, phone=PHONE)
    with committed():
        book_in(shop, mine)
    with committed():
        book_in(other_shop, theirs)

    in_a = messages(shop.shop)
    in_b = messages(other_shop.shop)
    assert [m.client_id for m in in_a] == [mine.pk]
    assert [m.client_id for m in in_b] == [theirs.pk]


def test_a_confirmation_names_its_own_shop_and_never_the_other(shop, other_shop, committed):
    with committed():
        book_in(shop, make_client(shop.shop))
    with committed():
        book_in(other_shop, make_client(other_shop.shop))

    body_a = messages(shop.shop)[0].body
    body_b = messages(other_shop.shop)[0].body
    assert shop.shop.name in body_a
    assert other_shop.shop.name not in body_a
    assert other_shop.shop.name in body_b
    assert shop.shop.name not in body_b


def test_a_manage_link_in_a_message_opens_only_at_the_shop_that_sent_it(
    shop, other_shop, committed
):
    with committed():
        appointment = book_in(shop, make_client(shop.shop))
    message = messages(shop.shop)[0]

    assert appointment_via_link(message, now=NOW) == appointment
    with shop_context(other_shop.shop):
        assert appointment_via_link(message, now=NOW) is None


def test_verification_messages_of_one_shop_are_not_visible_at_the_other(shop, other_shop):
    start_verification()

    assert len(messages(shop.shop, "VERIFICATION")) == 1
    assert messages(other_shop.shop) == []


def test_a_message_cannot_be_stored_for_another_shops_client(shop, other_shop):
    theirs = make_client(other_shop.shop)

    with pytest.raises(CrossShopAccess):
        nm.Message.objects.create(client=theirs, to=PHONE, body="Hello")


def test_a_message_cannot_be_stored_for_another_shops_appointment(shop, other_shop):
    theirs = book_in(other_shop, make_client(other_shop.shop))

    with pytest.raises(CrossShopAccess):
        nm.Message.objects.create(appointment=theirs, to=PHONE, body="Hello")


def test_the_notification_hooks_refuse_another_shops_appointment(shop, other_shop):
    theirs = book_in(other_shop, make_client(other_shop.shop))

    with pytest.raises((CrossShopAccess, WrongShop)):
        on.on_booked(theirs, now=NOW)

    assert messages(other_shop.shop) == []
    assert messages(shop.shop) == []
