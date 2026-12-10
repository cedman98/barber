"""The day on the Counter Screen: one column per Barber (docs/specs/counter.md, section 2).

A column exists for each Barber who works that day (Rota) or has Appointments or Walk-ins that day,
in Display Order. Each shows the Barber's Rota intervals (local times), Closures, Absences, the
non-Cancelled Appointments by start, and the Walk-in In the Chair.

Fixture Shop: Ali (Display Order 1) works Monday to Friday 10:00-14:00 and 15:00-19:00, Ben
(Display Order 2) works Monday to Saturday 09:00-17:00. Monday is 2027-03-08, Saturday 2027-03-13.
"""

import datetime

import pytest

from barber.booking.tests.factories import (
    make_absence,
    make_appointment,
    make_barber,
    make_closure,
    make_rota,
)
from barber.booking.tests.helpers import MON, NOW, SAT, TUE, at, av, local
from barber.queue.tests.support import make_walk_in


def columns(day=MON, now=NOW):
    return av.day_view(day, now=now)


def names(day=MON, now=NOW):
    return [column.barber.name for column in columns(day, now)]


def column_of(barber, day=MON, now=NOW):
    return next(column for column in columns(day, now) if column.barber == barber)


def hm(value):
    return value.strftime("%H:%M")


def spans(pairs):
    return [(hm(start), hm(end)) for start, end in pairs]


# --- Who gets a column ----------------------------------------------------------------------------


def test_every_barber_who_works_that_day_has_a_column(shop):
    assert names(MON) == ["Ali", "Ben"]


def test_a_barber_who_does_not_work_that_day_has_no_column(shop):
    assert names(SAT) == ["Ben"]  # Ali works Monday to Friday only


def test_columns_follow_the_display_order_not_the_alphabet_or_creation_order(shop):
    first = make_barber(shop.shop, "Zoe", 0)
    make_rota(first, {0: [("09:00", "12:00")]})

    assert names(MON) == ["Zoe", "Ali", "Ben"]


def test_a_barber_who_is_off_but_has_an_appointment_that_day_still_has_a_column(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT))  # Ali is not on the Saturday Rota

    ali = column_of(shop.ali, SAT)

    assert names(SAT) == ["Ali", "Ben"]
    assert ali.intervals == []
    assert len(ali.appointments) == 1


def test_a_barber_who_is_off_but_has_a_walk_in_that_day_still_has_a_column(shop):
    make_walk_in(shop.ali, shop.skin_fade, added_at=at("11:00", SAT))

    assert names(SAT, now=at("12:00", SAT)) == ["Ali", "Ben"]


def test_a_walk_in_of_another_day_gives_an_off_barber_no_column(shop):
    make_walk_in(shop.ali, shop.skin_fade, added_at=at("11:00", MON))

    assert names(SAT) == ["Ben"]


def test_a_barber_who_has_left_has_no_column(shop):
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 1))

    assert names(MON) == ["Ben"]


def test_a_barber_who_has_left_still_has_a_column_for_a_day_with_an_appointment(shop):
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 1))
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert names(MON) == ["Ali", "Ben"]


def test_a_barber_is_shown_on_their_last_working_day_but_not_from_the_leaving_date(shop):
    shop.set_leaving_date(shop.ali, MON)

    assert names(MON) == ["Ben"]
    assert names(datetime.date(2027, 3, 5)) == ["Ali", "Ben"]


def test_a_day_nobody_works_and_nothing_is_booked_has_no_columns(shop):
    assert names(datetime.date(2027, 3, 14)) == []  # Sunday


def test_a_barber_with_two_reasons_to_be_shown_has_only_one_column(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)
    make_walk_in(shop.ben, shop.skin_fade, added_at=at("09:30"))

    assert names(MON) == ["Ali", "Ben"]


# --- Rota intervals -------------------------------------------------------------------------------


def test_a_column_shows_the_rota_intervals_as_local_times(shop):
    assert spans(column_of(shop.ali).intervals) == [("10:00", "14:00"), ("15:00", "19:00")]
    assert spans(column_of(shop.ben).intervals) == [("09:00", "17:00")]


def test_rota_intervals_stay_local_in_summer_time(shop):
    summer_monday = datetime.date(2027, 3, 29)  # UTC+2: 10:00 local is 08:00 UTC

    assert spans(column_of(shop.ali, summer_monday).intervals) == [
        ("10:00", "14:00"),
        ("15:00", "19:00"),
    ]


def test_the_rota_pattern_in_effect_on_the_day_is_shown(shop):
    make_rota(shop.ali, {0: [("12:00", "16:00")]}, starts_on=datetime.date(2027, 3, 15))

    assert spans(column_of(shop.ali, MON).intervals)[0] == ("10:00", "14:00")
    assert spans(column_of(shop.ali, datetime.date(2027, 3, 15)).intervals) == [("12:00", "16:00")]


def test_the_daylight_saving_day_shows_its_rota_in_local_wall_clock_times(dst_shop):
    spring_sunday = datetime.date(2027, 3, 28)

    [column] = av.day_view(spring_sunday, now=local(datetime.date(2027, 3, 20), "08:00"))

    assert spans(column.intervals) == [("01:00", "04:00")]


# --- Closures and Absences ------------------------------------------------------------------------


def test_a_closure_is_shown_in_every_column(shop):
    make_closure(shop.shop, at("12:00"), at("13:00"))

    assert [len(column.closures) for column in columns(MON)] == [1, 1]


def test_a_closure_of_another_day_is_not_shown(shop):
    make_closure(shop.shop, at("12:00", TUE), at("13:00", TUE))

    assert [len(column.closures) for column in columns(MON)] == [0, 0]


