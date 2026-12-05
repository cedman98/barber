"""Spec section 2: Waiting -> In the Chair -> Completed, Waiting -> Left, and undoing the last step
within the same day (in the Shop's time zone). Completed and Left are final otherwise."""

import pytest

from barber.queue.tests.support import at, local, make_walk_in, order, reload, status, wi

NOW = at("11:00")


def test_starting_a_waiting_walk_in_puts_it_in_the_chair_and_records_when(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)

    wi.start(walk_in, now=NOW)

    started = reload(walk_in)
    assert started.status == status("IN_THE_CHAIR")
    assert started.started_at == NOW


def test_completing_a_walk_in_in_the_chair_records_when_it_finished(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:30"))

    wi.complete(walk_in, now=NOW)

    done = reload(walk_in)
    assert done.status == status("COMPLETED")
    assert done.finished_at == NOW


def test_a_waiting_walk_in_can_leave(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)

    wi.leave(walk_in, now=NOW)

    gone = reload(walk_in)
    assert gone.status == status("LEFT")
    assert gone.finished_at == NOW


def test_a_walk_in_who_left_is_not_in_the_queue_any_more(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, name="Gone")
    make_walk_in(shop.ali, shop.skin_fade, name="Stays")

    wi.leave(walk_in, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["Stays"]


def test_the_chair_lists_the_walk_ins_being_served(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Waiting")
    in_chair = make_walk_in(shop.ali, shop.skin_fade, name="Served", state="IN_THE_CHAIR")
    make_walk_in(shop.ben, shop.skin_fade, name="Done", state="COMPLETED")

    assert wi.in_the_chair(now=NOW) == [in_chair]


@pytest.mark.parametrize("state", ["IN_THE_CHAIR", "COMPLETED", "LEFT"])
def test_only_a_waiting_walk_in_can_be_started(shop, state):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state=state)

    with pytest.raises(wi.NotWaiting):
        wi.start(walk_in, now=NOW)

    assert reload(walk_in).status == status(state)


@pytest.mark.parametrize("state", ["WAITING", "COMPLETED", "LEFT"])
def test_only_a_walk_in_in_the_chair_can_be_completed(shop, state):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state=state)

    with pytest.raises(wi.NotInTheChair):
        wi.complete(walk_in, now=NOW)

    assert reload(walk_in).status == status(state)


@pytest.mark.parametrize("state", ["IN_THE_CHAIR", "COMPLETED", "LEFT"])
def test_only_a_waiting_walk_in_can_leave(shop, state):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state=state)

    with pytest.raises(wi.NotWaiting):
        wi.leave(walk_in, now=NOW)

    assert reload(walk_in).status == status(state)


# --- Undo: one step back, same day only ---------------------------------------------------------


def test_undo_takes_a_walk_in_from_the_chair_back_to_waiting(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("10:00"))

    wi.undo(walk_in, now=at("10:01"))

    assert reload(walk_in).status == status("WAITING")


def test_undo_takes_a_completed_walk_in_back_to_the_chair(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:00"))
    wi.complete(walk_in, now=at("10:30"))

    wi.undo(walk_in, now=at("10:31"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_undo_takes_a_walk_in_who_left_back_to_waiting(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.leave(walk_in, now=at("10:00"))

    wi.undo(walk_in, now=at("10:01"))

    assert reload(walk_in).status == status("WAITING")


def test_undo_goes_back_only_one_step_from_completed(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("10:00"))
    wi.complete(walk_in, now=at("10:30"))

    wi.undo(walk_in, now=at("10:31"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_a_walk_in_moved_back_to_waiting_from_the_chair_keeps_its_place_in_the_queue(shop):
    wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    second = wi.add("Second", shop.ben, shop.skin_fade, now=at("09:05"))
    wi.add("Third", shop.ali, shop.skin_fade, now=at("09:10"))
    wi.start(second, now=at("10:00"))

    wi.undo(second, now=at("10:01"))

    assert order(wi.waiting(now=at("10:02"))) == ["First", "Second", "Third"]


def test_a_walk_in_who_left_and_came_back_keeps_its_place_in_the_queue(shop):
    wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    second = wi.add("Second", shop.ali, shop.skin_fade, now=at("09:05"))
    wi.add("Third", shop.ali, shop.skin_fade, now=at("09:10"))
    wi.leave(second, now=at("10:00"))

    wi.undo(second, now=at("10:01"))

    assert order(wi.waiting(now=at("10:02"))) == ["First", "Second", "Third"]


def test_undo_of_a_completed_walk_in_late_on_the_same_day_is_allowed(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("23:00"))
    wi.complete(walk_in, now=at("23:30"))

    wi.undo(walk_in, now=local("2027-03-08", "23:59"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_undo_the_next_day_is_refused_for_a_completed_walk_in(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("23:00"))
    wi.complete(walk_in, now=at("23:30"))

    with pytest.raises(wi.CannotUndo):
        wi.undo(walk_in, now=local("2027-03-09", "00:00"))

    assert reload(walk_in).status == status("COMPLETED")


def test_undo_the_next_day_is_refused_for_a_walk_in_who_left(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.leave(walk_in, now=at("23:30"))

    with pytest.raises(wi.CannotUndo):
        wi.undo(walk_in, now=local("2027-03-09", "08:00"))

    assert reload(walk_in).status == status("LEFT")


def test_undo_the_next_day_is_refused_for_a_walk_in_still_in_the_chair(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("23:30"))

    with pytest.raises(wi.CannotUndo):
        wi.undo(walk_in, now=local("2027-03-09", "00:10"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_a_walk_in_still_in_the_chair_at_midnight_is_completed_on_the_next_read(shop):
    """Staff forgot to tap Completed: the Barber is free again the next morning."""
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("18:30"))
    tuesday = local("2027-03-09", "09:00")

    assert wi.in_the_chair(now=tuesday) == []
    stored = reload(walk_in)
    assert stored.status == status("COMPLETED")
    assert stored.finished_at < local("2027-03-09", "00:00")
    later = make_walk_in(shop.ali, shop.skin_fade, added_at=tuesday)
    wi.start(later, now=tuesday)
    assert reload(later).status == status("IN_THE_CHAIR")


def test_a_walk_in_from_yesterday_started_today_cannot_be_put_back_in_the_queue(shop):
    """Back to Waiting, it would be ended as a past day's Walk-in on the next read and vanish."""
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=at("23:50"))
    wi.start(walk_in, now=local("2027-03-09", "00:05"))

    with pytest.raises(wi.CannotUndo):
        wi.undo(walk_in, now=local("2027-03-09", "00:10"))

    assert reload(walk_in).status == status("IN_THE_CHAIR")


def test_a_walk_in_who_left_by_the_end_of_the_day_cannot_be_brought_back_the_next_day(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=at("18:00"))
    tuesday = local("2027-03-09", "08:00")
    wi.waiting(now=tuesday)  # the read after midnight marks the Walk-in Left

    with pytest.raises(wi.CannotUndo):
        wi.undo(walk_in, now=tuesday)

    assert reload(walk_in).status == status("LEFT")


def test_the_day_for_undo_is_the_shops_local_day_not_the_utc_day(shop):
    """Completed at 23:30 Berlin (22:30 UTC); at 00:10 Berlin it is still Monday in UTC (23:10),
    but it is the next day for the Shop, so undo is refused."""
    walk_in = make_walk_in(shop.ali, shop.skin_fade)
    wi.start(walk_in, now=at("23:00"))
    wi.complete(walk_in, now=at("23:30"))

    with pytest.raises(wi.CannotUndo):
        wi.undo(walk_in, now=local("2027-03-09", "00:10"))
