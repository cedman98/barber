"""Slots and assignment for "any Barber", and price display (spec section 5, examples 11 to 16,
20 and 30).

The Barber is assigned when the Client confirms (``book_online`` with ``barber=None``), to
whoever still has the Slot and the fewest booked minutes on that local date.
"""

import datetime
from decimal import Decimal

import pytest

from barber.booking.tests.factories import (
    make_appointment,
    make_barber,
    make_override,
    make_rota,
)
from barber.booking.tests.helpers import MON, NOW, SAT, at, av, booking, clock_range, hhmm, shops
from barber.shops.tests.factories import OpeningHoursFactory, ServiceFactory, ShopFactory
from barber.tenancy.context import shop_context


def any_slots(shop, service=None, day=MON, now=NOW):
    return av.slots(service or shop.skin_fade, day, now=now)


def confirm_any(shop, start, service=None, now=NOW):
    return av.book_online(service or shop.skin_fade, start, now=now)


# --- Which times are offered --------------------------------------------------------------------


def test_on_a_saturday_any_barber_offers_only_bens_slots(shop):
    """Example 11: Ali does not work Saturdays."""
    got = any_slots(shop, day=SAT)

    assert hhmm(got) == clock_range("09:00", "16:15")


def test_any_barber_saturday_appointment_is_assigned_to_ben(shop):
    """Example 11."""
    appointment = confirm_any(shop, at("10:00", SAT))

    assert appointment.barber == shop.ben


def test_any_barber_offers_a_time_if_at_least_one_barber_has_it_each_with_own_duration(shop):
    """16:30 only fits Ali's 30 minutes, 09:00 only exists for Ben, 10:00 for both."""
    got = hhmm(any_slots(shop))

    assert got[0] == "09:00"  # Ben only; Ali starts at 10:00
    assert "16:30" in got  # Ali only; Ben's 45 minutes would end at 17:15
    assert "18:30" in got  # Ali only; Ben stops at 17:00
    assert "13:45" in got  # Ben only; Ali would run into his break


def test_any_barber_slots_are_the_union_of_each_barbers_slots_without_duplicates(shop):
    ali = set(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW))
    ben = set(av.slots(shop.skin_fade, MON, barber=shop.ben, now=NOW))

    assert any_slots(shop) == sorted(ali | ben)


def test_a_time_stays_available_to_any_barber_while_one_barber_is_still_free(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert "10:00" in hhmm(any_slots(shop))
    assert "10:00" not in hhmm(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW))


