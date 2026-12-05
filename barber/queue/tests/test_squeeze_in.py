"""Spec section 5: starting a Walk-in that would run past the start of the Barber's next Booked
Appointment is a Squeeze-in. Staff are warned with the overrun in minutes and may go ahead. The
Appointment is never moved or cancelled. No other start ever warns, even outside the Rota.

Day: Monday 2027-03-08. Ali's Rota is 10:00-14:00 and 15:00-19:00; Skin fade 30 minutes (Ben 45).
"""

import pytest

from barber.booking.tests.factories import make_absence, make_appointment, make_closure
from barber.booking.tests.helpers import NOW, av, booking, hhmm
from barber.queue.tests.support import at, local, make_walk_in, reload, status, wi


def waiting_walk_in(shop, barber=None, service=None, **kwargs):
    return make_walk_in(barber or shop.ali, service or shop.skin_fade, **kwargs)


# --- The warning --------------------------------------------------------------------------------


def test_starting_a_walk_in_that_ends_exactly_when_the_appointment_starts_is_not_a_squeeze_in(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("10:00"))

    started = reload(walk_in)
    assert (started.status, started.squeeze_in) == (status("IN_THE_CHAIR"), False)


def test_starting_a_walk_in_one_minute_too_late_is_a_squeeze_in_overrunning_by_one_minute(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("10:01"))

    assert warning.value.overrun_minutes == 1


def test_the_warning_says_how_many_minutes_the_walk_in_would_overrun(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("10:15"))

    assert warning.value.overrun_minutes == 15


def test_the_warning_names_the_appointment_that_would_be_overrun(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("10:15"))

    assert warning.value.appointment == appointment


def test_a_walk_in_started_when_the_appointment_is_about_to_start_overruns_by_its_full_length(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("10:30"))

    assert warning.value.overrun_minutes == 30


def test_the_overrun_uses_the_walk_ins_own_duration_with_the_barbers_override(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:30"), duration=30)
    walk_in = waiting_walk_in(shop, shop.ben, duration=45)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("10:15"))  # would end 11:00, 30 minutes past 10:30

    assert warning.value.overrun_minutes == 30


def test_the_overrun_is_measured_against_the_next_appointment_not_a_later_one(shop):
    first = make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    make_appointment(shop.ali, shop.skin_fade, at("11:00"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("10:20"))

    assert (warning.value.overrun_minutes, warning.value.appointment) == (20, first)


def test_a_refused_squeeze_in_leaves_the_walk_in_waiting_and_the_chair_empty(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn):
        wi.start(walk_in, now=at("10:15"))

    refused = reload(walk_in)
    assert (refused.status, refused.squeeze_in, refused.started_at) == (
        status("WAITING"),
        False,
        None,
    )
    assert wi.in_the_chair(now=at("10:16")) == []


# --- Going ahead --------------------------------------------------------------------------------


def test_staff_can_accept_the_squeeze_in_and_the_walk_in_starts_marked_as_one(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("10:15"), accept_squeeze_in=True)

    started = reload(walk_in)
    assert started.status == status("IN_THE_CHAIR")
    assert started.squeeze_in is True
    assert started.started_at == at("10:15")


def test_a_squeeze_in_never_moves_or_cancels_the_appointment(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("10:15"), accept_squeeze_in=True)

    kept = booking.Appointment.objects.get(pk=appointment.pk)
    assert (kept.starts_at, kept.ends_at, kept.status) == (
        at("10:30"),
        at("11:00"),
        booking.Appointment.Status.BOOKED,
    )


def test_accepting_when_there_is_no_squeeze_in_does_not_mark_the_walk_in_as_one(shop):
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("11:00"), accept_squeeze_in=True)

    assert reload(walk_in).squeeze_in is False


def test_a_squeeze_in_still_needs_the_barber_to_be_free(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"))
    waiting_walk_in(shop, state="IN_THE_CHAIR", started_at=at("10:00"))
    second = waiting_walk_in(shop)

    with pytest.raises(wi.BarberBusy):
        wi.start(second, now=at("10:15"), accept_squeeze_in=True)


# --- No warning when there is no squeeze --------------------------------------------------------


@pytest.mark.parametrize("status_name", ["CANCELLED", "COMPLETED", "NO_SHOW"])
def test_an_appointment_that_is_not_booked_does_not_make_a_squeeze_in(shop, status_name):
    make_appointment(shop.ali, shop.skin_fade, at("10:30"), status=status_name)
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("10:15"))

    assert reload(walk_in).squeeze_in is False


def test_another_barbers_appointment_does_not_make_a_squeeze_in(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:30"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("10:15"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_an_appointment_that_is_already_over_does_not_make_a_squeeze_in(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("10:30"))

    assert reload(walk_in).squeeze_in is False


def test_an_appointment_tomorrow_does_not_make_a_squeeze_in(shop):
    make_appointment(shop.ali, shop.skin_fade, local("2027-03-09", "10:00"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("18:45"))  # would end 19:15, well before tomorrow 10:00

    assert reload(walk_in).squeeze_in is False


def test_starting_a_walk_in_with_no_appointments_at_all_never_warns(shop):
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("11:00"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_starting_before_the_rota_begins_never_warns(shop):
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("08:00"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_starting_so_that_the_walk_in_runs_past_the_end_of_the_rota_never_warns(shop):
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("18:50"))  # Ali's Rota ends 19:00

    started = reload(walk_in)
    assert (started.status, started.squeeze_in) == (status("IN_THE_CHAIR"), False)


def test_starting_in_the_break_between_rota_intervals_never_warns(shop):
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("14:30"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_starting_on_a_day_the_barber_has_no_rota_never_warns(shop):
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=local("2027-03-14", "11:00"))  # a Sunday

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_starting_during_a_closure_never_warns(shop):
    make_closure(shop.shop, at("11:00"), at("12:00"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("11:10"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_starting_during_the_barbers_absence_never_warns(shop):
    make_absence(shop.ali, at("11:00"), at("12:00"))
    walk_in = waiting_walk_in(shop)

    wi.start(walk_in, now=at("11:10"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_starting_outside_the_rota_ahead_of_an_appointment_still_warns_about_that_appointment(shop):
    """Squeeze-ins depend on Appointments only: at 09:50 (before Ali's Rota) with an Appointment
    at 10:00, a 30-minute Skin fade overruns it by 20 minutes."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    walk_in = waiting_walk_in(shop)

    with pytest.raises(wi.SqueezeIn) as warning:
        wi.start(walk_in, now=at("09:50"))

    assert warning.value.overrun_minutes == 20


def test_a_walk_in_never_changes_any_booking_the_slots_for_online_clients_stay_the_same(shop):
    """Walk-ins do not affect online Slots (availability spec, section 5)."""
    before = hhmm(av.slots(shop.skin_fade, at("10:00").date(), barber=shop.ali, now=NOW))
    walk_in = waiting_walk_in(shop, added_at=at("10:00"))
    waiting_slots = hhmm(av.slots(shop.skin_fade, at("10:00").date(), barber=shop.ali, now=NOW))
    wi.start(walk_in, now=at("10:00"))
    in_chair_slots = hhmm(av.slots(shop.skin_fade, at("10:00").date(), barber=shop.ali, now=NOW))

    assert before == waiting_slots == in_chair_slots
