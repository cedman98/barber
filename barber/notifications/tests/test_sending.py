"""Spec section 5, last two points: all sending goes through one notification interface whose
test backend records Messages, and a Message that fails to send is retried (up to 5 attempts)
while failure never undoes the Appointment. A Message is not retried once it is useless: a
Verification Message after its code has expired, a Message about an Appointment that is no longer
Booked or has started.

A failing provider is simulated with ``flaky`` (see conftest): it raises a given number of times.
Retries of "ordinary" Messages use the Confirmation of an Appointment (Ali's Skin fade on Monday
2027-03-08 at 10:00), which stays worth sending for days. Verification Messages are used where no
Appointment is needed; their code is only good for 10 minutes.
"""

import datetime

import pytest
from django.conf import settings as django_settings

from barber.clients.tests.support import (
    HOUR,
    MINUTE,
    NOW,
    PHONE,
    at,
    av,
    booking,
    code_in,
    make_client,
    messages,
    nm,
    notifications,
    only_message,
    retention,
    set_status,
    start_verification,
    verification,
)

LATER = NOW + 10 * MINUTE
SOON = NOW + 5 * MINUTE  # still inside the 10 minutes a Verification Code is valid


def status(message):
    message.refresh_from_db()
    return message.status


def failed_confirmation(shop, flaky, committed, failures=1):
    """An online booking whose Confirmation could not be sent. The provider fails ``failures``
    times in total, counting that first attempt. Returns the Appointment and the Message."""
    flaky.failures_left = failures
    client = make_client(shop.shop)
    with committed():
        appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)
    return appointment, only_message(shop.shop, "CONFIRMATION")


# --- The recording backend ----------------------------------------------------------------------


def test_the_test_settings_use_the_recording_backend():
    assert django_settings.NOTIFICATION_BACKEND == "barber.notifications.backends.RecordingBackend"


def test_a_sent_message_is_stored_as_sent_with_its_content(shop):
    start_verification(language="en")

    message = only_message(shop.shop, "VERIFICATION")
    assert message.status == nm.Message.Status.SENT
    assert message.attempts == 1
    assert message.sent_at == NOW
    assert message.created_at is not None
    assert message.to == PHONE
    assert message.language == "en"
    assert message.body


def test_an_email_message_has_a_subject(shop):
    start_verification(channel="EMAIL", email="kai@example.org")

    assert only_message(shop.shop, "VERIFICATION").subject


# --- A failing provider -------------------------------------------------------------------------


def test_a_failing_provider_marks_the_message_failed_and_raises_nothing(shop, flaky):
    flaky.failures_left = 1

    started = start_verification()

    assert started is not None
    message = only_message(shop.shop, "VERIFICATION")
    assert message.status == nm.Message.Status.FAILED
    assert message.attempts == 1
    assert message.sent_at is None


def test_a_failed_message_is_sent_by_the_next_retry(shop, flaky, committed):
    failed_confirmation(shop, flaky, committed)

    notifications.retry_failed(now=LATER)

    message = only_message(shop.shop)
    assert message.status == nm.Message.Status.SENT
    assert message.attempts == 2
    assert message.sent_at == LATER


def test_a_message_is_retried_until_the_provider_works(shop, flaky, committed):
    failed_confirmation(shop, flaky, committed, failures=3)

    for minute in (1, 2):
        notifications.retry_failed(now=NOW + minute * 10 * MINUTE)
        assert only_message(shop.shop).status == nm.Message.Status.FAILED
    notifications.retry_failed(now=NOW + 30 * MINUTE)

    message = only_message(shop.shop)
    assert (message.status, message.attempts) == (nm.Message.Status.SENT, 4)


def test_a_message_is_given_up_after_five_attempts(shop, flaky, committed):
    failed_confirmation(shop, flaky, committed, failures=1000)

    for minute in range(1, 10):
        notifications.retry_failed(now=NOW + minute * 10 * MINUTE)

    message = only_message(shop.shop)
    assert message.status == nm.Message.Status.FAILED
    assert message.attempts == 5


def test_after_the_fifth_attempt_even_a_working_provider_is_not_asked_again(shop, flaky, committed):
    failed_confirmation(shop, flaky, committed, failures=5)
    for minute in range(1, 5):
        notifications.retry_failed(now=NOW + minute * 10 * MINUTE)
    calls_so_far = flaky.calls

    notifications.retry_failed(now=NOW + 60 * MINUTE)

    assert flaky.calls == calls_so_far
    assert only_message(shop.shop).status == nm.Message.Status.FAILED


