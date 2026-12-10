"""Spec section 5: the Messages about an Appointment. A Confirmation when it is made, a Change when
it is rescheduled and a Cancellation when it is cancelled, by either side, to the Client's chosen
channel, in the language the Client used, with the Shop, Service, Barber, local date and time and
the Manage Link.

Now is Monday 2027-03-01 08:00 Berlin. Appointments are Ali's Skin fade on Monday 2027-03-08 at
10:00 unless a test says otherwise. Messages go out after commit, hence ``committed()``.
"""

import datetime

import pytest
from django.utils import translation

from barber.booking.tests.helpers import MON
from barber.clients.tests.support import (
    NOW,
    PHONE,
    appointment_via_link,
    at,
    av,
    cl,
    link_tokens,
    make_client,
    mentions_date,
    messages,
    nm,
    on,
    only_message,
)

SUMMER_MONDAY = datetime.date(2027, 3, 29)  # after the switch to summer time on 2027-03-28


def book(shop, client, *, start=None, service=None, barber=None, now=NOW):
    return av.book_online(
        service or shop.skin_fade, start or at("10:00"), barber or shop.ali, now=now, client=client
    )


# --- Confirmation -------------------------------------------------------------------------------


def test_an_online_booking_sends_a_confirmation_by_sms_to_a_client_who_chose_sms(shop, committed):
    client = make_client(shop.shop, channel="SMS")

    with committed():
        appointment = book(shop, client)

    message = only_message(shop.shop)
    assert message.kind == nm.Message.Kind.CONFIRMATION
    assert message.channel == cl.Client.Channel.SMS
    assert message.to == PHONE
    assert message.client == client
    assert message.appointment == appointment
    assert message.status == nm.Message.Status.SENT


def test_an_online_booking_sends_a_confirmation_by_email_to_a_client_who_chose_email(
    shop, committed
):
    client = make_client(shop.shop, channel="EMAIL", email="kai@example.org")

    with committed():
        book(shop, client)

    message = only_message(shop.shop, "CONFIRMATION")
    assert message.channel == cl.Client.Channel.EMAIL
    assert message.to == "kai@example.org"
    assert message.subject


def test_a_staff_entry_for_a_client_sends_a_confirmation(shop, committed):
    client = make_client(shop.shop)

    with committed():
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client)

    assert only_message(shop.shop).kind == nm.Message.Kind.CONFIRMATION


def test_a_staff_entry_without_a_client_sends_nothing(shop, committed):
    with committed():
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    assert messages(shop.shop) == []


def test_no_confirmation_is_sent_when_the_slot_was_taken(shop, committed):
    client = make_client(shop.shop)
    with committed():
        book(shop, client)

    with pytest.raises(av.SlotTaken), committed():
        book(shop, make_client(shop.shop, phone="+4915187654321"))

    assert len(messages(shop.shop, "CONFIRMATION")) == 1


def test_the_confirmation_names_the_shop_the_service_the_barber_and_the_time(shop, committed):
    client = make_client(shop.shop, language="en")

    with committed():
        book(shop, client)

    body = only_message(shop.shop).body
    assert shop.shop.name in body
    assert "Skin fade" in body
    assert "Ali" in body
    assert "10:00" in body
    assert mentions_date(body, MON)


def test_the_confirmation_carries_a_manage_link_that_opens_the_appointment(shop, committed):
    client = make_client(shop.shop)

    with committed():
        appointment = book(shop, client)

    message = only_message(shop.shop)
    assert appointment_via_link(message, now=NOW) == appointment


def test_the_manage_link_in_a_confirmation_is_not_the_link_of_another_appointment(shop, committed):
    client = make_client(shop.shop)
    with committed():
        first = book(shop, client, start=at("10:00"))
        second = book(shop, client, start=at("11:00"))

    by_appointment = {m.appointment_id: m for m in messages(shop.shop)}
    assert appointment_via_link(by_appointment[first.pk], now=NOW) == first
    assert appointment_via_link(by_appointment[second.pk], now=NOW) == second


# --- Language -----------------------------------------------------------------------------------


def test_a_german_client_gets_a_german_confirmation(shop, committed):
    client = make_client(shop.shop, language="de")

    with committed():
        book(shop, client, service=shop.beard_trim, barber=shop.ben)

    message = only_message(shop.shop)
    assert message.language == "de"
    assert "Bartpflege" in message.body
    assert "Beard trim" not in message.body


def test_an_english_client_gets_an_english_confirmation(shop, committed):
    client = make_client(shop.shop, language="en")

    with committed():
        book(shop, client, service=shop.beard_trim, barber=shop.ben)

    message = only_message(shop.shop)
    assert message.language == "en"
    assert "Beard trim" in message.body
    assert "Bartpflege" not in message.body


def test_the_language_of_the_client_wins_over_the_language_of_the_request(shop, committed):
    client = make_client(shop.shop, language="de")

    with translation.override("en"), committed():
        book(shop, client, service=shop.beard_trim, barber=shop.ben)

    message = only_message(shop.shop)
    assert message.language == "de"
    assert "Bartpflege" in message.body


