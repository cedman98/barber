"""Spec section 4: the Manage Link. A private link for one Appointment that lets the Client see,
cancel or reschedule it within the Cancellation Cutoff, without an account or Verification. It
stops working once the Appointment has ended, is Cancelled, or has an outcome.

The Appointment is Ali's Skin fade on Monday 2027-03-08, 10:00 to 10:30 Berlin time (CET). The
Shop's Cancellation Cutoff is 24 hours, so a Client may still change it until Sunday 10:00.
"""

import datetime

import pytest

from barber.clients.tests.support import (
    DAY,
    MINUTE,
    NOW,
    appointment_of,
    at,
    av,
    booking,
    make_client,
    manage_links,
    set_status,
)

START = at("10:00")
END = at("10:30")
SECOND = datetime.timedelta(seconds=1)


@pytest.fixture
def appointment(shop):
    return appointment_of(shop, make_client(shop.shop))


@pytest.fixture
def token(appointment):
    return manage_links.create(appointment, now=NOW)


def test_the_manage_link_opens_its_appointment(appointment, token):
    assert manage_links.appointment_for(token, now=NOW) == appointment


def test_a_manage_link_token_is_long_and_each_link_is_new(appointment, token):
    other = manage_links.create(appointment, now=NOW)

    assert isinstance(token, str)
    assert len(token) >= 20
    assert other != token


def test_a_token_nobody_issued_opens_nothing(shop):
    assert manage_links.appointment_for("made-up-token-value", now=NOW) is None
    assert manage_links.appointment_for("", now=NOW) is None


def test_the_manage_link_needs_no_login_and_no_verification(appointment, token):
    """Nothing but the token and the time is passed: no Client, no Verified Device."""
    assert manage_links.appointment_for(token, now=NOW + 3 * DAY).pk == appointment.pk


# --- It stops working when the Appointment has ended --------------------------------------------


def test_the_link_works_until_the_appointment_has_ended(token, appointment):
    assert manage_links.appointment_for(token, now=START - 3 * DAY) == appointment


def test_the_link_still_works_while_the_appointment_is_under_way(token, appointment):
    assert manage_links.appointment_for(token, now=START + 10 * MINUTE) == appointment


def test_the_link_still_works_one_second_before_the_appointment_ends(token, appointment):
    assert manage_links.appointment_for(token, now=END - SECOND) == appointment


def test_the_link_stops_working_the_moment_the_appointment_ends(token):
    assert manage_links.appointment_for(token, now=END) is None


def test_the_link_stays_dead_long_after_the_appointment(token):
    assert manage_links.appointment_for(token, now=END + 90 * DAY) is None


# --- It stops working when the Appointment is Cancelled or has an outcome -----------------------


def test_the_link_stops_working_when_the_client_cancels(shop, appointment, token):
    av.cancel(manage_links.appointment_for(token, now=NOW), by_staff=False, now=NOW)

    assert manage_links.appointment_for(token, now=NOW) is None


def test_the_link_stops_working_when_the_shop_cancels(shop, appointment, token):
    av.cancel(appointment, by_staff=True, now=NOW)

    assert manage_links.appointment_for(token, now=NOW) is None


@pytest.mark.parametrize("outcome", ["COMPLETED", "NO_SHOW"])
def test_the_link_stops_working_once_the_appointment_has_an_outcome(appointment, token, outcome):
    set_status(appointment, outcome)

    assert manage_links.appointment_for(token, now=START + 5 * MINUTE) is None


# --- What the Client can do through it ----------------------------------------------------------


def test_through_the_link_the_client_can_cancel_up_to_the_cancellation_cutoff(appointment, token):
    at_the_cutoff = START - datetime.timedelta(hours=24)

    av.cancel(
        manage_links.appointment_for(token, now=at_the_cutoff), by_staff=False, now=at_the_cutoff
    )

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.CANCELLED


def test_through_the_link_the_client_cannot_cancel_one_minute_after_the_cutoff(appointment, token):
    too_late = START - datetime.timedelta(hours=24) + MINUTE

    with pytest.raises(av.CutoffPassed):
        av.cancel(manage_links.appointment_for(token, now=too_late), by_staff=False, now=too_late)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED


def test_through_the_link_the_client_can_reschedule_within_the_cutoff(appointment, token):
    found = manage_links.appointment_for(token, now=NOW)

    av.reschedule(found, at("11:00"), by_staff=False, now=NOW)

    appointment.refresh_from_db()
    assert appointment.starts_at == at("11:00")
    assert manage_links.appointment_for(token, now=NOW) is not None


def test_the_link_of_a_rescheduled_appointment_follows_it_to_the_new_time(appointment, token):
    av.reschedule(appointment, at("11:00"), by_staff=False, now=NOW)

    assert manage_links.appointment_for(token, now=at("10:45")) == appointment
    assert manage_links.appointment_for(token, now=at("11:30")) is None
