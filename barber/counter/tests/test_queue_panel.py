"""The Queue panel and its actions (docs/specs/counter.md, section 5; queue spec).

The panel shows Waiting Walk-ins in order with Barber, Service and estimated start (or "not today"),
and who is In the Chair. Staff add, start, complete, mark as left, undo, move up or down and change
the Barber. Starting a Squeeze-in shows the overrun and the Appointment it runs into, and staff
confirm by sending the ``start_squeeze_in`` action.

The clock is Monday 2027-03-08 08:30 (the ``monday`` fixture). Ali's Rota starts at 10:00, Ben's at
09:00. Ali's Skin fade takes 30 minutes, Ben's 45; Ali does not offer Beard trim.
"""

import re

import pytest

from barber.queue.models import WalkIn
from barber.tenancy.context import shop_context

from .support import (
    TUE,
    appointments_of,
    at,
    attach,
    client_count,
    fresh,
    get,
    make_appointment,
    make_client,
    make_walk_in,
    post,
    readable,
    reload,
    status,
    url,
)

pytestmark = pytest.mark.usefixtures("monday")


def act(counter, walk_in, action):
    return post(counter, url("counter:walk_in_action", walk_in.pk), {"action": action})


def panel(counter, lang="de"):
    return readable(get(counter, url("counter:queue", lang=lang)))


def waiting(world, name, barber=None, **kwargs):
    return make_walk_in(barber or world.ali, world.skin_fade, name=name, **kwargs)


def in_the_chair(world, name, barber=None, started="08:00", **kwargs):
    return make_walk_in(
        barber or world.ali,
        world.skin_fade,
        name=name,
        state="IN_THE_CHAIR",
        started_at=at(started),
        **kwargs,
    )


# --- The panel ------------------------------------------------------------------------------------


def test_the_panel_lists_waiting_walk_ins_in_queue_order(world, counter):
    waiting(world, "Wanda Wait")
    waiting(world, "Willi Wait")
    waiting(world, "Wiebke Wait")

    page = panel(counter)

    assert page.index("Wanda Wait") < page.index("Willi Wait") < page.index("Wiebke Wait")


def test_the_panel_shows_each_walk_ins_barber_and_service(world, counter):
    make_walk_in(world.ben, world.beard_trim, name="Wanda Wait")

    page = panel(counter)

    assert re.search(r"\bBen\b", page)
    assert "Bartpflege" in page
    assert "Beard trim" in panel(counter, lang="en")


def test_the_panel_shows_the_estimated_start_of_a_walk_in(world, counter):
    make_walk_in(world.ben, world.skin_fade, name="Wanda Wait", added_at=at("08:20"))

    assert "09:00" in panel(counter)  # Ben starts at 09:00 and nobody is ahead


def test_a_walk_in_who_will_not_be_reached_today_is_shown_as_not_today(world, counter, clock):
    waiting(world, "Wanda Wait")
    clock.set(at("19:30"))  # after Ali's Rota ends

    assert "not today" in panel(counter, lang="en").lower()


def test_the_panel_shows_who_is_in_the_chair_apart_from_those_waiting(world, counter):
    in_the_chair(world, "Hakan Hereandnow")
    waiting(world, "Wanda Wait")

    page = panel(counter)

    assert "Hakan Hereandnow" in page
    assert "Wanda Wait" in page


def test_walk_ins_who_left_or_were_completed_are_not_listed_as_waiting(world, counter):
    waiting(world, "Lena Left", state="LEFT", finished_at=at("08:20"))
    waiting(
        world,
        "Carl Cut",
        state="COMPLETED",
        started_at=at("08:00"),
        finished_at=at("08:25"),
    )

    page = panel(counter)

    assert "Lena Left" not in page
    assert "Carl Cut" not in page


def test_the_panel_is_a_partial_and_the_day_page_loads_it(world, counter):
    response = get(counter, url("counter:queue"))

    assert "<html" not in readable(response).lower()
    assert url("counter:queue") in readable(get(counter, url("counter:today")))


# --- Adding a Walk-in -----------------------------------------------------------------------------


def add(counter, **form):
    return post(counter, url("counter:walk_in_add"), form)


def walk_ins(world):
    with shop_context(world.shop):
        return list(WalkIn.objects.order_by("position"))


def test_a_walk_in_is_added_at_the_end_of_the_queue_with_the_barbers_duration(world, counter):
    waiting(world, "Wanda Wait")

    response = add(counter, name="Wiebke New", barber=world.ben.pk, service=world.skin_fade.pk)

    assert response.status_code in (200, 302)
    first, second = walk_ins(world)
    assert (second.name, second.barber, second.service) == (
        "Wiebke New",
        world.ben,
        world.skin_fade,
    )
    assert second.status == status("WAITING")
    assert second.duration_minutes == 45  # Ben's own time for a Skin fade
    assert second.added_at == at("08:30")
    assert second.position > first.position


