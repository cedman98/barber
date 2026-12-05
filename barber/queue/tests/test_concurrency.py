"""Two staff members acting at the same moment (real threads, real committed transactions).

A Barber has at most one Walk-in In the Chair (spec section 3), even when two counter devices
tap "start" at the same instant.
"""

import pytest

from barber.booking.tests.helpers import run_together
from barber.queue.tests.support import at, make_walk_in, queue_models, status, wi

NOW = at("11:00")


def in_the_chair_count(barber):
    return queue_models.WalkIn.objects.filter(barber=barber, status=status("IN_THE_CHAIR")).count()


@pytest.mark.django_db(transaction=True)
def test_two_staff_starting_two_walk_ins_for_the_same_barber_at_once_leave_one_in_the_chair(shop):
    first = make_walk_in(shop.ali, shop.skin_fade, name="First")
    second = make_walk_in(shop.ali, shop.skin_fade, name="Second")

    results = run_together(
        shop.shop,
        [lambda: wi.start(first, now=NOW), lambda: wi.start(second, now=NOW)],
    )

    busy = [r for r in results if isinstance(r, wi.BarberBusy)]
    assert len(busy) == 1, results
    assert in_the_chair_count(shop.ali) == 1


@pytest.mark.django_db(transaction=True)
def test_five_staff_starting_five_walk_ins_for_the_same_barber_at_once_leave_exactly_one(shop):
    walk_ins = [make_walk_in(shop.ali, shop.skin_fade, name=f"W{n}") for n in range(5)]

    results = run_together(shop.shop, [lambda w=w: wi.start(w, now=NOW) for w in walk_ins])

    assert sum(isinstance(r, wi.BarberBusy) for r in results) == 4, results
    assert in_the_chair_count(shop.ali) == 1


@pytest.mark.django_db(transaction=True)
def test_two_staff_starting_the_same_walk_in_at_once_start_it_only_once(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade)

    results = run_together(
        shop.shop,
        [lambda: wi.start(walk_in, now=NOW), lambda: wi.start(walk_in, now=NOW)],
    )

    losers = [r for r in results if isinstance(r, (wi.NotWaiting, wi.BarberBusy))]
    assert len(losers) == 1, results
    assert in_the_chair_count(shop.ali) == 1


@pytest.mark.django_db(transaction=True)
def test_two_staff_starting_walk_ins_for_different_barbers_at_once_both_succeed(shop):
    for_ali = make_walk_in(shop.ali, shop.skin_fade, name="For Ali")
    for_ben = make_walk_in(shop.ben, shop.skin_fade, name="For Ben")

    results = run_together(
        shop.shop,
        [lambda: wi.start(for_ali, now=NOW), lambda: wi.start(for_ben, now=NOW)],
    )

    assert not [r for r in results if isinstance(r, BaseException)], results
    assert (in_the_chair_count(shop.ali), in_the_chair_count(shop.ben)) == (1, 1)


@pytest.mark.django_db(transaction=True)
def test_two_walk_ins_added_at_the_same_moment_both_join_the_queue_in_distinct_places(shop):
    results = run_together(
        shop.shop,
        [
            lambda: wi.add("One", shop.ali, shop.skin_fade, now=NOW),
            lambda: wi.add("Two", shop.ben, shop.skin_fade, now=NOW),
        ],
    )

    assert not [r for r in results if isinstance(r, BaseException)], results
    assert len({r.position for r in results}) == 2
    assert queue_models.WalkIn.objects.count() == 2