def test_the_german_and_the_english_message_are_different_texts(shop, committed):
    german = make_client(shop.shop, language="de", phone="+4915100000001")
    english = make_client(shop.shop, language="en", phone="+4915100000002")

    with committed():
        book(shop, german, start=at("10:00"))
        book(shop, english, start=at("11:00"))

    by_language = {m.language: m.body for m in messages(shop.shop)}
    assert by_language["de"] != by_language["en"]


# --- Local time ---------------------------------------------------------------------------------


def test_the_message_gives_the_local_time_in_winter(shop, committed):
    client = make_client(shop.shop)  # 10:00 CET is 09:00 UTC

    with committed():
        book(shop, client, start=at("10:00"))

    body = only_message(shop.shop).body
    assert "10:00" in body
    assert "09:00" not in body


def test_the_message_gives_the_local_time_in_summer(shop, committed):
    client = make_client(shop.shop)  # 10:00 CEST is 08:00 UTC

    with committed():
        book(shop, client, start=at("10:00", SUMMER_MONDAY))

    message = only_message(shop.shop)
    assert "10:00" in message.body
    assert "08:00" not in message.body
    assert mentions_date(message.body, SUMMER_MONDAY)


# --- Change -------------------------------------------------------------------------------------


@pytest.mark.parametrize("by_staff", [False, True], ids=["by_client", "by_staff"])
def test_rescheduling_sends_a_change_message_with_the_new_time(shop, committed, by_staff):
    client = make_client(shop.shop)
    with committed():
        appointment = book(shop, client)

    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=by_staff, now=NOW)

    message = only_message(shop.shop, "CHANGE")
    assert message.client == client
    assert message.appointment == appointment
    assert "11:30" in message.body


def test_the_change_message_has_a_manage_link_that_still_opens_the_appointment(shop, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = book(shop, client)
    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=False, now=NOW)

    assert appointment_via_link(only_message(shop.shop, "CHANGE"), now=NOW) == appointment


def test_every_message_about_an_appointment_gets_a_fresh_manage_link(shop, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = book(shop, client)
    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=False, now=NOW)

    confirmation = only_message(shop.shop, "CONFIRMATION")
    change = only_message(shop.shop, "CHANGE")
    first, second = link_tokens(confirmation), link_tokens(change)
    assert first, "the Confirmation has no link"
    assert second, "the Change message has no link"
    assert not set(first) & set(second)


def test_the_change_goes_to_the_clients_current_channel(shop, committed):
    client = make_client(shop.shop, channel="SMS", email="kai@example.org")
    with committed():
        appointment = book(shop, client)
    client.channel = cl.Client.Channel.EMAIL
    client.save()

    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=True, now=NOW)

    change = only_message(shop.shop, "CHANGE")
    assert (change.channel, change.to) == (cl.Client.Channel.EMAIL, "kai@example.org")


def test_no_change_message_is_sent_when_the_reschedule_is_refused(shop, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = book(shop, client)

    with pytest.raises(av.SlotTaken), committed():
        av.reschedule(appointment, at("08:00"), by_staff=False, now=NOW)  # before opening

    assert messages(shop.shop, "CHANGE") == []


def test_rescheduling_a_staff_entry_without_a_client_sends_nothing(shop, committed):
    appointment = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW).appointment

    with committed():
        av.reschedule(appointment, at("11:00"), by_staff=True, now=NOW)

    assert messages(shop.shop) == []


# --- Cancellation -------------------------------------------------------------------------------


@pytest.mark.parametrize("by_staff", [False, True], ids=["by_client", "by_staff"])
def test_cancelling_sends_a_cancellation_message(shop, committed, by_staff):
    client = make_client(shop.shop)
    with committed():
        appointment = book(shop, client)

    with committed():
        av.cancel(appointment, by_staff=by_staff, now=NOW)

    message = only_message(shop.shop, "CANCELLATION")
    assert message.client == client
    assert message.appointment == appointment
    assert "10:00" in message.body
    assert "Skin fade" in message.body or "Skin Fade" in message.body


def test_a_cancellation_refused_after_the_cutoff_sends_nothing(shop, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = book(shop, client)
    too_late = at("10:00") - datetime.timedelta(hours=24) + datetime.timedelta(minutes=1)

    with pytest.raises(av.CutoffPassed), committed():
        av.cancel(appointment, by_staff=False, now=too_late)

    assert messages(shop.shop, "CANCELLATION") == []


def test_cancelling_a_staff_entry_without_a_client_sends_nothing(shop, committed):
    appointment = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW).appointment

    with committed():
        av.cancel(appointment, by_staff=True, now=NOW)

    assert messages(shop.shop) == []


# --- The notification functions on their own ----------------------------------------------------


def test_the_notification_hooks_send_nothing_for_an_appointment_without_a_client(shop):
    appointment = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW).appointment

    on.on_booked(appointment, now=NOW)
    on.on_rescheduled(appointment, now=NOW)
    on.on_cancelled(appointment, now=NOW)

    assert messages(shop.shop) == []


def test_the_booked_hook_sends_one_confirmation_to_the_appointments_client(shop):
    client = make_client(shop.shop)
    appointment = av.book_by_staff(
        shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client
    ).appointment
    messages_before = len(messages(shop.shop))

    on.on_booked(appointment, now=NOW)

    assert len(messages(shop.shop)) == messages_before + 1
    assert messages(shop.shop)[-1].kind == nm.Message.Kind.CONFIRMATION
