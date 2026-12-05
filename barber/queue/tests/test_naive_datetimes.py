"""A naive datetime is no moment at all: every Queue function given one as ``now`` refuses it with
ValueError and changes nothing, as the booking functions do."""

import datetime

import pytest

from barber.queue.tests.support import at, make_walk_in, queue_models, reload, status, wi

NAIVE_NOW = datetime.datetime(2027, 3, 8, 11, 0)

CALLS = {
    "add": lambda shop, w: wi.add("Jonas", shop.ali, shop.skin_fade, now=NAIVE_NOW),
    "waiting": lambda shop, w: wi.waiting(now=NAIVE_NOW),
    "in_the_chair": lambda shop, w: wi.in_the_chair(now=NAIVE_NOW),
    "move_up": lambda shop, w: wi.move_up(w, now=NAIVE_NOW),
    "move_down": lambda shop, w: wi.move_down(w, now=NAIVE_NOW),
    "change_barber": lambda shop, w: wi.change_barber(w, shop.ben, now=NAIVE_NOW),
    "start": lambda shop, w: wi.start(w, now=NAIVE_NOW),
    "complete": lambda shop, w: wi.complete(w, now=NAIVE_NOW),
    "leave": lambda shop, w: wi.leave(w, now=NAIVE_NOW),
    "undo": lambda shop, w: wi.undo(w, now=NAIVE_NOW),
    "anonymise": lambda shop, w: wi.anonymise(now=NAIVE_NOW),
}


@pytest.mark.parametrize("call", CALLS.values(), ids=CALLS.keys())
def test_a_naive_now_is_refused_and_changes_nothing(shop, call):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=at("10:00"))

    with pytest.raises(ValueError):
        call(shop, walk_in)

    assert queue_models.WalkIn.objects.count() == 1
    kept = reload(walk_in)
    assert (kept.status, kept.barber) == (status("WAITING"), shop.ali)
