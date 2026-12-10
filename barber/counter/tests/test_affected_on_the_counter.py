"""Appointments that no longer fit, on the Counter Screen (docs/specs/counter.md, section 7;
availability spec, section 8).

A banner on the day page links to a list that gives the reason for each. Nothing is cancelled or
moved automatically: the Shop sees them and handles them. Now is Monday 2027-03-08 08:30.
"""

import datetime

import pytest

from barber.booking.tests.factories import make_absence, make_closure, make_override

from .support import (
    appointment_of,
    at,
    fresh,
    get,
    make_client,
    readable,
    url,
)

pytestmark = pytest.mark.usefixtures("monday")

TUESDAY = datetime.date(2027, 3, 9)


def affected_page(counter, lang="en"):
    return readable(get(counter, url("counter:affected", lang=lang)))


def tuesday_appointment(world, name="Mia Meier", start="11:15", **kwargs):
    """Ali's Skin fade for a new Client on Tuesday 2027-03-09."""
    client = make_client(world.shop, name=name)
    return appointment_of(world, client, at(start, TUESDAY), **kwargs)


def _closure(world):
    make_closure(world.shop, at("11:00", TUESDAY), at("12:00", TUESDAY))


def _absence(world):
    make_absence(world.ali, at("11:00", TUESDAY), at("12:00", TUESDAY))


def _left(world):
    world.set_leaving_date(world.ali, TUESDAY)


def _not_offered(world):
    make_override(world.ali, world.skin_fade, offered=False)


REASONS = [
    ("closure", _closure, "11:15", "During a Closure"),
    ("absence", _absence, "11:15", "During the Barber's Absence"),
    ("rota", lambda world: None, "14:15", "Outside the Barber's Rota"),
    ("left", _left, "11:15", "The Barber has left"),
    ("not_offered", _not_offered, "11:15", "The Barber no longer offers this Service"),
]


@pytest.mark.parametrize(("_id", "setup", "start", "reason"), REASONS)
def test_the_list_shows_the_appointment_and_why_it_no_longer_fits(
    world, counter, _id, setup, start, reason
):
    tuesday_appointment(world, start=start)
    setup(world)

    page = affected_page(counter)

    assert "Mia Meier" in page
    assert reason in page


def test_the_list_leaves_out_appointments_that_still_fit(world, counter):
    tuesday_appointment(world, "Fitting Frieda", start="10:30")
    tuesday_appointment_two = make_client(world.shop, name="Closed Clara", phone="+4917011111111")
    appointment_of(world, tuesday_appointment_two, at("11:15", TUESDAY))
    _closure(world)

    page = affected_page(counter)

    assert "Closed Clara" in page
    assert "Fitting Frieda" not in page


def test_the_list_leaves_out_cancelled_appointments_and_ones_that_have_already_started(
    world, counter, clock
):
    tuesday_appointment(world, "Cancelled Carla", status="CANCELLED")
    _closure(world)
    clock.set(at("11:30", TUESDAY))
    started = make_client(world.shop, name="Started Stina", phone="+4917011111111")
    appointment_of(world, started, at("11:20", TUESDAY), status="COMPLETED")

    page = affected_page(counter)

    assert "Cancelled Carla" not in page
    assert "Started Stina" not in page


def test_the_list_shows_every_affected_appointment(world, counter):
    tuesday_appointment(world, "Mia Meier", start="11:15")
    other = make_client(world.shop, name="Kai Kruse", phone="+4917011111111")
    appointment_of(world, other, at("11:45", TUESDAY))
    _closure(world)

    page = affected_page(counter)

    assert "Mia Meier" in page and "Kai Kruse" in page


def test_the_list_is_empty_when_everything_fits(world, counter):
    tuesday_appointment(world, "Mia Meier", start="10:30")

    response = get(counter, url("counter:affected"))

    assert response.status_code == 200
    assert "Mia Meier" not in readable(response)


def test_looking_at_the_list_cancels_and_moves_nothing(world, counter):
    appointment = tuesday_appointment(world, "Mia Meier", start="11:15")
    _closure(world)

    get(counter, url("counter:affected"))
    get(counter, url("counter:today"))

    saved = fresh(appointment)
    assert (saved.status, saved.starts_at) == ("booked", at("11:15", TUESDAY))


def test_the_list_shows_only_this_shops_appointments(world, other_world, counter):
    other = make_client(other_world.shop, name="Berta Fremd")
    appointment_of(other_world, other, at("11:15", TUESDAY))
    make_closure(other_world.shop, at("11:00", TUESDAY), at("12:00", TUESDAY))

    assert "Berta Fremd" not in affected_page(counter)


def test_the_list_links_to_each_affected_appointment(world, counter):
    appointment = tuesday_appointment(world, "Mia Meier", start="11:15")
    _closure(world)

    assert url("counter:appointment", appointment.pk, lang="en") in affected_page(counter)
