"""Spec section 3, the last two points: a Client records whether their phone has ever been proven
by an SMS code (``Client.phone_verified``).

Messages about a Staff Entry go to the Client's email only if their phone has been proven by SMS;
otherwise they go by SMS to the phone. Otherwise someone could verify a stranger's new phone with
their own email and receive the Manage Links for Appointments staff later make for that stranger.
Messages about an online Appointment follow the channel of whoever booked it.
"""

import pytest

from barber.clients.tests.support import (
    HOUR,
    NOW,
    PHONE,
    PHONE_LOCAL,
    at,
    av,
    cl,
    code_in,
    link_tokens,
    make_client,
    messages,
    on,
    only_message,
    other_code,
    redeem_link,
    sent_to_backend,
    start_verification,
    verification,
)

ATTACKER_EMAIL = "attacker@example.org"
REAL_EMAIL = "kai.kruse@example.org"


def email_verified_stranger(shop):
    """Someone who verified a phone that is new at the Shop by email, and so became its Client."""
    start_verification(phone=PHONE_LOCAL, name="Mallory", email=ATTACKER_EMAIL, channel="EMAIL")
    return redeem_link(messages(shop.shop, "VERIFICATION")[-1], now=NOW)


def sms_verify(shop, *, email=REAL_EMAIL):
    started = start_verification(phone=PHONE_LOCAL, name="Kai Kruse", email=email, channel="SMS")
    code = code_in(messages(shop.shop, "VERIFICATION")[-1])
    return verification.check_code(started, code, now=NOW)


def staff_book(shop, client, clock="10:00", committed=None):
    with committed():
        return av.book_by_staff(shop.skin_fade, shop.ali, at(clock), now=NOW, client=client)


# --- phone_verified -----------------------------------------------------------------------------


def test_a_new_client_has_not_had_their_phone_proven(shop):
    assert make_client(shop.shop).phone_verified is False


def test_a_client_created_by_an_email_link_has_not_had_their_phone_proven(shop):
    client = email_verified_stranger(shop)

    assert client.channel == cl.Client.Channel.EMAIL
    assert client.phone_verified is False


def test_a_client_created_by_an_sms_code_has_had_their_phone_proven(shop):
    client = sms_verify(shop)

    assert client.phone_verified is True
    client.refresh_from_db()
    assert client.phone_verified is True


def test_a_wrong_sms_code_does_not_prove_the_phone(shop):
    started = start_verification(phone=PHONE_LOCAL, channel="SMS")
    code = code_in(messages(shop.shop, "VERIFICATION")[-1])

    with pytest.raises(verification.WrongCode):
        verification.check_code(started, other_code(code), now=NOW)

    assert cl.Client.objects.count() == 0


def test_an_existing_client_whose_phone_was_never_proven_has_it_proven_by_an_sms_code(shop):
    existing = make_client(shop.shop, phone=PHONE)

    client = sms_verify(shop)

    assert client.pk == existing.pk
    assert client.phone_verified is True


def test_an_email_link_later_does_not_take_back_a_proven_phone(shop):
    client = sms_verify(shop)
    start_verification(phone=PHONE_LOCAL, email=REAL_EMAIL, channel="EMAIL")

    again = redeem_link(messages(shop.shop, "VERIFICATION")[-1], now=NOW)

    assert again.pk == client.pk
    assert again.phone_verified is True


# --- A stranger's phone verified by email: Staff Entry Messages go by SMS -----------------------


def test_confirmation_of_a_staff_entry_for_an_email_verified_phone_goes_by_sms_to_the_phone(
    shop, committed
):
    stranger = email_verified_stranger(shop)

    staff_book(shop, stranger, committed=committed)

    message = only_message(shop.shop, "CONFIRMATION")
    assert (message.channel, message.to) == (cl.Client.Channel.SMS, PHONE)


