"""Changes that affect existing Appointments (spec section 8; examples 29 to 31).

Nothing is ever cancelled or moved automatically. On request the Shop sees every future
non-Cancelled Appointment that no longer fits. Now is Mon 2027-03-01 08:00.
"""

import datetime

from barber.booking.tests.factories import (
    make_absence,
    make_appointment,
    make_closure,
    make_override,
    make_rota,
)
from barber.booking.tests.helpers import MON, NEXT_MON, NOW, SAT, TUE, at, av, booking, shops, t

MON_MARCH_22 = datetime.date(2027, 3, 22)


def affected(now=NOW):
    """{Appointment pk: {Reason names}}, as the Shop would see it."""
    return {
        appointment.pk: {reason.name for reason in reasons}
        for appointment, reasons in av.affected_appointments(now=now).items()
    }


# --- Nothing to report --------------------------------------------------------------------------


def test_an_appointment_that_still_fits_is_not_listed(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("09:00"), duration=45)

    assert affected() == {}


def test_a_shop_with_no_appointments_has_nothing_affected(shop):
    assert affected() == {}


# --- Outside the Rota (example 29) --------------------------------------------------------------


def test_a_new_rota_pattern_lists_the_appointment_it_leaves_outside_the_rota(shop):
    """Example 29: from 2027-03-15 Ali only works Mondays 12:00-19:00; his 10:00 that day no
    longer fits. The Appointment still exists."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00", NEXT_MON))
    make_rota(shop.ali, {0: [("12:00", "19:00")]}, starts_on=NEXT_MON)

    assert affected() == {appointment.pk: {"OUTSIDE_ROTA"}}
    assert booking.Appointment.objects.filter(pk=appointment.pk).exists()


def test_a_new_rota_pattern_does_not_list_appointments_before_its_start_date(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00", MON))
    make_rota(shop.ali, {0: [("12:00", "19:00")]}, starts_on=NEXT_MON)

    assert affected() == {}


def test_an_appointment_that_fits_the_new_pattern_is_not_listed(shop):
    make_appointment(shop.ali, shop.skin_fade, at("12:00", NEXT_MON))
    make_rota(shop.ali, {0: [("12:00", "19:00")]}, starts_on=NEXT_MON)

    assert affected() == {}


def test_a_staff_entered_appointment_on_a_day_off_is_listed_as_outside_the_rota(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT), source="STAFF")

    assert affected() == {appointment.pk: {"OUTSIDE_ROTA"}}


def test_an_appointment_that_runs_into_the_barbers_break_is_listed(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("13:45"))

    assert affected() == {appointment.pk: {"OUTSIDE_ROTA"}}


def test_an_appointment_that_ends_exactly_when_the_rota_interval_ends_is_not_listed(shop):
    make_appointment(shop.ali, shop.skin_fade, at("13:30"))

    assert affected() == {}


# --- Outside the Opening Hours ------------------------------------------------------------------


def test_narrowed_opening_hours_list_appointments_that_fall_outside_them(shop):
    """Ali's Rota still runs to 19:00, so only the Opening Hours reason applies."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("17:30"))
    shops.OpeningHours.objects.filter(weekday=0).update(closes=t("17:00"))

    assert affected() == {appointment.pk: {"OUTSIDE_OPENING_HOURS"}}


# --- Closures (example 31) ----------------------------------------------------------------------


def test_a_closure_over_an_existing_appointment_lists_it_and_leaves_it_unchanged(shop):
    """Example 31."""
    appointment = make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)

    make_closure(shop.shop, at("09:00"), at("12:00"))

    assert affected() == {appointment.pk: {"CLOSURE"}}
    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED
    assert appointment.starts_at == at("10:00")


def test_a_closure_covers_the_appointments_of_every_barber(shop):
    ali = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    ben = make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)
    make_closure(shop.shop, at("09:00"), at("12:00"))

    assert affected() == {ali.pk: {"CLOSURE"}, ben.pk: {"CLOSURE"}}


def test_a_closure_that_starts_when_the_appointment_ends_does_not_list_it(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("10:30"), at("12:00"))

    assert affected() == {}


def test_a_closure_that_ends_when_the_appointment_starts_does_not_list_it(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("09:00"), at("10:00"))

    assert affected() == {}


def test_a_closure_that_clips_the_end_of_an_appointment_lists_it(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("10:29"), at("12:00"))

    assert affected() == {appointment.pk: {"CLOSURE"}}


def test_a_multi_day_closure_lists_appointments_on_every_day_it_covers(shop):
    tuesday = make_appointment(shop.ali, shop.skin_fade, at("11:00", TUE))
    thursday = make_appointment(shop.ali, shop.skin_fade, at("11:00", datetime.date(2027, 3, 11)))
    friday = make_appointment(shop.ali, shop.skin_fade, at("11:00", datetime.date(2027, 3, 12)))
    make_closure(shop.shop, at("00:00", TUE), at("00:00", datetime.date(2027, 3, 12)))

    assert affected() == {tuesday.pk: {"CLOSURE"}, thursday.pk: {"CLOSURE"}}
    assert friday.pk not in affected()