def test_a_closure_that_runs_into_the_day_from_the_night_before_is_shown(shop):
    make_closure(shop.shop, at("22:00", datetime.date(2027, 3, 7)), at("01:00", MON))

    assert [len(column.closures) for column in columns(MON)] == [1, 1]


def test_an_absence_is_shown_only_in_its_barbers_column(shop):
    make_absence(shop.ali, at("16:00"), at("18:00"))

    assert len(column_of(shop.ali).absences) == 1
    assert len(column_of(shop.ben).absences) == 0


def test_an_absence_of_another_day_is_not_shown(shop):
    make_absence(shop.ali, at("16:00", TUE), at("18:00", TUE))

    assert column_of(shop.ali, MON).absences == []


def test_a_barber_absent_all_day_still_has_a_column_because_the_rota_says_they_work(shop):
    make_absence(shop.ali, at("10:00"), at("19:00"))

    assert names(MON) == ["Ali", "Ben"]


# --- Appointments ---------------------------------------------------------------------------------


def test_appointments_are_listed_by_start_whatever_the_order_they_were_made(shop):
    late = make_appointment(shop.ali, shop.skin_fade, at("16:00"))
    early = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    middle = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    assert list(column_of(shop.ali).appointments) == [early, middle, late]


def test_cancelled_appointments_are_not_listed(shop):
    kept = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="CANCELLED")

    assert list(column_of(shop.ali).appointments) == [kept]


def test_completed_and_no_show_appointments_are_listed_with_their_status(shop):
    done = make_appointment(shop.ali, shop.skin_fade, at("10:00"), status="COMPLETED")
    missed = make_appointment(shop.ali, shop.skin_fade, at("11:00"), status="NO_SHOW")

    assert list(column_of(shop.ali).appointments) == [done, missed]


def test_each_barbers_appointments_are_in_their_own_column(shop):
    ali = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    ben = make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    assert list(column_of(shop.ali).appointments) == [ali]
    assert list(column_of(shop.ben).appointments) == [ben]


def test_an_appointment_belongs_to_the_local_day_not_the_utc_day(shop):
    # 00:15 on Tuesday in Berlin is still Monday 23:15 in UTC.
    after_midnight = make_appointment(shop.ali, shop.skin_fade, local(TUE, "00:15"))
    # 23:45 on Monday in Berlin is 22:45 in UTC.
    before_midnight = make_appointment(shop.ali, shop.skin_fade, local(MON, "23:15"))

    assert list(column_of(shop.ali, MON).appointments) == [before_midnight]
    assert list(column_of(shop.ali, TUE).appointments) == [after_midnight]


def test_an_appointment_in_the_first_minutes_of_a_daylight_saving_day_is_on_that_day(dst_shop):
    # Sunday 2027-03-28 00:15 Berlin is 23:15 UTC on the Saturday.
    sunday, saturday = datetime.date(2027, 3, 28), datetime.date(2027, 3, 27)
    early = make_appointment(dst_shop.barber, dst_shop.service, local(sunday, "00:15"))
    now = local(datetime.date(2027, 3, 20), "08:00")

    [column] = av.day_view(sunday, now=now)

    assert list(column.appointments) == [early]
    assert av.day_view(saturday, now=now) == []


# --- The Walk-in In the Chair ---------------------------------------------------------------------


def test_the_walk_in_in_the_chair_is_shown_in_its_barbers_column(shop):
    in_chair = make_walk_in(
        shop.ali, shop.skin_fade, state="IN_THE_CHAIR", started_at=at("10:00"), added_at=at("09:50")
    )

    assert column_of(shop.ali, now=at("10:05")).in_the_chair == in_chair
    assert column_of(shop.ben, now=at("10:05")).in_the_chair is None


def test_a_column_without_a_walk_in_in_the_chair_has_none(shop):
    assert column_of(shop.ali).in_the_chair is None


def test_a_waiting_completed_or_left_walk_in_is_not_in_the_chair(shop):
    make_walk_in(shop.ali, shop.skin_fade, state="WAITING", added_at=at("09:50"))
    make_walk_in(
        shop.ali,
        shop.skin_fade,
        state="COMPLETED",
        added_at=at("09:00"),
        started_at=at("09:10"),
        finished_at=at("09:40"),
    )
    make_walk_in(
        shop.ali, shop.skin_fade, state="LEFT", added_at=at("09:30"), finished_at=at("09:45")
    )

    assert column_of(shop.ali, now=at("10:05")).in_the_chair is None


# --- Guards ---------------------------------------------------------------------------------------


def test_the_day_view_shows_only_this_shops_barbers_and_appointments(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    make_closure(other_shop.shop, at("12:00"), at("13:00"))
    make_absence(other_shop.ben, at("10:00"), at("12:00"))
    mine = make_appointment(shop.ali, shop.skin_fade, at("11:00"))

    result = columns(MON)

    assert [column.barber.shop_id for column in result] == [shop.shop.pk, shop.shop.pk]
    assert list(result[0].appointments) == [mine]
    assert [len(column.closures) for column in result] == [0, 0]
    assert result[1].absences == []


def test_the_day_view_of_a_shop_without_a_rota_on_that_day_ignores_the_other_shops_barbers(
    shop, other_shop
):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00", SAT))

    assert names(SAT) == ["Ben"]


def test_asking_for_the_day_view_with_a_naive_now_is_refused(shop):
    with pytest.raises(ValueError):
        av.day_view(MON, now=datetime.datetime(2027, 3, 1, 8))