def test_the_fourth_retry_is_still_made(shop, flaky, committed):
    failed_confirmation(shop, flaky, committed, failures=4)

    for minute in range(1, 4):
        notifications.retry_failed(now=NOW + minute * 10 * MINUTE)
    notifications.retry_failed(now=NOW + 40 * MINUTE)

    message = only_message(shop.shop)
    assert (message.status, message.attempts) == (nm.Message.Status.SENT, 5)


def test_a_retry_does_not_send_a_message_that_was_already_sent(shop, flaky):
    start_verification()

    notifications.retry_failed(now=SOON)

    message = only_message(shop.shop)
    assert (message.status, message.attempts) == (nm.Message.Status.SENT, 1)
    assert flaky.calls == 1


def test_a_retry_with_nothing_failed_does_nothing(shop):
    notifications.retry_failed(now=NOW)

    assert messages(shop.shop) == []


def test_a_confirmation_is_still_retried_days_later_while_the_appointment_is_ahead(
    shop, flaky, committed
):
    failed_confirmation(shop, flaky, committed)

    notifications.retry_failed(now=at("10:00") - 2 * HOUR)

    assert only_message(shop.shop).status == nm.Message.Status.SENT


# --- A code that could not be sent first time, retried while it is still valid -------------------


def test_a_code_that_could_not_be_sent_first_time_is_the_code_that_is_sent_on_retry(shop, flaky):
    flaky.failures_left = 1
    started = start_verification()

    notifications.retry_failed(now=SOON)

    message = only_message(shop.shop)
    assert message.status == nm.Message.Status.SENT
    # The code the Client gets by the retry is the one the Verification is waiting for.
    assert verification.check_code(started, code_in(message), now=SOON) is not None


def test_a_failed_code_is_still_retried_one_second_before_it_expires(shop, flaky):
    flaky.failures_left = 1
    start_verification()

    notifications.retry_failed(now=NOW + 10 * MINUTE - datetime.timedelta(seconds=1))

    assert only_message(shop.shop).status == nm.Message.Status.SENT


def test_a_failed_verification_message_is_not_retried_after_its_code_expired(shop, flaky):
    flaky.failures_left = 1
    start_verification()
    calls_before = flaky.calls

    notifications.retry_failed(now=NOW + 10 * MINUTE)  # a code is no longer valid at 10 minutes

    message = only_message(shop.shop)
    assert (message.status, message.attempts) == (nm.Message.Status.FAILED, 1)
    assert flaky.calls == calls_before


def test_a_failed_emailed_link_is_not_retried_after_it_expired(shop, flaky):
    flaky.failures_left = 1
    start_verification(channel="EMAIL", email="kai@example.org")

    notifications.retry_failed(now=NOW + HOUR)

    message = only_message(shop.shop)
    assert (message.status, message.attempts) == (nm.Message.Status.FAILED, 1)


def test_an_expired_failed_verification_message_does_not_hold_back_a_useful_one(
    shop, flaky, committed
):
    flaky.failures_left = 2
    start_verification()
    failed_confirmation(shop, flaky, committed, failures=1)  # fails once more, after the code

    notifications.retry_failed(now=NOW + 30 * MINUTE)

    assert only_message(shop.shop, "VERIFICATION").status == nm.Message.Status.FAILED
    assert only_message(shop.shop, "CONFIRMATION").status == nm.Message.Status.SENT


# --- A Message about an Appointment is not retried once it is useless ---------------------------


def test_a_failed_confirmation_is_not_retried_once_the_appointment_was_cancelled(
    shop, flaky, committed
):
    appointment, confirmation = failed_confirmation(shop, flaky, committed)
    with committed():
        av.cancel(appointment, by_staff=True, now=NOW + MINUTE)
    calls_before = flaky.calls

    notifications.retry_failed(now=LATER)

    confirmation.refresh_from_db()
    assert (confirmation.status, confirmation.attempts) == (nm.Message.Status.FAILED, 1)
    assert flaky.calls == calls_before


