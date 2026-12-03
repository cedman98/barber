"""Daylight saving in Europe/Berlin (spec section 1; examples 26 and 27; example 25 lives with
the Cutoff tests in test_appointment_life.py).

The DST fixture Shop: Opening Hours Sunday 00:00-06:00, Rota Sunday 01:00-04:00, grid 30
minutes, a 60-minute Service. The clocks go forward on Sun 2027-03-28 (02:00 becomes 03:00) and
back on Sun 2027-10-31 (03:00 becomes 02:00).
"""

import datetime

from barber.booking.tests.factories import make_closure
from barber.booking.tests.helpers import BERLIN, NOW, UTC, av, hhmm, local, utc

SPRING_SUNDAY = datetime.date(2027, 3, 28)
AUTUMN_SUNDAY = datetime.date(2027, 10, 31)
SPRING_NOW = local("2027-03-27", "12:00")
AUTUMN_NOW = local("2027-10-30", "12:00")


def dst_slots(dst, day, now, service=None):
    return av.slots(service or dst.service, day, barber=dst.barber, now=now)


# --- Spring forward (example 26) ----------------------------------------------------------------


def test_on_the_spring_forward_day_nonexistent_times_are_never_slots(dst_shop):
    """Example 26: 01:00, 01:30, 03:00; 02:00 and 02:30 do not exist."""
    got = dst_slots(dst_shop, SPRING_SUNDAY, SPRING_NOW)

    assert hhmm(got) == ["01:00", "01:30", "03:00"]


def test_the_spring_forward_slots_are_the_right_real_moments(dst_shop):
    got = dst_slots(dst_shop, SPRING_SUNDAY, SPRING_NOW)

    assert got == [utc(2027, 3, 28, 0, 0), utc(2027, 3, 28, 0, 30), utc(2027, 3, 28, 1, 0)]


def test_a_service_booked_at_01_30_before_the_switch_is_60_real_minutes_and_ends_at_03_30(
    dst_shop,
):
    """Example 26: 01:30 ends at 03:30 local because an hour of wall-clock time is skipped."""
    appointment = av.book_online(dst_shop.service, local(SPRING_SUNDAY, "01:30"), now=SPRING_NOW)

    assert appointment.ends_at - appointment.starts_at == datetime.timedelta(minutes=60)
    assert appointment.ends_at.astimezone(BERLIN).strftime("%H:%M") == "03:30"
    assert appointment.ends_at.astimezone(UTC) == utc(2027, 3, 28, 1, 30)


def test_on_the_spring_forward_day_the_rota_interval_is_only_two_real_hours_long(dst_shop):
    """01:00-04:00 local is 2 real hours that day: a 120-minute Service has one Slot, 01:00."""
    got = dst_slots(dst_shop, SPRING_SUNDAY, SPRING_NOW, dst_shop.medium_service)

    assert hhmm(got) == ["01:00"]


def test_a_four_hour_service_does_not_fit_the_short_spring_forward_interval(dst_shop):
    assert dst_slots(dst_shop, SPRING_SUNDAY, SPRING_NOW, dst_shop.long_service) == []


# --- Fall back (example 27) ---------------------------------------------------------------------


def test_on_the_fall_back_day_the_repeated_hour_is_offered_once_as_its_first_occurrence(dst_shop):
    """Example 27: 01:00, 01:30, 02:00, 02:30 (first occurrence), then 03:00; not 03:30."""
    got = dst_slots(dst_shop, AUTUMN_SUNDAY, AUTUMN_NOW)

    assert hhmm(got) == ["01:00", "01:30", "02:00", "02:30", "03:00"]


