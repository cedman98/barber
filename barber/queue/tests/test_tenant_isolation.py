"""Spec section 8 and ADR-0005 / ADR-0007: one Shop's Queue never sees or affects another's.

``shop`` is Shop A and the current Shop. ``other_shop`` is Shop B, an identical Shop whose Barbers
have the same names, Rota and Services. Another Shop's Barber, Service or Walk-in fails closed
with ``WrongShop``.
"""

import pytest

from barber.booking.tests.factories import make_appointment, make_closure
from barber.booking.tests.helpers import av
from barber.queue.tests.support import (
    at,
    estimates,
    local,
    make_walk_in,
    order,
    queue_models,
    reload,
    status,
    wi,
)
from barber.tenancy.context import shop_context

NOW = at("11:00")


def count_in(world):
    with shop_context(world.shop):
        return queue_models.WalkIn.objects.count()


# --- What Shop A sees ---------------------------------------------------------------------------


def test_another_shops_waiting_walk_ins_are_not_in_this_shops_queue(shop, other_shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Mine", added_at=at("10:00"))
    make_walk_in(other_shop.ali, other_shop.skin_fade, name="Theirs", added_at=at("10:01"))

    assert order(wi.waiting(now=NOW)) == ["Mine"]


def test_another_shops_walk_in_in_the_chair_is_not_listed_in_this_shops_chairs(shop, other_shop):
    make_walk_in(other_shop.ali, other_shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:50"))

    assert wi.in_the_chair(now=NOW) == []


def test_another_shops_queue_does_not_delay_this_shops_estimates(shop, other_shop):
    make_walk_in(other_shop.ali, other_shop.colour, name="Theirs", added_at=at("10:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Mine", added_at=at("10:30"))

    assert estimates(wi.waiting(now=NOW)) == {"Mine": at("11:00")}


def test_another_shops_walk_in_in_the_chair_does_not_delay_this_shops_estimates(shop, other_shop):
    make_walk_in(other_shop.ali, other_shop.colour, state="IN_THE_CHAIR", started_at=at("10:30"))
    make_walk_in(shop.ali, shop.skin_fade, name="Mine", added_at=at("10:40"))

    assert estimates(wi.waiting(now=NOW)) == {"Mine": at("11:00")}


def test_another_shops_appointments_do_not_move_this_shops_estimates(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("11:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Mine", added_at=at("10:30"))

    assert estimates(wi.waiting(now=NOW)) == {"Mine": at("11:00")}


def test_another_shops_closure_does_not_move_this_shops_estimates(shop, other_shop):
    make_closure(other_shop.shop, at("10:00"), at("13:00"))
    make_walk_in(shop.ali, shop.skin_fade, name="Mine", added_at=at("10:30"))

    assert estimates(wi.waiting(now=NOW)) == {"Mine": at("11:00")}


# --- What Shop A can do -------------------------------------------------------------------------


def test_another_shops_walk_in_in_the_chair_does_not_make_this_shops_barber_busy(shop, other_shop):
    make_walk_in(other_shop.ali, other_shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:50"))
    mine = make_walk_in(shop.ali, shop.skin_fade)

    wi.start(mine, now=NOW)

    assert reload(mine).status == status("IN_THE_CHAIR")


def test_another_shops_appointment_does_not_make_a_squeeze_in_for_this_shop(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("11:15"))
    mine = make_walk_in(shop.ali, shop.skin_fade)

    wi.start(mine, now=NOW)

    assert reload(mine).squeeze_in is False


def test_moving_a_walk_in_never_reorders_another_shops_queue(shop, other_shop):
    make_walk_in(shop.ali, shop.skin_fade, name="A first", added_at=at("10:00"))
    make_walk_in(other_shop.ali, other_shop.skin_fade, name="B first", added_at=at("10:01"))
    a_second = make_walk_in(shop.ali, shop.skin_fade, name="A second", added_at=at("10:02"))
    make_walk_in(other_shop.ali, other_shop.skin_fade, name="B second", added_at=at("10:03"))

    wi.move_up(a_second, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["A second", "A first"]
    with shop_context(other_shop.shop):
        assert order(wi.waiting(now=NOW)) == ["B first", "B second"]


def test_a_walk_in_never_swaps_places_with_another_shops_walk_in_when_moved(shop, other_shop):
    """Shop B's Walk-in sits between Shop A's two in time; moving A's last one up is a swap with
    A's first, not with B's."""
    a_first = make_walk_in(shop.ali, shop.skin_fade, name="A first", added_at=at("10:00"))
    b_between = make_walk_in(other_shop.ali, other_shop.skin_fade, name="B", added_at=at("10:01"))
    a_second = make_walk_in(shop.ali, shop.skin_fade, name="A second", added_at=at("10:02"))
    before = reload(b_between).position

    wi.move_up(a_second, now=NOW)
    wi.move_down(reload(a_second), now=NOW)

    assert reload(b_between).position == before
    assert order(wi.waiting(now=NOW)) == ["A first", "A second"]
    assert reload(a_first).status == status("WAITING")


def test_adding_a_walk_in_in_one_shop_leaves_the_other_shops_queue_unchanged(shop, other_shop):
    make_walk_in(other_shop.ali, other_shop.skin_fade, name="Theirs", added_at=at("10:00"))

    wi.add("Mine", shop.ali, shop.skin_fade, now=NOW)

    with shop_context(other_shop.shop):
        assert order(wi.waiting(now=NOW)) == ["Theirs"]
    assert count_in(other_shop) == 1


def test_the_end_of_the_day_in_one_shop_does_not_touch_another_shops_waiting_walk_ins(
    shop, other_shop
):
    theirs = make_walk_in(other_shop.ali, other_shop.skin_fade, name="Theirs", added_at=at("18:00"))

    wi.waiting(now=local("2027-03-09", "09:00"))  # Shop A reads the next morning

    assert reload(theirs).status == status("WAITING")


# --- Another Shop's Barber, Service or Walk-in fails closed -------------------------------------


def test_adding_a_walk_in_for_another_shops_barber_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        wi.add("Jonas", other_shop.ali, shop.skin_fade, now=NOW)

    assert (count_in(shop), count_in(other_shop)) == (0, 0)


def test_adding_a_walk_in_for_another_shops_service_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        wi.add("Jonas", shop.ali, other_shop.skin_fade, now=NOW)

    assert (count_in(shop), count_in(other_shop)) == (0, 0)


def test_adding_a_walk_in_for_another_shops_barber_and_service_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        wi.add("Jonas", other_shop.ali, other_shop.skin_fade, now=NOW)

    assert (count_in(shop), count_in(other_shop)) == (0, 0)


def test_changing_to_another_shops_barber_raises_wrong_shop_and_changes_nothing(shop, other_shop):
    mine = make_walk_in(shop.ali, shop.skin_fade)

    with pytest.raises(av.WrongShop):
        wi.change_barber(mine, other_shop.ben, now=NOW)

    assert reload(mine).barber == shop.ali


@pytest.mark.parametrize(
    "action",
    [
        pytest.param(lambda w: wi.start(w, now=NOW), id="start"),
        pytest.param(lambda w: wi.leave(w, now=NOW), id="leave"),
        pytest.param(lambda w: wi.move_up(w, now=NOW), id="move_up"),
        pytest.param(lambda w: wi.move_down(w, now=NOW), id="move_down"),
        pytest.param(lambda w: wi.change_barber(w, w.barber, now=NOW), id="change_barber"),
    ],
)
def test_acting_on_another_shops_waiting_walk_in_raises_wrong_shop_and_changes_nothing(
    shop, other_shop, action
):
    theirs = make_walk_in(other_shop.ali, other_shop.skin_fade, name="Theirs", added_at=at("10:00"))

    with pytest.raises(av.WrongShop):
        action(theirs)

    assert reload(theirs).status == status("WAITING")


def test_completing_another_shops_walk_in_raises_wrong_shop_and_changes_nothing(shop, other_shop):
    theirs = make_walk_in(
        other_shop.ali, other_shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:30")
    )

    with pytest.raises(av.WrongShop):
        wi.complete(theirs, now=NOW)

    assert reload(theirs).status == status("IN_THE_CHAIR")


def test_undoing_another_shops_walk_in_raises_wrong_shop_and_changes_nothing(shop, other_shop):
    theirs = make_walk_in(
        other_shop.ali, other_shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:30")
    )

    with pytest.raises(av.WrongShop):
        wi.undo(theirs, now=NOW)

    assert reload(theirs).status == status("IN_THE_CHAIR")