# --- Absences -----------------------------------------------------------------------------------


def test_an_absence_lists_that_barbers_appointment_but_not_the_other_barbers(shop):
    ali = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)
    make_absence(shop.ali, at("09:00"), at("12:00"))

    assert affected() == {ali.pk: {"ABSENCE"}}


def test_an_absence_ending_when_the_appointment_starts_does_not_list_it(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_absence(shop.ali, at("09:00"), at("10:00"))

    assert affected() == {}


def test_an_appointment_hit_by_a_closure_and_an_absence_names_both_reasons(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_closure(shop.shop, at("09:00"), at("11:00"))
    make_absence(shop.ali, at("09:30"), at("10:15"))

    assert affected() == {appointment.pk: {"CLOSURE", "ABSENCE"}}


# --- Leaving date (example 30) ------------------------------------------------------------------


def test_appointments_on_or_after_the_leaving_date_are_listed(shop):
    """Example 30: Ali leaves on 2027-03-20; his Monday 03-22 Appointment is affected."""
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00", MON_MARCH_22))
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 20))

    assert "BARBER_LEFT" in affected()[appointment.pk]


def test_an_appointment_on_the_leaving_date_itself_is_listed(shop):
    friday = datetime.date(2027, 3, 19)
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00", friday))
    shop.set_leaving_date(shop.ali, friday)

    assert "BARBER_LEFT" in affected()[appointment.pk]


def test_an_appointment_the_day_before_the_leaving_date_is_not_listed(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00", datetime.date(2027, 3, 18)))
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 19))

    assert affected() == {}


def test_a_leaving_barbers_departure_does_not_list_the_other_barbers_appointments(shop):
    make_appointment(shop.ben, shop.skin_fade, at("10:00", MON_MARCH_22), duration=45)
    shop.set_leaving_date(shop.ali, datetime.date(2027, 3, 20))

    assert affected() == {}


# --- Services the Barber no longer offers -------------------------------------------------------


def test_an_appointment_for_a_service_the_barber_does_not_offer_is_listed(shop):
    appointment = make_appointment(shop.ali, shop.beard_trim, at("10:00"), source="STAFF")

    assert affected() == {appointment.pk: {"SERVICE_NOT_OFFERED"}}


def test_switching_off_a_service_for_a_barber_lists_his_existing_appointments_for_it(shop):
    appointment = make_appointment(shop.ben, shop.skin_fade, at("10:00"), duration=45)
    shops.BarberServiceOverride.objects.filter(barber=shop.ben, service=shop.skin_fade).update(
        offered=False
    )

    assert affected() == {appointment.pk: {"SERVICE_NOT_OFFERED"}}


def test_a_service_offered_through_an_override_is_not_listed(shop):
    make_override(shop.ali, shop.skin_fade, price="28.00")
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert affected() == {}


def test_a_staff_entry_only_service_is_not_a_service_the_barber_fails_to_offer(shop):
    make_appointment(shop.ali, shop.colour, at("10:00"), duration=90, source="STAFF")

    assert affected() == {}


# --- Which Appointments are considered ----------------------------------------------------------


def test_cancelled_appointments_are_never_listed(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT), status="CANCELLED")
    make_closure(shop.shop, at("00:00", SAT), at("00:00", datetime.date(2027, 3, 14)))

    assert affected() == {}


def test_past_appointments_are_not_listed(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00", datetime.date(2027, 2, 27)))

    assert affected() == {}


def test_an_appointment_earlier_today_that_no_longer_fits_is_not_listed_but_a_later_one_is(shop):
    """Now is Mon 2027-03-08 12:00 and the Shop is closed all day by a Closure. The 10:00 and
    the 11:45 (still running at 12:00) started before now; only the 15:00 is still to come."""
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("11:45"))
    later = make_appointment(shop.ali, shop.skin_fade, at("15:00"))
    make_closure(shop.shop, at("00:00"), at("00:00", TUE))

    assert affected(now=at("12:00")) == {later.pk: {"CLOSURE"}}


def test_only_the_appointments_that_no_longer_fit_are_listed(shop):
    fine = make_appointment(shop.ali, shop.skin_fade, at("10:00", TUE))
    broken = make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT), source="STAFF")

    assert affected() == {broken.pk: {"OUTSIDE_ROTA"}}
    assert fine.pk not in affected()


def test_the_listing_changes_nothing_about_the_appointments(shop):
    appointment = make_appointment(shop.ali, shop.skin_fade, at("10:00", SAT), source="STAFF")

    av.affected_appointments(now=NOW)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED
    assert appointment.starts_at == at("10:00", SAT)
