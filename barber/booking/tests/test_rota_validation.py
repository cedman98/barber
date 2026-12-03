"""Rota validation when saved (spec section 3; example 28).

Every Rota interval must lie entirely within one Opening Hours interval of that weekday, and the
intervals of one Barber's pattern on the same weekday must not overlap. ``full_clean()`` is the
check; the factories save rows without it so tests can set things up freely.
"""

import datetime
from contextlib import contextmanager

import pytest
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError

from barber.booking.tests.factories import make_barber, make_rota
from barber.booking.tests.helpers import booking, shops, t
from barber.shops.tests.factories import OpeningHoursFactory

MONDAY, TUESDAY, SATURDAY, SUNDAY = 0, 1, 5, 6


# A rejection must be about the interval itself: on its hours or weekday, or a whole-object
# error. An error on "pattern" or "shop" would mean the test built the interval wrongly.
INTERVAL_ERROR_KEYS = {"start", "end", "weekday", NON_FIELD_ERRORS}


@contextmanager
def rejected_because_of_the_interval():
    with pytest.raises(ValidationError) as caught:
        yield
    error = caught.value
    assert hasattr(error, "error_dict"), f"expected errors keyed by field, got {error!r}"
    assert set(error.message_dict), "the ValidationError carries no message"
    assert set(error.message_dict) <= INTERVAL_ERROR_KEYS, error.message_dict


def interval(shop, pattern, weekday, start, end):
    """An unsaved Rota interval, as a Shop's staff form would submit it."""
    return booking.RotaInterval(
        shop=shop.shop, pattern=pattern, weekday=weekday, start=t(start), end=t(end)
    )


def test_a_rota_interval_starting_before_opening_time_is_rejected(shop):
    """Example 28: Saturday 08:00-12:00, but Opening Hours start at 09:00."""
    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, SATURDAY, "08:00", "12:00").full_clean()


def test_a_rota_interval_ending_after_closing_time_is_rejected(shop):
    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, SATURDAY, "18:00", "19:01").full_clean()


def test_a_rota_interval_on_a_day_the_shop_is_closed_is_rejected(shop):
    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, SUNDAY, "10:00", "12:00").full_clean()


def test_a_rota_interval_matching_the_opening_hours_exactly_is_accepted(shop):
    interval(shop, shop.ali_pattern, SATURDAY, "09:00", "19:00").full_clean()


def test_a_rota_interval_inside_the_opening_hours_is_accepted(shop):
    interval(shop, shop.ali_pattern, SATURDAY, "10:00", "12:00").full_clean()


def test_a_rota_interval_may_not_bridge_a_gap_between_two_opening_hours_intervals(shop):
    """Saturday is open 09:00-13:00 and 14:00-19:00; 12:00-15:00 is not within one of them."""
    shops.OpeningHours.objects.filter(weekday=SATURDAY).update(closes=t("13:00"))
    OpeningHoursFactory(shop=shop.shop, weekday=SATURDAY, opens=t("14:00"), closes=t("19:00"))

    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, SATURDAY, "12:00", "15:00").full_clean()


def test_a_rota_interval_may_not_span_two_touching_opening_hours_intervals(shop):
    """Opening Hours 09:00-13:00 and 13:00-19:00 touch, but are still two intervals."""
    shops.OpeningHours.objects.filter(weekday=SATURDAY).update(closes=t("13:00"))
    OpeningHoursFactory(shop=shop.shop, weekday=SATURDAY, opens=t("13:00"), closes=t("19:00"))

    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, SATURDAY, "12:00", "14:00").full_clean()


def test_a_rota_interval_inside_one_of_two_opening_hours_intervals_is_accepted(shop):
    shops.OpeningHours.objects.filter(weekday=SATURDAY).update(closes=t("13:00"))
    OpeningHoursFactory(shop=shop.shop, weekday=SATURDAY, opens=t("14:00"), closes=t("19:00"))

    interval(shop, shop.ali_pattern, SATURDAY, "14:00", "18:00").full_clean()


def test_an_interval_overlapping_another_on_the_same_weekday_and_pattern_is_rejected(shop):
    """Ali's Monday has 10:00-14:00 and 15:00-19:00."""
    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, MONDAY, "12:00", "13:00").full_clean()


def test_an_interval_overlapping_the_start_of_another_is_rejected(shop):
    with rejected_because_of_the_interval():
        interval(shop, shop.ali_pattern, MONDAY, "14:30", "15:30").full_clean()


def test_an_interval_that_touches_another_is_accepted_because_intervals_are_half_open(shop):
    """The break 14:00-15:00 can be filled exactly."""
    interval(shop, shop.ali_pattern, MONDAY, "14:00", "15:00").full_clean()


def test_an_existing_interval_does_not_overlap_itself_when_checked_again(shop):
    existing = booking.RotaInterval.objects.get(
        pattern=shop.ali_pattern, weekday=MONDAY, start=t("10:00")
    )

    existing.full_clean()


def test_the_same_hours_in_a_later_pattern_for_the_same_barber_are_accepted(shop):
    """Example 29: the pattern from 2027-03-15 overlaps the old Monday but is another pattern."""
    new_pattern = make_rota(shop.ali, {}, starts_on=datetime.date(2027, 3, 15))

    interval(shop, new_pattern, MONDAY, "12:00", "19:00").full_clean()


def test_intervals_of_different_barbers_may_overlap(shop):
    cem = make_barber(shop.shop, "Cem", 3)
    pattern = make_rota(cem, {})

    interval(shop, pattern, MONDAY, "10:00", "14:00").full_clean()


def test_intervals_on_different_weekdays_do_not_overlap(shop):
    interval(shop, shop.ali_pattern, SATURDAY, "10:00", "14:00").full_clean()
    interval(shop, shop.ali_pattern, TUESDAY, "14:00", "15:00").full_clean()
