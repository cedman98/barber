"""OpeningHours: closes after opens, and no overlaps within a Shop's weekday."""

import datetime

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from barber.shops.models import OpeningHours
from barber.shops.tests.factories import OpeningHoursFactory
from barber.tenancy.context import shop_context

MONDAY, TUESDAY = 0, 1


def t(hour, minute=0):
    return datetime.time(hour, minute)


def hours(shop, weekday, opens, closes):
    """An unsaved OpeningHours row for the Shop."""
    return OpeningHours(shop=shop, weekday=weekday, opens=opens, closes=closes)


def test_weekdays_run_from_monday_zero_to_sunday_six():
    assert [(d.value, d.name.capitalize()) for d in OpeningHours.Weekday] == [
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    ]


@pytest.mark.parametrize(
    ("opens", "closes"),
    [(t(18), t(18)), (t(18), t(9))],
    ids=["closes_when_it_opens", "closes_before_it_opens"],
)
def test_database_refuses_hours_that_do_not_close_after_they_open(shop_a, opens, closes):
    with shop_context(shop_a), pytest.raises(IntegrityError), transaction.atomic():
        OpeningHours.objects.create(weekday=MONDAY, opens=opens, closes=closes)


def test_hours_that_close_after_they_open_are_saved(shop_a):
    with shop_context(shop_a):
        row = OpeningHours.objects.create(weekday=MONDAY, opens=t(9), closes=t(18))

    assert OpeningHours.unscoped.get(pk=row.pk).closes == t(18)


def test_lunch_break_means_two_rows_on_the_same_weekday(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(13))
    afternoon = hours(shop_a, MONDAY, t(14), t(18))

    afternoon.full_clean()  # no error


def test_hours_overlapping_the_start_of_another_row_are_rejected(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(13))

    with pytest.raises(ValidationError):
        hours(shop_a, MONDAY, t(8), t(10)).full_clean()


def test_hours_overlapping_the_end_of_another_row_are_rejected(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(13))

    with pytest.raises(ValidationError):
        hours(shop_a, MONDAY, t(12), t(15)).full_clean()


def test_hours_inside_another_row_are_rejected(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(18))

    with pytest.raises(ValidationError):
        hours(shop_a, MONDAY, t(11), t(12)).full_clean()


def test_hours_around_another_row_are_rejected(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(11), closes=t(12))

    with pytest.raises(ValidationError):
        hours(shop_a, MONDAY, t(9), t(18)).full_clean()


def test_identical_hours_on_the_same_weekday_are_rejected(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(18))

    with pytest.raises(ValidationError):
        hours(shop_a, MONDAY, t(9), t(18)).full_clean()


def test_hours_that_start_exactly_when_the_previous_ones_close_are_allowed(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(13))

    hours(shop_a, MONDAY, t(13), t(18)).full_clean()  # no error


def test_hours_that_close_exactly_when_the_next_ones_open_are_allowed(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(13), closes=t(18))

    hours(shop_a, MONDAY, t(9), t(13)).full_clean()  # no error


def test_same_times_on_a_different_weekday_are_allowed(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(18))

    hours(shop_a, TUESDAY, t(9), t(18)).full_clean()  # no error


def test_another_shops_hours_never_count_as_an_overlap(shop_a, shop_b):
    OpeningHoursFactory(shop=shop_b, weekday=MONDAY, opens=t(9), closes=t(18))

    hours(shop_a, MONDAY, t(9), t(18)).full_clean()  # no error


def test_saved_row_does_not_overlap_itself_when_validated_again(shop_a):
    row = OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(18))

    row.full_clean()  # no error


def test_editing_a_row_to_overlap_a_sibling_is_rejected(shop_a):
    OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(9), closes=t(13))
    afternoon = OpeningHoursFactory(shop=shop_a, weekday=MONDAY, opens=t(14), closes=t(18))

    afternoon.opens = t(12)

    with pytest.raises(ValidationError):
        afternoon.full_clean()