def test_the_attackers_email_never_receives_the_manage_link_of_a_staff_entry(shop, committed):
    stranger = email_verified_stranger(shop)
    sent_before = len(sent_to_backend())

    staff_book(shop, stranger, committed=committed)

    handed_over = sent_to_backend()[sent_before:]
    assert [record["to"] for record in handed_over] == [PHONE]
    assert all(record["channel"] == cl.Client.Channel.SMS for record in handed_over)
    assert ATTACKER_EMAIL not in " ".join(record["to"] for record in handed_over)
    assert link_tokens(only_message(shop.shop, "CONFIRMATION"))  # the link did go, to the phone


def test_change_cancellation_and_reminder_of_a_staff_entry_also_go_by_sms(shop, committed):
    stranger = email_verified_stranger(shop)
    appointment = staff_book(shop, stranger, committed=committed).appointment

    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=True, now=NOW)
    appointment.refresh_from_db()
    assert on.send_reminders(now=appointment.starts_at - 24 * HOUR) == 1
    with committed():
        av.cancel(appointment, by_staff=True, now=NOW)

    for kind in ["CONFIRMATION", "CHANGE", "REMINDER", "CANCELLATION"]:
        message = only_message(shop.shop, kind)
        assert (message.channel, message.to) == (cl.Client.Channel.SMS, PHONE), kind


def test_a_staff_entry_for_a_client_with_a_proven_phone_follows_their_email_channel(
    shop, committed
):
    client = sms_verify(shop)
    client.channel = cl.Client.Channel.EMAIL
    client.save()

    staff_book(shop, client, committed=committed)

    message = only_message(shop.shop, "CONFIRMATION")
    assert (message.channel, message.to) == (cl.Client.Channel.EMAIL, REAL_EMAIL)


def test_once_the_real_client_proves_the_phone_by_sms_staff_entry_messages_follow_their_channel(
    shop, committed
):
    """The whole story: the stranger's email, then the real Client's code, then a Staff Entry."""
    stranger = email_verified_stranger(shop)
    staff_book(shop, stranger, "10:00", committed=committed)
    assert only_message(shop.shop, "CONFIRMATION").channel == cl.Client.Channel.SMS

    real = sms_verify(shop)
    real.channel = cl.Client.Channel.EMAIL
    real.save()
    staff_book(shop, real, "11:00", committed=committed)

    latest = messages(shop.shop, "CONFIRMATION")[-1]
    assert (latest.channel, latest.to) == (cl.Client.Channel.EMAIL, REAL_EMAIL)


def test_a_staff_entry_for_a_client_with_the_sms_channel_goes_by_sms_whatever_the_proof(
    shop, committed
):
    client = make_client(shop.shop, phone=PHONE, channel="SMS")

    staff_book(shop, client, committed=committed)

    message = only_message(shop.shop, "CONFIRMATION")
    assert (message.channel, message.to) == (cl.Client.Channel.SMS, PHONE)


def test_an_unproven_client_with_an_email_channel_set_by_the_shop_still_gets_sms_for_staff_entries(
    shop, committed
):
    client = make_client(shop.shop, phone=PHONE, email=REAL_EMAIL, channel="EMAIL")
    assert client.phone_verified is False

    staff_book(shop, client, committed=committed)

    assert only_message(shop.shop, "CONFIRMATION").to == PHONE


# --- Online Appointments follow the channel of whoever booked them ------------------------------


def test_an_online_appointment_of_an_email_verified_client_is_confirmed_by_email(shop, committed):
    stranger = email_verified_stranger(shop)

    with committed():
        av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=stranger)

    message = only_message(shop.shop, "CONFIRMATION")
    assert (message.channel, message.to) == (cl.Client.Channel.EMAIL, ATTACKER_EMAIL)


def test_an_online_appointment_with_a_proven_phone_and_sms_channel_is_confirmed_by_sms(
    shop, committed
):
    client = sms_verify(shop)

    with committed():
        av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)

    message = only_message(shop.shop, "CONFIRMATION")
    assert (message.channel, message.to) == (cl.Client.Channel.SMS, PHONE)
