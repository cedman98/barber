"""A naive datetime is no moment at all (it could be Berlin, UTC or the server's zone), so every
function here that is given one refuses it with ValueError, as the booking functions do."""

import datetime

import pytest

from barber.clients.tests.support import (
    NOW,
    appointment_of,
    cl,
    code_in,
    make_client,
    manage_links,
    notifications,
    on,
    only_message,
    retention,
    start_verification,
    verification,
)

NAIVE = datetime.datetime(2027, 3, 1, 8, 0)


def test_starting_a_verification_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        start_verification(now=NAIVE)


def test_checking_a_code_with_a_naive_now_is_refused(shop):
    started = start_verification()
    code = code_in(only_message(shop.shop, "VERIFICATION"))

    with pytest.raises(ValueError):
        verification.check_code(started, code, now=NAIVE)


def test_checking_a_link_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        verification.check_link("some-token", now=NAIVE)


def test_remembering_a_device_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        verification.remember_device(make_client(shop.shop), now=NAIVE)


def test_looking_up_a_device_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        verification.client_for_device("some-token", now=NAIVE)


def test_making_a_manage_link_with_a_naive_now_is_refused(shop):
    appointment = appointment_of(shop, make_client(shop.shop))

    with pytest.raises(ValueError):
        manage_links.create(appointment, now=NAIVE)


def test_opening_a_manage_link_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        manage_links.appointment_for("some-token", now=NAIVE)


def test_purging_with_a_naive_now_is_refused_and_deletes_nothing(shop):
    stale = make_client(shop.shop, created_at=datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC))

    with pytest.raises(ValueError):
        retention.purge(now=NAIVE)

    assert cl.Client.objects.filter(pk=stale.pk).exists()


def test_sending_reminders_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        on.send_reminders(now=NAIVE)


def test_retrying_messages_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        notifications.retry_failed(now=NAIVE)


def test_the_aware_now_the_other_tests_use_is_accepted(shop):
    assert NOW.tzinfo is not None
    start_verification(now=NOW)
