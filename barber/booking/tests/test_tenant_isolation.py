"""Tenant isolation (spec section 9; example 32; ADR-0005 and ADR-0007).

Slots, "any Barber" assignment, the double-booking check and the list of affected Appointments
only ever consider the current Shop's Barbers, Rota, Closures, Absences and Appointments.

``shop`` is Shop A and the current Shop. ``other_shop`` is Shop B, an identical Shop whose
Barbers have the same names, hours and Services. Now is Mon 2027-03-01 08:00.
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
from barber.booking.tests.helpers import MON, NOW, SAT, at, av, booking, clock_range, hhmm, t
from barber.shops.tests.factories import OpeningHoursFactory
from barber.tenancy.context import shop_context

SUNDAY = datetime.date(2027, 3, 14)
ALI_MONDAY = clock_range("10:00", "13:30") + clock_range("15:00", "18:30")


def ali_slots(shop, day=MON):
    return hhmm(av.slots(shop.skin_fade, day, barber=shop.ali, now=NOW))


def any_slots(shop, day=MON):
    return hhmm(av.slots(shop.skin_fade, day, now=NOW))


def affected_pks():
    return {appointment.pk for appointment in av.affected_appointments(now=NOW)}


# --- Example 32: another Shop's Appointment never blocks a Slot ---------------------------------


def test_another_shops_appointment_at_the_same_time_does_not_block_a_slot(shop, other_shop):
    """Example 32: Shop B's Ali has Mon 10:00."""
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    assert ali_slots(shop) == ALI_MONDAY