def test_an_added_walk_in_appears_in_the_panel(world, counter):
    add(counter, name="Wiebke New", barber=world.ali.pk, service=world.skin_fade.pk)

    assert "Wiebke New" in panel(counter)


def test_a_walk_in_cannot_be_added_for_a_barber_who_does_not_offer_the_service(world, counter):
    response = add(counter, name="Bert Beard", barber=world.ali.pk, service=world.beard_trim.pk)

    assert response.status_code < 500
    assert walk_ins(world) == []


def test_a_walk_in_is_never_made_a_client_or_an_appointment(world, counter):
    add(counter, name="Wiebke New", barber=world.ali.pk, service=world.skin_fade.pk)

    assert client_count(world) == 0
    assert appointments_of(world) == []


def test_a_walk_in_cannot_be_added_for_another_shops_barber_or_service(world, other_world, counter):
    add(counter, name="Eve", barber=other_world.ali.pk, service=world.skin_fade.pk)
    add(counter, name="Eve", barber=world.ali.pk, service=other_world.skin_fade.pk)

    assert walk_ins(world) == []


# --- Starting, completing, leaving, undoing -------------------------------------------------------


def test_starting_a_walk_in_puts_them_in_the_chair_from_now(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    response = act(counter, walk_in, "start")

    started = reload(walk_in)
    assert response.status_code in (200, 302)
    assert started.status == status("IN_THE_CHAIR")
    assert started.started_at == at("08:30")
    assert started.squeeze_in is False


def test_staff_may_start_any_waiting_walk_in_not_only_the_first(world, counter):
    waiting(world, "Wanda Wait")
    second = waiting(world, "Willi Wait", barber=world.ben)

    act(counter, second, "start")

    assert reload(second).status == status("IN_THE_CHAIR")


def test_a_barber_with_someone_in_the_chair_cannot_start_the_next_walk_in(world, counter):
    in_the_chair(world, "Hakan Hereandnow")
    next_up = waiting(world, "Wanda Wait")

    response = act(counter, next_up, "start")

    assert response.status_code < 500
    assert reload(next_up).status == status("WAITING")


def test_completing_a_walk_in_in_the_chair_finishes_them(world, counter):
    walk_in = in_the_chair(world, "Hakan Hereandnow")

    act(counter, walk_in, "complete")

    done = reload(walk_in)
    assert done.status == status("COMPLETED")
    assert done.finished_at == at("08:30")


def test_a_waiting_walk_in_cannot_be_completed(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    response = act(counter, walk_in, "complete")

    assert response.status_code < 500
    assert reload(walk_in).status == status("WAITING")


def test_a_waiting_walk_in_can_be_marked_as_left(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    act(counter, walk_in, "leave")

    assert reload(walk_in).status == status("LEFT")
    assert "Wanda Wait" not in panel(counter)


def test_a_walk_in_in_the_chair_cannot_be_marked_as_left(world, counter):
    walk_in = in_the_chair(world, "Hakan Hereandnow")

    act(counter, walk_in, "leave")

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_a_walk_in_marked_as_left_by_mistake_comes_back_with_undo(world, counter):
    walk_in = waiting(world, "Wanda Wait")
    act(counter, walk_in, "leave")

    act(counter, walk_in, "undo")

    assert reload(walk_in).status == status("WAITING")
    assert "Wanda Wait" in panel(counter)


def test_undo_takes_a_walk_in_back_out_of_the_chair(world, counter):
    walk_in = waiting(world, "Wanda Wait")
    act(counter, walk_in, "start")

    act(counter, walk_in, "undo")

    assert reload(walk_in).status == status("WAITING")


def test_undo_on_a_waiting_walk_in_changes_nothing(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    response = act(counter, walk_in, "undo")

    assert response.status_code < 500
    assert reload(walk_in).status == status("WAITING")


def test_undo_is_refused_for_a_step_taken_on_an_earlier_day(world, counter, clock):
    walk_in = waiting(world, "Wanda Wait")
    act(counter, walk_in, "leave")
    clock.set(at("08:30", TUE))

    act(counter, walk_in, "undo")

    assert reload(walk_in).status == status("LEFT")


# --- Moving up and down ---------------------------------------------------------------------------


def test_moving_a_walk_in_up_puts_them_before_the_one_ahead(world, counter):
    first = waiting(world, "Wanda Wait")
    second = waiting(world, "Willi Wait")

    act(counter, second, "up")

    assert reload(second).position < reload(first).position
    page = panel(counter)
    assert page.index("Willi Wait") < page.index("Wanda Wait")


def test_moving_a_walk_in_down_puts_them_after_the_one_behind(world, counter):
    first = waiting(world, "Wanda Wait")
    second = waiting(world, "Willi Wait")

    act(counter, first, "down")

    assert reload(first).position > reload(second).position


def test_moving_the_first_walk_in_up_or_the_last_down_changes_nothing(world, counter):
    first = waiting(world, "Wanda Wait")
    last = waiting(world, "Willi Wait")

    act(counter, first, "up")
    act(counter, last, "down")

    assert reload(first).position < reload(last).position


def test_an_action_that_does_not_exist_changes_nothing(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    response = act(counter, walk_in, "explode")

    assert 400 <= response.status_code < 500
    assert reload(walk_in).status == status("WAITING")


def test_an_action_needs_a_post(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    response = get(counter, url("counter:walk_in_action", walk_in.pk))

    assert response.status_code == 405


# --- Squeeze-ins ----------------------------------------------------------------------------------


def squeeze_in_case(world, clock):
    """Mia's Skin fade is at 10:30; a 53-minute Walk-in started at 10:00 runs 23 minutes over."""
    client = make_client(world.shop, name="Mia Meier")
    appointment = attach(make_appointment(world.ali, world.skin_fade, at("10:30")), client)
    walk_in = waiting(world, "Wanda Wait", duration=53)
    clock.set(at("10:00"))
    return walk_in, appointment


def test_starting_a_walk_in_that_would_overrun_an_appointment_asks_staff_first(
    world, counter, clock
):
    walk_in, appointment = squeeze_in_case(world, clock)

    response = act(counter, walk_in, "start")

    assert reload(walk_in).status == status("WAITING")
    page = readable(response)
    assert re.search(r"\b23\b", page), "the overrun in minutes is shown"
    assert "Mia Meier" in page and "10:30" in page, "the Appointment it runs into is shown"


def test_the_squeeze_in_page_offers_a_confirm_that_sends_start_squeeze_in(world, counter, clock):
    walk_in, _ = squeeze_in_case(world, clock)

    page = readable(act(counter, walk_in, "start"))

    assert "start_squeeze_in" in page
    assert url("counter:walk_in_action", walk_in.pk) in page


def test_confirming_starts_the_squeeze_in_and_leaves_the_appointment_alone(world, counter, clock):
    walk_in, appointment = squeeze_in_case(world, clock)

    act(counter, walk_in, "start_squeeze_in")

    started = reload(walk_in)
    assert (started.status, started.squeeze_in) == (status("IN_THE_CHAIR"), True)
    untouched = fresh(appointment)
    assert (untouched.status, untouched.starts_at) == ("booked", at("10:30"))


def test_a_walk_in_that_ends_exactly_when_the_appointment_starts_is_no_squeeze_in(
    world, counter, clock
):
    make_appointment(world.ali, world.skin_fade, at("10:30"))
    walk_in = waiting(world, "Wanda Wait")  # 30 minutes
    clock.set(at("10:00"))

    act(counter, walk_in, "start")

    started = reload(walk_in)
    assert (started.status, started.squeeze_in) == (status("IN_THE_CHAIR"), False)


def test_starting_with_the_confirm_action_when_nothing_is_overrun_is_a_plain_start(world, counter):
    walk_in = waiting(world, "Wanda Wait")

    act(counter, walk_in, "start_squeeze_in")

    started = reload(walk_in)
    assert (started.status, started.squeeze_in) == (status("IN_THE_CHAIR"), False)


# --- Changing the Barber --------------------------------------------------------------------------


def to_barber(counter, walk_in, barber):
    return post(counter, url("counter:walk_in_barber", walk_in.pk), {"barber": barber.pk})


def test_a_waiting_walk_in_can_be_given_to_another_barber_with_that_barbers_duration(
    world, counter
):
    walk_in = waiting(world, "Wanda Wait")

    to_barber(counter, walk_in, world.ben)

    changed = reload(walk_in)
    assert (changed.barber, changed.duration_minutes) == (world.ben, 45)


def test_the_walk_in_keeps_their_place_in_the_queue_when_the_barber_changes(world, counter):
    first = waiting(world, "Wanda Wait")
    waiting(world, "Willi Wait")

    to_barber(counter, first, world.ben)

    page = panel(counter)
    assert page.index("Wanda Wait") < page.index("Willi Wait")


def test_a_walk_in_cannot_be_given_to_a_barber_who_does_not_offer_the_service(world, counter):
    walk_in = make_walk_in(world.ben, world.beard_trim, name="Bert Beard")

    response = to_barber(counter, walk_in, world.ali)

    assert response.status_code < 500
    assert reload(walk_in).barber == world.ben


def test_a_walk_in_in_the_chair_keeps_their_barber(world, counter):
    walk_in = in_the_chair(world, "Hakan Hereandnow")

    to_barber(counter, walk_in, world.ben)

    assert reload(walk_in).barber == world.ali


def test_a_walk_in_cannot_be_given_to_another_shops_barber(world, other_world, counter):
    walk_in = waiting(world, "Wanda Wait")

    response = to_barber(counter, walk_in, other_world.ben)

    assert response.status_code < 500
    assert reload(walk_in).barber == world.ali
