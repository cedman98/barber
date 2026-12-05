"""Spec section 3: Queue order, moving up and down, starting out of turn, one Walk-in per chair."""

import pytest

from barber.queue.tests.support import at, make_walk_in, order, reload, status, wi

NOW = at("10:00")


def three_in_the_queue(shop):
    first = wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    second = wi.add("Second", shop.ali, shop.skin_fade, now=at("09:05"))
    third = wi.add("Third", shop.ali, shop.skin_fade, now=at("09:10"))
    return first, second, third


def test_the_queue_is_ordered_by_the_time_walk_ins_were_added(shop):
    three_in_the_queue(shop)

    assert order(wi.waiting(now=NOW)) == ["First", "Second", "Third"]


def test_moving_a_walk_in_up_swaps_it_with_the_one_before(shop):
    _, _, third = three_in_the_queue(shop)

    wi.move_up(third, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["First", "Third", "Second"]


def test_moving_a_walk_in_down_swaps_it_with_the_one_after(shop):
    first, _, _ = three_in_the_queue(shop)

    wi.move_down(first, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["Second", "First", "Third"]


def test_moving_the_first_walk_in_up_changes_nothing(shop):
    first, _, _ = three_in_the_queue(shop)

    wi.move_up(first, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["First", "Second", "Third"]


def test_moving_the_last_walk_in_down_changes_nothing(shop):
    _, _, third = three_in_the_queue(shop)

    wi.move_down(third, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["First", "Second", "Third"]


def test_moving_a_walk_in_to_the_top_by_moving_up_twice(shop):
    _, _, third = three_in_the_queue(shop)

    wi.move_up(third, now=NOW)
    wi.move_up(reload(third), now=NOW)

    assert order(wi.waiting(now=NOW)) == ["Third", "First", "Second"]


def test_moving_swaps_with_the_neighbour_in_the_shops_queue_even_for_another_barber(shop):
    for_ali = wi.add("For Ali", shop.ali, shop.skin_fade, now=at("09:00"))
    for_ben = wi.add("For Ben", shop.ben, shop.skin_fade, now=at("09:05"))

    wi.move_down(for_ali, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["For Ben", "For Ali"]
    assert for_ben.pk != for_ali.pk


def test_moving_skips_over_a_walk_in_who_is_in_the_chair(shop):
    first = wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    middle = wi.add("Middle", shop.ben, shop.skin_fade, now=at("09:05"))
    last = wi.add("Last", shop.ali, shop.skin_fade, now=at("09:10"))
    wi.start(middle, now=NOW)

    wi.move_up(last, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["Last", "First"]
    assert reload(first).status == status("WAITING")


def test_moving_a_walk_in_does_not_change_its_status_or_barber(shop):
    _, second, _ = three_in_the_queue(shop)

    wi.move_up(second, now=NOW)

    moved = reload(second)
    assert (moved.status, moved.barber) == (status("WAITING"), shop.ali)


# --- Starting out of turn ------------------------------------------------------------------------


def test_a_walk_in_who_is_not_first_in_line_can_be_started_without_a_warning(shop):
    _, _, third = three_in_the_queue(shop)

    wi.start(third, now=NOW)

    assert reload(third).status == status("IN_THE_CHAIR")


def test_starting_a_walk_in_out_of_turn_leaves_the_others_waiting_in_order(shop):
    _, _, third = three_in_the_queue(shop)

    wi.start(third, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["First", "Second"]


def test_a_walk_in_is_not_marked_as_a_squeeze_in_just_for_being_out_of_turn(shop):
    _, second, _ = three_in_the_queue(shop)

    wi.start(second, now=NOW)

    assert reload(second).squeeze_in is False


# --- One chair per Barber ------------------------------------------------------------------------


def test_a_barber_cannot_start_a_second_walk_in_while_one_is_in_the_chair(shop):
    first, second, _ = three_in_the_queue(shop)
    wi.start(first, now=at("10:00"))

    with pytest.raises(wi.BarberBusy):
        wi.start(second, now=at("10:05"))

    assert reload(second).status == status("WAITING")


def test_a_barber_can_start_the_next_walk_in_once_the_first_is_completed(shop):
    first, second, _ = three_in_the_queue(shop)
    wi.start(first, now=at("10:00"))
    wi.complete(first, now=at("10:30"))

    wi.start(second, now=at("10:31"))

    assert reload(second).status == status("IN_THE_CHAIR")


def test_a_walk_in_in_the_chair_who_has_overrun_still_keeps_the_barber_busy(shop):
    first, second, _ = three_in_the_queue(shop)
    wi.start(first, now=at("10:00"))  # 30 minutes, long over by 11:00

    with pytest.raises(wi.BarberBusy):
        wi.start(second, now=at("11:00"))


def test_one_barber_being_busy_does_not_stop_another_barber_starting(shop):
    busy = wi.add("Busy", shop.ali, shop.skin_fade, now=at("09:00"))
    other = wi.add("Other", shop.ben, shop.skin_fade, now=at("09:05"))
    wi.start(busy, now=at("10:00"))

    wi.start(other, now=at("10:01"))

    assert reload(other).status == status("IN_THE_CHAIR")


def test_a_walk_in_who_left_does_not_keep_the_barber_busy(shop):
    first = make_walk_in(shop.ali, shop.skin_fade, name="Gone", state="LEFT")
    second = wi.add("Next", shop.ali, shop.skin_fade, now=at("09:05"))

    wi.start(second, now=NOW)

    assert reload(first).status == status("LEFT")
    assert reload(second).status == status("IN_THE_CHAIR")


def test_undoing_the_walk_in_in_the_chair_frees_the_barber(shop):
    first, second, _ = three_in_the_queue(shop)
    wi.start(first, now=at("10:00"))
    wi.undo(first, now=at("10:01"))

    wi.start(second, now=at("10:02"))

    assert reload(second).status == status("IN_THE_CHAIR")


def test_undoing_a_completed_walk_in_makes_the_barber_busy_again(shop):
    first, second, _ = three_in_the_queue(shop)
    wi.start(first, now=at("10:00"))
    wi.complete(first, now=at("10:30"))
    wi.undo(first, now=at("10:31"))

    with pytest.raises(wi.BarberBusy):
        wi.start(second, now=at("10:32"))


def test_a_walk_in_cannot_be_taken_back_to_the_chair_while_the_barber_serves_another(shop):
    """Undoing Completed would put a second Walk-in In the Chair for the same Barber."""
    first = wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    second = wi.add("Second", shop.ali, shop.skin_fade, now=at("09:05"))
    wi.start(first, now=at("10:00"))
    wi.complete(first, now=at("10:30"))
    wi.start(second, now=at("10:31"))

    with pytest.raises((wi.BarberBusy, wi.CannotUndo)):
        wi.undo(first, now=at("10:32"))

    assert reload(first).status == status("COMPLETED")
