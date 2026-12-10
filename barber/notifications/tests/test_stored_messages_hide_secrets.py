"""Spec section 5: stored Messages never contain a raw Verification Code, verification link or
Manage Link. The stored body has them blanked out; only the backend receives the real text.

The backend is the test recorder (see ``barber.clients.tests.conftest``): what it was handed is the
text the Client would read. "Stored" is what is in the database, searched over every Message row.
"""

import datetime
import re

from barber.clients.tests.support import (
    DAY,
    HOUR,
    MINUTE,
    NOW,
    PHONE,
    appointment_via_link,
    at,
    av,
    code_in,
    link_tokens,
    make_client,
    messages,
    nm,
    notifications,
    on,
    only_message,
    raw_of,
    redeem_link,
    sent_to_backend,
    start_verification,
    stored_message_text,
    stored_message_words,
    verification,
)

START = at("10:00")


# --- Verification Codes -------------------------------------------------------------------------


def test_the_backend_receives_the_verification_code_in_the_sms(shop):
    start_verification()

    message = only_message(shop.shop, "VERIFICATION")
    received = raw_of(message)
    assert received["to"] == PHONE
    assert len(code_in(message)) == 6


def test_no_stored_message_contains_the_verification_code(shop):
    start_verification()
    code = code_in(only_message(shop.shop, "VERIFICATION"))

    assert code not in stored_message_words()


def test_the_stored_verification_message_still_tells_the_client_what_it_is_about(shop):
    start_verification(language="en")

    stored = only_message(shop.shop, "VERIFICATION")
    assert stored.body  # blanked, not emptied
    assert stored.kind == nm.Message.Kind.VERIFICATION
    assert stored.to == PHONE


def test_every_code_asked_for_is_kept_out_of_the_stored_messages(shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    stored = messages(shop.shop, "VERIFICATION")

    assert len(stored) == 3
    for message in stored:
        assert code_in(message) not in stored_message_words()


def test_a_verification_code_that_was_resent_after_a_failure_is_delivered_but_not_stored(
    shop, flaky
):
    flaky.failures_left = 1
    started = start_verification()

    notifications.retry_failed(now=NOW + MINUTE)

    message = only_message(shop.shop, "VERIFICATION")
    code = code_in(message)  # what the backend received on the retry
    assert code not in stored_message_words()
    assert verification.check_code(started, code, now=NOW + MINUTE) is not None


def test_a_message_that_failed_to_send_holds_no_code_either(shop, flaky):
    flaky.failures_left = 1
    start_verification()
    assert only_message(shop.shop).status == nm.Message.Status.FAILED
    assert not re.search(r"(?<!\d)\d{6}(?!\d)", stored_message_words())  # no 6-digit code at all

    notifications.retry_failed(now=NOW + MINUTE)
    code = code_in(only_message(shop.shop))

    assert code not in stored_message_words()


# --- Verification links -------------------------------------------------------------------------


def test_the_backend_receives_the_verification_link_by_email(shop):
    start_verification(channel="EMAIL", email="kai@example.org")

    message = only_message(shop.shop, "VERIFICATION")
    assert raw_of(message)["to"] == "kai@example.org"
    assert redeem_link(message, now=NOW + MINUTE) is not None  # the real link works


def test_no_stored_message_contains_the_verification_link_token(shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    tokens = link_tokens(only_message(shop.shop, "VERIFICATION"))

    assert tokens
    for token in tokens:
        assert token not in stored_message_text()


# --- Manage Links -------------------------------------------------------------------------------


def book_and_confirm(shop, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = av.book_online(shop.skin_fade, START, shop.ali, now=NOW, client=client)
    return appointment, only_message(shop.shop, "CONFIRMATION")


def test_the_backend_receives_a_manage_link_that_opens_the_appointment(shop, committed):
    appointment, confirmation = book_and_confirm(shop, committed)

    assert link_tokens(confirmation)
    assert appointment_via_link(confirmation, now=NOW) == appointment


def test_no_stored_message_contains_the_manage_link_of_a_confirmation(shop, committed):
    _appointment, confirmation = book_and_confirm(shop, committed)

    for token in link_tokens(confirmation):
        assert token not in stored_message_text()


def test_the_stored_confirmation_still_names_the_shop_service_barber_and_time(shop, committed):
    _appointment, confirmation = book_and_confirm(shop, committed)

    assert shop.shop.name in confirmation.body
    assert "Ali" in confirmation.body
    assert "10:00" in confirmation.body


def test_no_stored_message_contains_the_manage_link_of_a_change(shop, committed):
    appointment, _confirmation = book_and_confirm(shop, committed)
    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=False, now=NOW)

    change = only_message(shop.shop, "CHANGE")

    assert link_tokens(change)
    for token in link_tokens(change):
        assert token not in stored_message_text()


def test_no_stored_message_contains_the_manage_link_of_a_cancellation(shop, committed):
    appointment, _confirmation = book_and_confirm(shop, committed)
    with committed():
        av.cancel(appointment, by_staff=False, now=NOW)

    cancellation = only_message(shop.shop, "CANCELLATION")

    for token in link_tokens(cancellation):
        assert token not in stored_message_text()


def test_no_stored_message_contains_the_manage_link_of_a_reminder(shop, committed):
    client = make_client(shop.shop)
    with committed():
        av.book_online(shop.skin_fade, START, shop.ali, now=START - 3 * DAY, client=client)
    on.send_reminders(now=START - 24 * HOUR)

    reminder = only_message(shop.shop, "REMINDER")

    assert link_tokens(reminder)
    for token in link_tokens(reminder):
        assert token not in stored_message_text()


def test_every_manage_link_ever_sent_is_missing_from_every_stored_message(shop, committed):
    """All Messages of the Appointment's life, and every Message row, are searched."""
    appointment, _confirmation = book_and_confirm(shop, committed)
    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=False, now=NOW)
    with committed():
        av.cancel(appointment, by_staff=False, now=NOW)
    # A phone that is new at the Shop may verify by email (spec section 3).
    start_verification(phone="+4915199990000", channel="EMAIL", email="kai@example.org")

    stored = stored_message_text()
    tokens = [token for message in messages(shop.shop) for token in link_tokens(message)]

    assert len(tokens) >= 4
    assert all(token not in stored for token in tokens)


def test_the_backend_received_one_text_for_every_stored_message(shop, committed):
    appointment, _confirmation = book_and_confirm(shop, committed)
    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=True, now=NOW)

    assert {record["pk"] for record in sent_to_backend()} == {m.pk for m in messages(shop.shop)}


def test_the_message_log_of_a_whole_day_holds_no_code_and_no_link(shop, committed):
    """A day at the Shop: a code, a booking, a change. Nothing secret is stored anywhere."""
    started = start_verification(now=NOW)
    code = code_in(messages(shop.shop, "VERIFICATION")[-1])
    client = verification.check_code(started, code, now=NOW + MINUTE)
    with committed():
        appointment = av.book_online(
            shop.skin_fade, START, shop.ali, now=NOW + 2 * MINUTE, client=client
        )
    with committed():
        av.reschedule(appointment, START + datetime.timedelta(hours=1), by_staff=True, now=NOW)

    assert code not in stored_message_words()
    for message in messages(shop.shop):
        for token in link_tokens(message):
            assert token not in stored_message_text()
