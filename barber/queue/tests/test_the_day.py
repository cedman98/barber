"""Spec section 6: the Queue is per day. Walk-ins still Waiting when the day ends (midnight in the
Shop's time zone, Europe/Berlin) become Left on the next read; no background job is needed.
"""

import pytest

from barber.queue.tests.support import at, local, make_walk_in, order, reload, status, wi

MONDAY_EVENING = at("18:00")


def test_a_walk_in_still_waiting_a_minute_before_midnight_stays_in_the_queue(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=MONDAY_EVENING)

    entries = wi.waiting(now=local("2027-03-08", "23:59"))

    assert [entry.walk_in.pk for entry in entries] == [walk_in.pk]
    assert reload(walk_in).status == status("WAITING")


def test_a_walk_in_still_waiting_at_midnight_in_berlin_becomes_left(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=MONDAY_EVENING)

    entries = wi.waiting(now=local("2027-03-09", "00:00"))

    assert entries == []
    assert reload(walk_in).status == status("LEFT")


def test_midnight_is_the_shops_midnight_not_utc_midnight(shop):
    """00:30 Tuesday in Berlin is 23:30 Monday in UTC: it is already the next day for the Shop."""
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=MONDAY_EVENING)

    wi.waiting(now=local("2027-03-09", "00:30"))

    assert reload(walk_in).status == status("LEFT")


def test_walk_ins_waiting_since_several_days_ago_become_left(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=local("2027-03-02", "12:00"))

    wi.waiting(now=local("2027-03-08", "09:00"))

    assert reload(walk_in).status == status("LEFT")


def test_yesterdays_walk_ins_do_not_appear_in_todays_queue_but_todays_do(shop):
    make_walk_in(shop.ali, shop.skin_fade, name="Yesterday", added_at=MONDAY_EVENING)
    make_walk_in(shop.ali, shop.skin_fade, name="Today", added_at=local("2027-03-09", "09:00"))

    assert order(wi.waiting(now=local("2027-03-09", "09:05"))) == ["Today"]


def test_yesterdays_walk_ins_do_not_delay_todays_estimates(shop):
    make_walk_in(shop.ali, shop.colour, name="Yesterday", added_at=MONDAY_EVENING)
    make_walk_in(shop.ali, shop.skin_fade, name="Today", added_at=local("2027-03-09", "11:00"))

    (entry,) = wi.waiting(now=local("2027-03-09", "11:05"))

    assert entry.estimated_start == local("2027-03-09", "11:05")


def test_walk_ins_waiting_since_yesterday_become_left_on_the_next_read_of_the_chair(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=MONDAY_EVENING)

    wi.in_the_chair(now=local("2027-03-09", "09:00"))

    assert reload(walk_in).status == status("LEFT")


def test_walk_ins_waiting_since_yesterday_become_left_when_a_new_walk_in_is_added(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=MONDAY_EVENING)

    wi.add("Today", shop.ali, shop.skin_fade, now=local("2027-03-09", "09:00"))

    assert reload(walk_in).status == status("LEFT")


def test_a_walk_in_in_the_chair_at_midnight_is_completed_not_left(shop):
    walk_in = make_walk_in(
        shop.ali,
        shop.skin_fade,
        state="IN_THE_CHAIR",
        added_at=MONDAY_EVENING,
        started_at=local("2027-03-08", "23:50"),
    )

    wi.waiting(now=local("2027-03-09", "09:00"))

    assert reload(walk_in).status == status("COMPLETED")


@pytest.mark.parametrize("state", ["COMPLETED", "LEFT"])
def test_finished_walk_ins_are_untouched_by_the_end_of_the_day(shop, state):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state=state, added_at=MONDAY_EVENING)

    wi.waiting(now=local("2027-03-09", "09:00"))

    assert reload(walk_in).status == status(state)


def test_reading_the_queue_on_the_same_day_never_makes_anyone_left(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=at("09:00"))

    wi.waiting(now=at("12:00"))
    wi.in_the_chair(now=at("12:00"))

    assert reload(walk_in).status == status("WAITING")


# --- Daylight-saving days (Europe/Berlin: 2027-03-28 has 23 hours, 2027-10-31 has 25) -----------


def test_a_walk_in_waiting_on_the_saturday_before_the_clocks_go_forward_is_left_at_midnight(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=local("2027-03-27", "20:00"))

    wi.waiting(now=local("2027-03-28", "00:00"))  # 23:00 UTC, still +01:00

    assert reload(walk_in).status == status("LEFT")


def test_on_the_day_the_clocks_go_forward_walk_ins_stay_until_that_days_midnight(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=local("2027-03-28", "10:00"))

    wi.waiting(now=local("2027-03-28", "23:59"))  # 21:59 UTC, +02:00

    assert reload(walk_in).status == status("WAITING")


def test_on_the_day_the_clocks_go_forward_walk_ins_are_left_at_the_next_midnight(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=local("2027-03-28", "10:00"))

    wi.waiting(now=local("2027-03-29", "00:00"))  # 22:00 UTC on the 28th

    assert reload(walk_in).status == status("LEFT")


def test_on_the_day_the_clocks_go_back_walk_ins_stay_until_that_days_midnight(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=local("2027-10-31", "10:00"))

    wi.waiting(now=local("2027-10-31", "23:59"))  # 22:59 UTC, +01:00

    assert reload(walk_in).status == status("WAITING")


def test_on_the_day_the_clocks_go_back_walk_ins_are_left_at_the_next_midnight(shop):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, added_at=local("2027-10-31", "10:00"))

    wi.waiting(now=local("2027-11-01", "00:00"))  # 23:00 UTC on the 31st

    assert reload(walk_in).status == status("LEFT")