def test_another_shops_appointment_does_not_block_any_barber_slots(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    make_appointment(other_shop.ben, other_shop.skin_fade, at("10:00"), duration=45)

    assert "10:00" in any_slots(shop)


def test_staff_in_one_shop_can_book_a_time_another_shop_has_taken(shop, other_shop):
    """Example 32: the double-booking check ignores Shop B."""
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    result = av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    assert result.appointment.barber == shop.ali
    assert result.warnings == set()


def test_a_client_can_confirm_a_time_another_shop_has_taken(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    appointment = av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert appointment.barber == shop.ali


def test_two_shops_can_each_hold_the_same_time_for_their_own_barber(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    with shop_context(shop.shop):
        assert booking.Appointment.objects.count() == 1
    with shop_context(other_shop.shop):
        assert booking.Appointment.objects.count() == 1


# --- Shop B's Closures and Absences ---------------------------------------------------------------


def test_another_shops_whole_day_closure_does_not_remove_slots(shop, other_shop):
    make_closure(other_shop.shop, at("00:00"), at("00:00", MON + datetime.timedelta(days=1)))

    assert ali_slots(shop) == ALI_MONDAY


def test_another_shops_closure_does_not_remove_any_barber_slots(shop, other_shop):
    before = any_slots(shop)
    make_closure(other_shop.shop, at("09:00"), at("19:00"))

    assert any_slots(shop) == before


def test_another_shops_absence_does_not_remove_slots_of_a_barber_with_the_same_name(
    shop, other_shop
):
    make_absence(other_shop.ali, at("00:00"), at("00:00", MON + datetime.timedelta(days=1)))

    assert ali_slots(shop) == ALI_MONDAY


def test_another_shops_absence_does_not_remove_any_barber_slots(shop, other_shop):
    before = any_slots(shop)
    make_absence(other_shop.ben, at("09:00"), at("17:00"))
    make_absence(other_shop.ali, at("09:00"), at("19:00"))

    assert any_slots(shop) == before


# --- Shop B's Rota and Barbers --------------------------------------------------------------------


def test_another_shops_new_rota_pattern_does_not_change_this_shops_slots(shop, other_shop):
    make_rota(other_shop.ali, {0: [("12:00", "13:00")]}, starts_on=datetime.date(2027, 3, 2))

    assert ali_slots(shop) == ALI_MONDAY


def test_another_shops_barber_leaving_does_not_remove_this_shops_slots(shop, other_shop):
    other_shop.set_leaving_date(other_shop.ali, datetime.date(2027, 3, 2))
    other_shop.set_leaving_date(other_shop.ben, datetime.date(2027, 3, 2))

    assert ali_slots(shop) == ALI_MONDAY
    assert "09:00" in any_slots(shop)


def test_another_shops_opening_hours_do_not_create_slots_here(shop, other_shop):
    """Shop B opens on Sundays and has a Barber working then. Shop A is closed on Sundays."""
    OpeningHoursFactory(shop=other_shop.shop, weekday=6, opens=t("09:00"), closes=t("19:00"))
    make_rota(
        other_shop.ben,
        {6: [("09:00", "17:00")], **{day: [("09:00", "17:00")] for day in range(6)}},
        starts_on=datetime.date(2027, 2, 1),
    )

    assert any_slots(shop, SUNDAY) == []
    with shop_context(other_shop.shop):
        assert av.slots(other_shop.skin_fade, SUNDAY, now=NOW) != []


def test_another_shops_extra_barber_never_appears_in_any_barber_slots(shop, other_shop):
    """A Shop B Barber working Saturday evening would add Slots if Shop B leaked in."""
    extra = make_barber(other_shop.shop, "Eve", 0)
    make_rota(extra, {5: [("09:00", "19:00")]}, starts_on=datetime.date(2027, 2, 1))

    assert any_slots(shop, SAT) == clock_range("09:00", "16:15")


def test_another_shops_settings_do_not_change_this_shops_slots(shop, other_shop):
    other_shop.configure(buffer_minutes=30, slot_grid_minutes=60, minimum_notice_minutes=600)

    assert ali_slots(shop) == ALI_MONDAY


def test_this_shops_appointments_do_not_change_the_other_shops_slots(shop, other_shop):
    """Isolation holds in both directions."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("14:00"), at("19:00"))

    with shop_context(other_shop.shop):
        got = hhmm(av.slots(other_shop.skin_fade, MON, barber=other_shop.ali, now=NOW))

    assert got == ALI_MONDAY


# --- "Any Barber" assignment ----------------------------------------------------------------------


def test_another_shops_booked_minutes_do_not_change_who_is_assigned(shop, other_shop):
    """Shop B's Ali is fully booked, but that says nothing about Shop A's Ali."""
    make_appointment(other_shop.ali, other_shop.skin_fade, at("15:00"), duration=240)

    appointment = av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    assert appointment.barber == shop.ali


def test_a_barber_of_another_shop_is_never_assigned(shop, other_shop):
    """Shop B's Barber has the lowest display order and no booked minutes; it must not win."""
    extra = make_barber(other_shop.shop, "Eve", 0)
    make_rota(extra, {0: [("09:00", "19:00")]}, starts_on=datetime.date(2027, 2, 1))

    appointment = av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    assert appointment.barber in (shop.ali, shop.ben)
    assert appointment.barber.shop == shop.shop


def test_assignment_counts_only_this_shops_booked_minutes(shop, other_shop):
    """Shop A's Ali has 60 booked minutes, so Ben gets it, whatever Shop B's Ben has booked."""
    make_appointment(shop.ali, shop.colour, at("15:00"), duration=60)
    make_appointment(other_shop.ben, other_shop.colour, at("09:00"), duration=480)

    appointment = av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    assert appointment.barber == shop.ben


def test_when_every_barber_here_is_taken_another_shops_free_barber_does_not_help(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    with pytest.raises(av.SlotTaken):
        av.book_online(shop.skin_fade, at("10:00"), now=NOW)

    with shop_context(shop.shop):
        assert booking.Appointment.objects.count() == 2
    with shop_context(other_shop.shop):
        assert booking.Appointment.objects.count() == 0


def test_an_appointment_created_here_belongs_to_this_shop_only(shop, other_shop):
    appointment = av.book_online(shop.skin_fade, at("10:00"), barber=shop.ali, now=NOW)

    assert appointment.shop == shop.shop
    with shop_context(other_shop.shop):
        assert not booking.Appointment.objects.filter(pk=appointment.pk).exists()


# --- affected_appointments ------------------------------------------------------------------------


def test_another_shops_closure_does_not_list_this_shops_appointments(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(other_shop.shop, at("09:00"), at("19:00"))

    assert affected_pks() == set()


def test_another_shops_absence_does_not_list_this_shops_appointments(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_absence(other_shop.ali, at("09:00"), at("19:00"))

    assert affected_pks() == set()


def test_another_shops_rota_change_does_not_list_this_shops_appointments(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_rota(other_shop.ali, {0: [("12:00", "19:00")]}, starts_on=datetime.date(2027, 3, 2))

    assert affected_pks() == set()


def test_another_shops_leaving_barber_does_not_list_this_shops_appointments(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    other_shop.set_leaving_date(other_shop.ali, datetime.date(2027, 3, 2))

    assert affected_pks() == set()


def test_another_shops_appointments_that_no_longer_fit_are_never_listed_here(shop, other_shop):
    """Shop B's Appointment is outside its Rota and inside a Closure; Shop A still sees nothing."""
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00", SAT), source="STAFF")
    make_closure(other_shop.shop, at("09:00"), at("19:00"))

    assert affected_pks() == set()


def test_this_shops_closure_does_not_list_the_other_shops_appointments(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("09:00"), at("19:00"))

    with shop_context(other_shop.shop):
        assert av.affected_appointments(now=NOW) == {}


def test_this_shops_own_affected_appointments_are_listed_even_when_the_other_shop_has_some(
    shop, other_shop
):
    mine = make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT), source="STAFF")
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00", SAT), source="STAFF")

    assert affected_pks() == {mine.pk}


# --- Reading Shop-owned booking data --------------------------------------------------------------


def test_this_shop_cannot_see_the_other_shops_appointment_data(shop, other_shop):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    make_closure(other_shop.shop, at("09:00"), at("10:00"))
    make_absence(other_shop.ben, at("09:00"), at("10:00"))

    assert booking.Appointment.objects.count() == 0
    assert booking.Closure.objects.count() == 0
    assert booking.Absence.objects.count() == 0
    assert {pattern.barber.shop for pattern in booking.RotaPattern.objects.all()} == {shop.shop}


def test_the_other_shop_cannot_see_this_shops_appointment_data(shop, other_shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("09:00"), at("10:00"))
    make_absence(shop.ben, at("09:00"), at("10:00"))

    with shop_context(other_shop.shop):
        assert booking.Appointment.objects.count() == 0
        assert booking.Closure.objects.count() == 0
        assert booking.Absence.objects.count() == 0


def test_the_database_still_refuses_a_double_booking_inside_one_shop_with_another_shop_present(
    shop, other_shop
):
    make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))
    av.book_by_staff(shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    with pytest.raises(av.DoubleBooking):
        av.book_by_staff(shop.skin_fade, shop.ali, at("10:15"), now=NOW)


# --- Another Shop's Barber or Service fails closed with WrongShop (spec section 9) ----------------


def appointment_counts(shop, other_shop):
    counts = []
    for current in (shop.shop, other_shop.shop):
        with shop_context(current):
            counts.append(booking.Appointment.objects.count())
    return counts


def test_listing_slots_for_another_shops_service_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        av.slots(other_shop.skin_fade, MON, now=NOW)


def test_listing_slots_for_another_shops_barber_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        av.slots(shop.skin_fade, MON, barber=other_shop.ali, now=NOW)


def test_listing_slots_for_another_shops_barber_and_service_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        av.slots(other_shop.skin_fade, MON, barber=other_shop.ali, now=NOW)


def test_confirming_another_shops_service_online_raises_wrong_shop_and_creates_nothing(
    shop, other_shop
):
    with pytest.raises(av.WrongShop):
        av.book_online(other_shop.skin_fade, at("10:00"), now=NOW)

    assert appointment_counts(shop, other_shop) == [0, 0]


def test_confirming_with_another_shops_barber_online_raises_wrong_shop_and_creates_nothing(
    shop, other_shop
):
    with pytest.raises(av.WrongShop):
        av.book_online(shop.skin_fade, at("10:00"), barber=other_shop.ali, now=NOW)

    assert appointment_counts(shop, other_shop) == [0, 0]


def test_a_staff_entry_with_another_shops_barber_raises_wrong_shop_and_creates_nothing(
    shop, other_shop
):
    """No mixed-Shop Appointment: this Shop's Service with Shop B's Barber."""
    with pytest.raises(av.WrongShop):
        av.book_by_staff(shop.skin_fade, other_shop.ali, at("10:00"), now=NOW)

    assert appointment_counts(shop, other_shop) == [0, 0]


def test_a_staff_entry_for_another_shops_service_raises_wrong_shop_and_creates_nothing(
    shop, other_shop
):
    with pytest.raises(av.WrongShop):
        av.book_by_staff(other_shop.skin_fade, shop.ali, at("10:00"), now=NOW)

    assert appointment_counts(shop, other_shop) == [0, 0]


def test_a_staff_entry_with_another_shops_barber_and_service_raises_wrong_shop(shop, other_shop):
    with pytest.raises(av.WrongShop):
        av.book_by_staff(other_shop.skin_fade, other_shop.ali, at("10:00"), now=NOW)

    assert appointment_counts(shop, other_shop) == [0, 0]