def test_a_time_disappears_for_any_barber_when_every_eligible_barber_is_busy(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    assert "10:00" not in hhmm(any_slots(shop))


def test_staff_entry_only_service_has_no_any_barber_slots(shop):
    assert any_slots(shop, shop.colour) == []


# --- Example 15: Beard trim, which Ali does not offer -------------------------------------------


def test_beard_trim_with_any_barber_is_only_ever_bens(shop):
    """Example 15."""
    ben_only = av.slots(shop.beard_trim, MON, barber=shop.ben, now=NOW)

    assert any_slots(shop, shop.beard_trim) == ben_only


def test_beard_trim_booked_with_any_barber_is_assigned_to_ben_even_at_alis_quiet_time(shop):
    appointment = confirm_any(shop, at("10:00"), shop.beard_trim)

    assert appointment.barber == shop.ben


# --- Assignment rules (examples 12, 13, 14) -----------------------------------------------------


def test_with_no_appointments_any_barber_goes_to_the_first_in_display_order(shop):
    """Example 12: tie on booked minutes, Ali is display order 1."""
    appointment = confirm_any(shop, at("10:00"))

    assert appointment.barber == shop.ali


def test_the_barber_with_fewer_booked_minutes_that_day_gets_the_appointment(shop):
    """Example 13: Ali has 60 booked minutes, Ben has none."""
    make_appointment(shop.ali, shop.skin_fade, at("12:00"), duration=60)

    appointment = confirm_any(shop, at("10:00"))

    assert appointment.barber == shop.ben


def test_assignment_prefers_ali_when_ben_has_more_booked_minutes(shop):
    make_appointment(shop.ben, shop.skin_fade, at("12:00"), duration=60)

    assert confirm_any(shop, at("10:00")).barber == shop.ali


def test_booked_minutes_include_staff_entered_appointments(shop):
    make_appointment(shop.ali, shop.skin_fade, at("12:00"), duration=60, source="STAFF")

    assert confirm_any(shop, at("10:00")).barber == shop.ben


@pytest.mark.parametrize("status", ["COMPLETED", "NO_SHOW"])
def test_booked_minutes_include_completed_and_no_show_appointments(shop, status):
    make_appointment(shop.ali, shop.skin_fade, at("12:00"), duration=60, status=status)

    assert confirm_any(shop, at("10:00")).barber == shop.ben


def test_booked_minutes_ignore_cancelled_appointments(shop):
    make_appointment(shop.ali, shop.skin_fade, at("12:00"), duration=60, status="CANCELLED")

    assert confirm_any(shop, at("10:00")).barber == shop.ali


def test_booked_minutes_only_count_the_same_local_date(shop):
    """Ali is busy the day before and the day after, so it is still a tie on Monday."""
    make_appointment(shop.ali, shop.skin_fade, at("12:00", datetime.date(2027, 3, 7)), duration=120)
    make_appointment(shop.ali, shop.skin_fade, at("12:00", datetime.date(2027, 3, 9)), duration=120)

    assert confirm_any(shop, at("10:00")).barber == shop.ali


def test_booked_minutes_add_up_durations_not_appointment_counts(shop):
    """Ali has one 90-minute Appointment; Ben has two 30-minute ones, so Ben has fewer minutes."""
    make_appointment(shop.ali, shop.skin_fade, at("12:00"), duration=90)
    make_appointment(shop.ben, shop.skin_fade, at("12:00"), duration=30)
    make_appointment(shop.ben, shop.skin_fade, at("13:00"), duration=30)

    assert confirm_any(shop, at("10:00")).barber == shop.ben


def test_any_barber_at_9am_is_assigned_to_ben_because_alis_rota_has_not_started(shop):
    """Example 14: the Slot exists thanks to Ben."""
    assert "09:00" in hhmm(any_slots(shop))
    assert confirm_any(shop, at("09:00")).barber == shop.ben


def test_assignment_ignores_barbers_for_whom_the_time_is_no_longer_a_slot(shop):
    """Ali is free in minutes (0 vs 60) but his 10:00 is taken, so Ben gets it."""
    make_appointment(shop.ben, shop.skin_fade, at("12:00"), duration=60)
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert confirm_any(shop, at("10:00")).barber == shop.ben


def test_assignment_copies_the_assigned_barbers_own_duration_and_price(shop):
    appointment = confirm_any(shop, at("09:00"))  # Ben: 45 minutes, EUR 30

    assert appointment.duration_minutes == 45
    assert appointment.price == Decimal("30.00")
    assert appointment.ends_at == at("09:45")


def test_assignment_to_ali_uses_the_service_defaults(shop):
    appointment = confirm_any(shop, at("10:00"))

    assert appointment.duration_minutes == 30
    assert appointment.price == Decimal("25.00")


def test_ties_go_to_the_barber_with_the_lower_display_order_even_if_added_later(shop):
    shops.Barber.objects.filter(pk=shop.ben.pk).update(display_order=0)

    assert confirm_any(shop, at("10:00")).barber == shop.ben


def test_equal_display_order_and_booked_minutes_go_to_the_oldest_barber_record(db):
    shop = ShopFactory(name="Zwilling", slug="zwilling")
    OpeningHoursFactory(shop=shop, weekday=0, opens=datetime.time(9), closes=datetime.time(18))
    service = ServiceFactory(shop=shop, default_duration_minutes=30)
    oldest = make_barber(shop, "Zed", 1)  # lowest pk, though last alphabetically
    newer = make_barber(shop, "Abe", 1)
    for barber in (oldest, newer):
        make_rota(barber, {0: [("09:00", "18:00")]})

    with shop_context(shop):
        appointment = av.book_online(service, at("10:00"), now=NOW)

    assert appointment.barber == oldest
    assert oldest.pk < newer.pk


# --- Assignment happens at confirmation (example 20) --------------------------------------------


def test_if_alis_time_is_taken_before_confirmation_the_client_is_given_ben(shop):
    """Example 20: 10:00 was listed for any Barber, then Ali's 10:00 went to someone else."""
    assert "10:00" in hhmm(any_slots(shop))
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert confirm_any(shop, at("10:00")).barber == shop.ben


def test_if_every_barber_is_taken_before_confirmation_the_client_is_told_it_was_just_taken(shop):
    """Example 20."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    with pytest.raises(av.SlotTaken):
        confirm_any(shop, at("10:00"))


def test_when_the_first_choices_are_taken_the_next_barber_in_order_is_assigned(shop):
    """Three Barbers, tied on booked minutes: Ali (order 1), then Ben (2), then Cem (3). With
    Ali and Ben taken at 10:00, the Client is given Cem rather than being sent away."""
    cem = make_barber(shop.shop, "Cem", 3)
    make_rota(cem, {0: [("09:00", "19:00")]})
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    assert confirm_any(shop, at("10:00")).barber == cem


def test_a_staff_entry_never_falls_back_to_another_barber_when_the_chosen_one_is_taken(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    with pytest.raises(av.DoubleBooking):
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    with shop_context(shop.shop):
        assert booking.Appointment.objects.filter(barber=shop.ben).count() == 0


def test_nothing_is_created_when_any_barber_confirmation_finds_no_free_barber(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    with pytest.raises(av.SlotTaken):
        confirm_any(shop, at("10:00"))

    assert booking.Appointment.objects.count() == 2


# --- Leaving date (example 30, "any Barber" half) -----------------------------------------------


def test_after_alis_leaving_date_any_barber_slots_come_from_ben_only(shop):
    """Example 30: leaving date 2027-03-20; Monday 03-22 offers Ben's times, never Ali's."""
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 20))
    monday = datetime.date(2027, 3, 22)

    ben_only = av.slots(shop.skin_fade, monday, barber=shop.ben, now=NOW)

    assert any_slots(shop, day=monday) == ben_only
    assert confirm_any(shop, at("10:00", monday)).barber == shop.ben


# --- Price display (example 16) -----------------------------------------------------------------


def test_skin_fade_shows_a_price_range_because_ben_charges_more(shop):
    """Example 16: EUR 25 to EUR 30."""
    assert av.price_range(shop.skin_fade) == (Decimal("25.00"), Decimal("30.00"))


def test_beard_trim_shows_a_single_price_because_only_ben_offers_it(shop):
    """Example 16: Ali does not offer it, so his price does not count."""
    assert av.price_range(shop.beard_trim) == (Decimal("12.00"), Decimal("12.00"))


def test_price_range_is_one_price_when_every_barber_charges_the_default(shop):
    shops.BarberServiceOverride.objects.filter(barber=shop.ben, service=shop.skin_fade).update(
        price=None
    )

    assert av.price_range(shop.skin_fade) == (Decimal("25.00"), Decimal("25.00"))


def test_price_range_ignores_a_barber_who_stopped_offering_the_service(shop):
    shops.BarberServiceOverride.objects.filter(barber=shop.ben, service=shop.skin_fade).update(
        offered=False
    )

    assert av.price_range(shop.skin_fade) == (Decimal("25.00"), Decimal("25.00"))


def test_price_range_can_be_lower_than_the_default_when_a_barber_charges_less(shop):
    make_override(shop.ali, shop.skin_fade, price="20.00")

    assert av.price_range(shop.skin_fade) == (Decimal("20.00"), Decimal("30.00"))


def test_a_staff_entry_only_service_still_has_a_price_for_the_site(shop):
    price = shop.colour.default_price

    assert av.price_range(shop.colour) == (price, price)