def test_the_fall_back_slots_are_the_right_real_moments_with_no_second_occurrence(dst_shop):
    """02:00 and 02:30 are the summer-time ones (00:00 and 00:30 UTC); 01:00 and 01:30 UTC, the
    repeated winter-time 02:00 and 02:30, are never offered."""
    got = dst_slots(dst_shop, AUTUMN_SUNDAY, AUTUMN_NOW)

    assert got == [
        utc(2027, 10, 30, 23, 0),
        utc(2027, 10, 30, 23, 30),
        utc(2027, 10, 31, 0, 0),
        utc(2027, 10, 31, 0, 30),
        utc(2027, 10, 31, 2, 0),
    ]


def test_a_slot_in_the_repeated_hour_runs_for_60_real_minutes(dst_shop):
    """02:30 (first occurrence) is 00:30 UTC; an hour later is 01:30 UTC, local 02:30 again."""
    appointment = av.book_online(dst_shop.service, utc(2027, 10, 31, 0, 30), now=AUTUMN_NOW)

    assert appointment.ends_at - appointment.starts_at == datetime.timedelta(minutes=60)
    assert appointment.ends_at.astimezone(UTC) == utc(2027, 10, 31, 1, 30)


def test_on_the_fall_back_day_the_rota_interval_is_four_real_hours_long(dst_shop):
    """01:00 CEST to 04:00 CET: a four-hour Service has exactly one Slot, at 01:00."""
    got = dst_slots(dst_shop, AUTUMN_SUNDAY, AUTUMN_NOW, dst_shop.long_service)

    assert hhmm(got) == ["01:00"]


def test_an_appointment_across_the_repeated_hour_blocks_the_slots_it_covers(dst_shop):
    """A booking at 02:00 (first occurrence) runs until 01:00 UTC and blocks 02:30 as well."""
    av.book_online(
        dst_shop.service, utc(2027, 10, 31, 0, 0), barber=dst_shop.barber, now=AUTUMN_NOW
    )

    got = dst_slots(dst_shop, AUTUMN_SUNDAY, AUTUMN_NOW)

    assert hhmm(got) == ["01:00", "03:00"]


# --- Real minutes in the other rules ------------------------------------------------------------


def test_minimum_notice_counts_real_minutes_across_the_spring_forward_switch(dst_shop):
    """Now 01:30 local (00:30 UTC) + 60 real minutes = 03:30 local; no Slot fits after that,
    although 60 wall-clock minutes later would be 02:30 and still leave the 03:00 Slot."""
    now = utc(2027, 3, 28, 0, 30)

    assert dst_slots(dst_shop, SPRING_SUNDAY, now) == []


def test_minimum_notice_boundary_across_the_spring_forward_switch_is_a_slot(dst_shop):
    now = utc(2027, 3, 28, 0, 0)  # 01:00 local; + 60 real minutes = 01:00 UTC = 03:00 local

    assert hhmm(dst_slots(dst_shop, SPRING_SUNDAY, now)) == ["03:00"]


def test_a_closure_is_an_exact_moment_so_it_blocks_by_real_time_across_the_switch(dst_shop):
    """Closure 00:45-01:00 UTC (01:45 local until the clocks jump to 03:00). The 01:00 and 01:30
    Slots overlap it; the 03:00 Slot starts exactly when it ends."""
    make_closure(dst_shop.shop, utc(2027, 3, 28, 0, 45), utc(2027, 3, 28, 1, 0))

    assert hhmm(dst_slots(dst_shop, SPRING_SUNDAY, SPRING_NOW)) == ["03:00"]


# --- Ordinary weekdays around the switch (Berlin fixture Shop) ----------------------------------


def test_alis_10_00_monday_slot_is_09_00_utc_before_spring_forward_and_08_00_utc_after(shop):
    before = av.slots(shop.skin_fade, datetime.date(2027, 3, 22), barber=shop.ali, now=NOW)
    after = av.slots(shop.skin_fade, datetime.date(2027, 3, 29), barber=shop.ali, now=NOW)

    assert utc(2027, 3, 22, 9, 0) in before
    assert utc(2027, 3, 29, 8, 0) in after
    assert hhmm(after)[0] == "10:00"