def test_a_failed_cancellation_is_retried_while_the_appointment_would_still_be_ahead(
    shop, flaky, committed
):
    """A Cancellation is about a Cancelled Appointment, so "no longer Booked" cannot stop it."""
    client = make_client(shop.shop)
    with committed():
        appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)
    flaky.failures_left = 1
    with committed():
        av.cancel(appointment, by_staff=True, now=NOW + MINUTE)
    cancellation = only_message(shop.shop, "CANCELLATION")
    assert cancellation.status == nm.Message.Status.FAILED

    notifications.retry_failed(now=LATER)

    cancellation.refresh_from_db()
    assert cancellation.status == nm.Message.Status.SENT


@pytest.mark.parametrize("outcome", ["CANCELLED", "COMPLETED", "NO_SHOW"])
def test_a_failed_message_is_not_retried_when_the_appointment_is_no_longer_booked(
    shop, flaky, committed, outcome
):
    appointment, confirmation = failed_confirmation(shop, flaky, committed)
    set_status(appointment, outcome)

    notifications.retry_failed(now=LATER)

    confirmation.refresh_from_db()
    assert (confirmation.status, confirmation.attempts) == (nm.Message.Status.FAILED, 1)


def test_a_failed_message_is_not_retried_once_the_appointment_has_started(shop, flaky, committed):
    _appointment, confirmation = failed_confirmation(shop, flaky, committed)

    notifications.retry_failed(now=at("10:00") + MINUTE)

    confirmation.refresh_from_db()
    assert (confirmation.status, confirmation.attempts) == (nm.Message.Status.FAILED, 1)


def test_a_failed_message_is_still_retried_a_minute_before_the_appointment_starts(
    shop, flaky, committed
):
    _appointment, confirmation = failed_confirmation(shop, flaky, committed)

    notifications.retry_failed(now=at("10:00") - MINUTE)

    assert status(confirmation) == nm.Message.Status.SENT


def test_a_retry_of_a_rescheduled_appointment_is_judged_by_its_new_time(shop, flaky, committed):
    appointment, confirmation = failed_confirmation(shop, flaky, committed)
    with committed():
        av.reschedule(appointment, at("15:00"), by_staff=True, now=NOW)

    notifications.retry_failed(now=at("10:00") + MINUTE)  # past the old time, before the new one

    assert status(confirmation) == nm.Message.Status.SENT


# --- Failure never undoes an Appointment --------------------------------------------------------


def test_a_failed_confirmation_does_not_undo_the_online_appointment(shop, flaky, committed):
    flaky.failures_left = 1000
    client = make_client(shop.shop)

    with committed():
        appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED
    assert booking.Appointment.objects.count() == 1
    assert only_message(shop.shop, "CONFIRMATION").status == nm.Message.Status.FAILED


def test_a_failed_confirmation_does_not_undo_a_staff_entry(shop, flaky, committed):
    flaky.failures_left = 1000
    client = make_client(shop.shop)

    with committed():
        result = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client)

    assert booking.Appointment.objects.filter(pk=result.appointment.pk).exists()


def test_a_failed_change_message_does_not_undo_the_reschedule(shop, flaky, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)
    flaky.failures_left = 1000

    with committed():
        av.reschedule(appointment, at("11:00"), by_staff=True, now=NOW)

    appointment.refresh_from_db()
    assert appointment.starts_at == at("11:00")
    assert only_message(shop.shop, "CHANGE").status == nm.Message.Status.FAILED


def test_a_failed_cancellation_message_does_not_undo_the_cancellation(shop, flaky, committed):
    client = make_client(shop.shop)
    with committed():
        appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)
    flaky.failures_left = 1000

    with committed():
        av.cancel(appointment, by_staff=False, now=NOW)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.CANCELLED
    assert only_message(shop.shop, "CANCELLATION").status == nm.Message.Status.FAILED


def test_a_confirmation_that_failed_is_delivered_by_a_later_retry(shop, flaky, committed):
    failed_confirmation(shop, flaky, committed)

    notifications.retry_failed(now=LATER)

    assert only_message(shop.shop, "CONFIRMATION").status == nm.Message.Status.SENT


def test_deleting_a_client_does_not_fail_on_their_messages(shop, committed):
    client = make_client(shop.shop)
    with committed():
        av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)

    retention.delete_client(client)

    assert messages(shop.shop) == []  # their Messages go with them (spec section 7)


@pytest.mark.parametrize(
    "name", ["REMINDER", "CONFIRMATION", "CHANGE", "CANCELLATION", "VERIFICATION"]
)
def test_every_kind_of_message_the_spec_lists_exists(name):
    assert nm.Message.Kind[name]
