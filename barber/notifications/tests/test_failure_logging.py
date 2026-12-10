"""A backend failure is logged without the exception text, so no phone or email lands in the logs:
only the Message's number and the exception's class name are logged. The Message is marked FAILED
and nothing is raised to the caller (spec section 5).
"""

import logging

import pytest

from barber.clients.tests.support import (
    NOW,
    PHONE,
    PHONE_LOCAL,
    at,
    av,
    booking,
    make_client,
    messages,
    nm,
    notifications,
    only_message,
    start_verification,
)

LEAKY = "barber.notifications.tests.failing_backend.LeakyFailingBackend"
EMAIL = "kai.kruse@example.org"
PERSONAL = [PHONE, "15112345678", "12345678", EMAIL, "kai.kruse", "example.org", "Kai"]


@pytest.fixture(autouse=True)
def provider_that_leaks_in_its_errors(settings):
    settings.NOTIFICATION_BACKEND = LEAKY


@pytest.fixture
def logged(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


def everything_logged(caplog):
    """Messages and tracebacks as a log file would show them, plus the raw record fields."""
    parts = [caplog.text]
    for record in caplog.records:
        parts += [record.getMessage(), str(record.args), record.exc_text or ""]
        if record.exc_info:
            parts.append(str(record.exc_info[1]))
    return "\n".join(parts)


def assert_logged_only_the_pk_and_class(caplog, message):
    text = everything_logged(caplog)
    assert str(message.pk) in text
    assert "ProviderRejected" in text
    for personal in PERSONAL:
        assert personal not in text, personal
    assert "Cannot deliver" not in text


def test_a_failed_sms_logs_the_message_number_and_exception_class_but_no_phone(shop, logged):
    start_verification(phone=PHONE_LOCAL, channel="SMS")

    message = only_message(shop.shop, "VERIFICATION")

    assert message.status == nm.Message.Status.FAILED
    assert_logged_only_the_pk_and_class(logged, message)


def test_a_failed_email_logs_no_email_address(shop, logged):
    start_verification(phone=PHONE_LOCAL, email=EMAIL, channel="EMAIL")

    message = only_message(shop.shop, "VERIFICATION")

    assert message.status == nm.Message.Status.FAILED
    assert_logged_only_the_pk_and_class(logged, message)


def test_a_failed_confirmation_logs_no_phone_and_does_not_undo_the_appointment(
    shop, logged, committed
):
    client = make_client(shop.shop, name="Kai Kruse", phone=PHONE, email=EMAIL)

    with committed():
        appointment = av.book_by_staff(
            shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client
        ).appointment

    message = only_message(shop.shop, "CONFIRMATION")
    assert message.status == nm.Message.Status.FAILED
    assert_logged_only_the_pk_and_class(logged, message)
    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED


def test_a_failed_retry_logs_no_phone_either(shop, logged, committed):
    client = make_client(shop.shop, name="Kai Kruse", phone=PHONE, email=EMAIL)
    with committed():
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW, client=client)
    logged.clear()

    tried = notifications.retry_failed(now=NOW)

    assert tried == 1
    message = messages(shop.shop, "CONFIRMATION")[0]
    assert message.attempts == 2
    assert_logged_only_the_pk_and_class(logged, message)


def test_a_failing_backend_never_raises_to_the_caller(shop):
    start_verification(phone=PHONE_LOCAL, channel="SMS")  # would raise if the failure leaked out

    assert only_message(shop.shop, "VERIFICATION").status == nm.Message.Status.FAILED
