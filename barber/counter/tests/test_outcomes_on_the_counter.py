"""Appointment outcomes on the Counter Screen (docs/specs/counter.md, section 4).

A Booked Appointment that has started can be marked Completed or No-show; before it starts only
Cancel is offered. An outcome can be corrected on the same local day, not later. A list shows every
Booked Appointment that has ended without an outcome, oldest first, across days.

Ali's Skin fade is at 10:00 on Monday 2027-03-08 and takes 30 minutes.
"""

import datetime

import pytest

from .support import (
    TUE,
    appointment_of,
    at,
    fresh,
    get,
    local,
    make_client,
    post,
    readable,
    url,
)

SECOND = datetime.timedelta(seconds=1)


def outcome(counter, appointment, value):
    return post(counter, url("counter:appointment_outcome", appointment.pk), {"outcome": value})


def correct(counter, appointment, value):
    return post(counter, url("counter:appointment_correct", appointment.pk), {"outcome": value})


def booked(world, name="Mia Meier", start=None, **kwargs):
    client = make_client(world.shop, name=name)
    return appointment_of(world, client, start or at("10:00"), **kwargs)


# --- The Appointment page -------------------------------------------------------------------------


def test_the_appointment_page_shows_the_appointment(world, counter):
    appointment = booked(world, note="Bring the old photo")

    page = readable(get(counter, url("counter:appointment", appointment.pk)))

    assert "Mia Meier" in page
    assert "Skin Fade" in page
    assert "10:00" in page
    assert "Bring the old photo" in page


def test_before_it_starts_only_cancel_is_offered(world, counter, clock):
    appointment = booked(world)
    clock.set(at("09:59"))

    page = readable(get(counter, url("counter:appointment", appointment.pk)))

    assert url("counter:appointment_cancel", appointment.pk) in page
    assert url("counter:appointment_outcome", appointment.pk) not in page


def test_once_it_has_started_the_outcome_can_be_recorded(world, counter, clock):
    appointment = booked(world)
    clock.set(at("10:00"))

    page = readable(get(counter, url("counter:appointment", appointment.pk)))

    assert url("counter:appointment_outcome", appointment.pk) in page


def test_an_outcome_set_today_can_be_corrected_from_the_page(world, counter, clock):
    appointment = booked(world)
    clock.set(at("10:40"))
    outcome(counter, appointment, "completed")
    clock.set(at("17:00"))

    page = readable(get(counter, url("counter:appointment", appointment.pk)))

    assert url("counter:appointment_correct", appointment.pk) in page


def test_the_correction_is_gone_from_the_page_the_next_day(world, counter, clock):
    appointment = booked(world)
    clock.set(at("10:40"))
    outcome(counter, appointment, "completed")
    clock.set(local(TUE, "00:00"))

    page = readable(get(counter, url("counter:appointment", appointment.pk)))

    assert url("counter:appointment_correct", appointment.pk) not in page


# --- Recording an outcome -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"), [("completed", "completed"), ("no_show", "no_show")]
)
def test_a_started_appointment_is_marked_with_the_chosen_outcome(
    world, counter, clock, value, expected
):
    appointment = booked(world)
    clock.set(at("10:20"))

    response = outcome(counter, appointment, value)

    assert response.status_code == 302
    assert fresh(appointment).status == expected


def test_an_appointment_can_be_marked_exactly_when_it_starts(world, counter, clock):
    appointment = booked(world)
    clock.set(at("10:00"))

    outcome(counter, appointment, "no_show")

    assert fresh(appointment).status == "no_show"


def test_an_appointment_cannot_be_marked_one_second_before_it_starts(world, counter, clock):
    appointment = booked(world)
    clock.set(at("10:00") - SECOND)

    response = outcome(counter, appointment, "completed")

    assert response.status_code < 500
    assert fresh(appointment).status == "booked"


@pytest.mark.parametrize("value", ["cancelled", "booked", "nonsense", ""])
def test_only_completed_and_no_show_can_be_recorded_as_an_outcome(world, counter, clock, value):
    appointment = booked(world)
    clock.set(at("10:20"))

    response = outcome(counter, appointment, value)

    assert response.status_code < 500
    assert fresh(appointment).status == "booked"


def test_a_cancelled_appointment_cannot_be_given_an_outcome(world, counter, clock):
    appointment = booked(world, status="CANCELLED")
    clock.set(at("11:00"))

    outcome(counter, appointment, "completed")

    assert fresh(appointment).status == "cancelled"


def test_recording_an_outcome_needs_a_post(world, counter, clock):
    appointment = booked(world)
    clock.set(at("10:20"))

    response = get(counter, url("counter:appointment_outcome", appointment.pk))

    assert response.status_code == 405
    assert fresh(appointment).status == "booked"


# --- Correcting an outcome ------------------------------------------------------------------------


def recorded(counter, world, clock, value="completed", at_clock="10:40"):
    appointment = booked(world)
    clock.set(at(at_clock))
    outcome(counter, appointment, value)
    return appointment


def test_completed_can_be_corrected_to_no_show_on_the_same_day(world, counter, clock):
    appointment = recorded(counter, world, clock, "completed")
    clock.set(at("17:00"))

    response = correct(counter, appointment, "no_show")

    assert response.status_code == 302
    assert fresh(appointment).status == "no_show"


def test_no_show_can_be_corrected_to_completed_on_the_same_day(world, counter, clock):
    appointment = recorded(counter, world, clock, "no_show")

    correct(counter, appointment, "completed")

    assert fresh(appointment).status == "completed"


def test_an_outcome_can_be_taken_back_to_booked_on_the_same_day(world, counter, clock):
    appointment = recorded(counter, world, clock, "completed")

    correct(counter, appointment, "booked")

    assert fresh(appointment).status == "booked"


def test_an_outcome_cannot_be_corrected_from_the_next_local_day(world, counter, clock):
    appointment = recorded(counter, world, clock, "completed")
    clock.set(local(TUE, "00:00"))

    response = correct(counter, appointment, "no_show")

    assert response.status_code < 500
    assert fresh(appointment).status == "completed"


def test_an_outcome_can_still_be_corrected_in_the_last_second_of_its_local_day(
    world, counter, clock
):
    appointment = recorded(counter, world, clock, "completed")
    clock.set(local(TUE, "00:00") - SECOND)

    correct(counter, appointment, "no_show")

    assert fresh(appointment).status == "no_show"


def test_a_booked_appointment_has_no_outcome_to_correct(world, counter, clock):
    appointment = booked(world)
    clock.set(at("11:00"))

    correct(counter, appointment, "completed")

    assert fresh(appointment).status == "booked"


@pytest.mark.parametrize("value", ["cancelled", "nonsense", ""])
def test_a_correction_can_only_be_completed_no_show_or_booked(world, counter, clock, value):
    appointment = recorded(counter, world, clock, "completed")

    correct(counter, appointment, value)

    assert fresh(appointment).status == "completed"


def test_correcting_an_outcome_needs_a_post(world, counter, clock):
    appointment = recorded(counter, world, clock, "completed")

    response = get(counter, url("counter:appointment_correct", appointment.pk))

    assert response.status_code == 405


# --- The list of appointments that need an outcome -----------------------------------------------


def position(page, name):
    return page.index(name)


def test_the_list_shows_every_ended_booked_appointment_oldest_first_across_days(
    world, counter, clock
):
    wednesday = datetime.date(2027, 3, 10)
    newest = make_client(world.shop, name="Newest Nele", phone="+4917011111111")
    oldest = make_client(world.shop, name="Oldest Olga", phone="+4917022222222")
    middle = make_client(world.shop, name="Middle Mats", phone="+4917033333333")
    appointment_of(world, newest, at("09:00", wednesday))
    appointment_of(world, oldest, at("15:00"))
    appointment_of(world, middle, at("11:00", TUE))
    clock.set(at("20:00", wednesday))

    page = readable(get(counter, url("counter:needs_outcome")))

    assert (
        position(page, "Oldest Olga")
        < position(page, "Middle Mats")
        < position(page, "Newest Nele")
    )


def test_the_list_leaves_out_appointments_that_have_an_outcome_or_were_cancelled(
    world, counter, clock
):
    for name, phone, state in [
        ("Done Dora", "+4917011111111", "COMPLETED"),
        ("Absent Arno", "+4917022222222", "NO_SHOW"),
        ("Cancelled Carla", "+4917033333333", "CANCELLED"),
    ]:
        start = {"COMPLETED": "10:00", "NO_SHOW": "11:00", "CANCELLED": "12:00"}[state]
        appointment_of(
            world, make_client(world.shop, name=name, phone=phone), at(start), status=state
        )
    waiting = make_client(world.shop, name="Waiting Wilma", phone="+4917044444444")
    appointment_of(world, waiting, at("13:00"))
    clock.set(at("20:00"))

    page = readable(get(counter, url("counter:needs_outcome")))

    assert "Waiting Wilma" in page
    for name in ["Done Dora", "Absent Arno", "Cancelled Carla"]:
        assert name not in page


def test_the_list_leaves_out_appointments_that_are_still_running_or_not_yet_started(
    world, counter, clock
):
    running = make_client(world.shop, name="Running Rita", phone="+4917011111111")
    later = make_client(world.shop, name="Later Lars", phone="+4917022222222")
    appointment_of(world, running, at("10:00"))
    appointment_of(world, later, at("15:00"))
    clock.set(at("10:15"))

    page = readable(get(counter, url("counter:needs_outcome")))

    assert "Running Rita" not in page
    assert "Later Lars" not in page


def test_an_appointment_leaves_the_list_once_it_gets_an_outcome(world, counter, clock):
    appointment = booked(world, "Mia Meier")
    clock.set(at("11:00"))
    assert "Mia Meier" in readable(get(counter, url("counter:needs_outcome")))

    outcome(counter, appointment, "no_show")

    assert "Mia Meier" not in readable(get(counter, url("counter:needs_outcome")))


def test_an_appointment_taken_back_to_booked_returns_to_the_list(world, counter, clock):
    appointment = booked(world, "Mia Meier")
    clock.set(at("11:00"))
    outcome(counter, appointment, "completed")

    correct(counter, appointment, "booked")

    assert "Mia Meier" in readable(get(counter, url("counter:needs_outcome")))


def test_the_list_links_to_each_appointment(world, counter, clock):
    appointment = booked(world)
    clock.set(at("11:00"))

    page = readable(get(counter, url("counter:needs_outcome")))

    assert url("counter:appointment", appointment.pk) in page


def test_the_list_is_empty_when_nothing_needs_an_outcome(world, counter, clock):
    clock.set(at("11:00"))

    response = get(counter, url("counter:needs_outcome"))

    assert response.status_code == 200
