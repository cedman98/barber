"""The booking parts of the internal admin: Shop booking settings, Barbers with their Service
terms, Rota patterns with their intervals, Closures, Absences, the read-only Appointment list, and
the warning that lists Appointments which no longer fit after a save.

The isolation suite that runs for every Shop-owned model lives in
``barber/tenancy/tests/test_admin_scoping.py`` (it has one entry per model here). This file covers
what is specific to the booking models. Every request goes to the platform domain, as the product
does, through the ``admin_session`` fixture.
"""

import datetime
import re

import pytest
from django.urls import reverse

from barber.booking.models import Absence, Appointment, Closure, RotaInterval, RotaPattern
from barber.booking.tests.admin_support import (
    INTERVALS,
    OVERRIDES,
    barber_form,
    existing_interval_row,
    existing_override_row,
    formset,
    make_rota_world,
    new_interval_row,
    new_override_row,
    period_form,
    rota_pattern_form,
    warning_messages,
)
from barber.booking.tests.factories import (
    make_absence,
    make_appointment,
    make_barber,
    make_closure,
    make_override,
    make_rota,
)
from barber.booking.tests.helpers import local
from barber.shops.models import Barber, BarberServiceOverride, Service, Shop
from barber.shops.tests.factories import OpeningHoursFactory, ServiceFactory, ShopFactory
from barber.shops.tests.test_shop_admin import domain_formset, shop_form

pytestmark = pytest.mark.django_db

EN = {"HTTP_ACCEPT_LANGUAGE": "en"}
DE = {"HTTP_ACCEPT_LANGUAGE": "de"}


def url(model, action, *args):
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{action}", args=args)


def has_form_errors(response):
    """The page was shown again (not a redirect, not an error page) and it lists errors."""
    return response.status_code == 200 and bool(
        response.context["errors"]
        or any(fs.total_error_count() for fs in response.context["inline_admin_formsets"])
    )


def field_errors(response):
    return response.context["adminform"].form.errors


def inline_formset(response, model):
    return next(
        inline.formset
        for inline in response.context["inline_admin_formsets"]
        if inline.formset.model is model
    )


def counted(message):
    """(count, noun) from a warning such as '2 Appointments no longer fit ...' or '1 Termin ...'."""
    found = re.search(r"(\d+) (Appointments?|Termine?)\b", message)
    return (int(found[1]), found[2]) if found else None


def day(year, month, number):
    return datetime.date(year, month, number)


def open_shop(shop, weekdays=range(6), opens="09:00", closes="19:00"):
    for weekday in weekdays:
        OpeningHoursFactory(
            shop=shop,
            weekday=weekday,
            opens=datetime.time.fromisoformat(opens),
            closes=datetime.time.fromisoformat(closes),
        )


def intervals_of(pattern):
    return list(
        RotaInterval.unscoped.filter(pattern=pattern)
        .order_by("weekday", "start")
        .values_list("weekday", "start", "end")
    )


def t(clock):
    return datetime.time.fromisoformat(clock)


# =================================================================================================
# Decision 1: Shop booking settings, and Service "staff entry only"
# =================================================================================================


def post_shop(admin_session, shop, **overrides):
    primary = shop.domains.get()
    data = shop_form(shop, **overrides) | domain_formset(existing=[primary])
    return admin_session.post(url(Shop, "change", shop.pk), data)


def test_shop_form_has_a_booking_settings_section_with_all_six_settings(admin_session, shop_a):
    response = admin_session.get(url(Shop, "change", shop_a.pk), **EN)

    fields = response.context["adminform"].form.fields
    assert {
        "time_zone",
        "slot_grid_minutes",
        "buffer_minutes",
        "minimum_notice_minutes",
        "booking_horizon_days",
        "cancellation_cutoff_hours",
    } <= set(fields)
    assert "Booking settings" in response.content.decode()


def test_booking_settings_are_saved(admin_session, shop_a):
    response = post_shop(
        admin_session,
        shop_a,
        time_zone="Europe/London",
        slot_grid_minutes="30",
        buffer_minutes="5",
        minimum_notice_minutes="120",
        booking_horizon_days="60",
        cancellation_cutoff_hours="12",
    )

    assert response.status_code == 302
    shop_a.refresh_from_db()
    assert (
        shop_a.time_zone,
        shop_a.slot_grid_minutes,
        shop_a.buffer_minutes,
        shop_a.minimum_notice_minutes,
        shop_a.booking_horizon_days,
        shop_a.cancellation_cutoff_hours,
    ) == ("Europe/London", 30, 5, 120, 60, 12)


@pytest.mark.parametrize("grid", [1, 5, 60])
def test_start_time_grid_that_divides_sixty_is_accepted(admin_session, shop_a, grid):
    response = post_shop(admin_session, shop_a, slot_grid_minutes=str(grid))

    assert response.status_code == 302
    shop_a.refresh_from_db()
    assert shop_a.slot_grid_minutes == grid


@pytest.mark.parametrize("grid", ["7", "45", "61", "0"])
def test_start_time_grid_that_does_not_divide_sixty_is_a_form_error_and_saves_nothing(
    admin_session, shop_a, grid
):
    response = post_shop(admin_session, shop_a, slot_grid_minutes=grid, buffer_minutes="9")

    assert response.status_code == 200
    assert "slot_grid_minutes" in field_errors(response)
    shop_a.refresh_from_db()
    assert (shop_a.slot_grid_minutes, shop_a.buffer_minutes) == (15, 0)


@pytest.mark.parametrize(
    "field, value",
    [
        ("time_zone", "Mars/Olympus"),
        ("time_zone", ""),
        ("buffer_minutes", "-1"),
        ("minimum_notice_minutes", "-60"),
        ("booking_horizon_days", "abc"),
        ("cancellation_cutoff_hours", ""),
    ],
)
def test_invalid_booking_setting_is_a_form_error_not_a_server_error(
    admin_session, shop_a, field, value
):
    response = post_shop(admin_session, shop_a, **{field: value})

    assert response.status_code == 200
    assert field in field_errors(response)


def test_saving_one_shops_booking_settings_leaves_another_shop_alone(admin_session, shop_a, shop_b):
    post_shop(admin_session, shop_a, buffer_minutes="10", slot_grid_minutes="30")

    shop_b.refresh_from_db()
    assert (shop_b.buffer_minutes, shop_b.slot_grid_minutes) == (0, 15)


def service_form(**overrides):
    return {
        "name_de": "Farbe",
        "name_en": "Colour",
        "description_de": "",
        "description_en": "",
        "default_price": "60.00",
        "default_duration_minutes": "90",
    } | overrides


def test_service_form_has_a_staff_entry_only_choice(admin_session, shop_a):
    admin_session.select(shop_a)

    response = admin_session.get(url(Service, "add"))

    assert "staff_entry_only" in response.context["adminform"].form.fields


def test_service_can_be_marked_staff_entry_only_in_the_admin(admin_session, shop_a):
    admin_session.select(shop_a)

    admin_session.post(url(Service, "add"), service_form(staff_entry_only="on"))

    assert Service.unscoped.get(name_en="Colour").staff_entry_only is True


def test_service_is_online_bookable_unless_staff_entry_only_is_ticked(admin_session, shop_a):
    admin_session.select(shop_a)

    admin_session.post(url(Service, "add"), service_form())

    assert Service.unscoped.get(name_en="Colour").staff_entry_only is False


def test_staff_entry_only_can_be_switched_off_again(admin_session, shop_a):
    service = ServiceFactory(shop=shop_a, name_en="Colour", staff_entry_only=True)
    admin_session.select(shop_a)

    response = admin_session.post(url(Service, "change", service.pk), service_form())

    assert response.status_code == 302
    service.refresh_from_db()
    assert service.staff_entry_only is False


# =================================================================================================
# Decision 2 and 6: Barbers, with their Service terms as an inline
# =================================================================================================


@pytest.fixture
def two_shops_with_services(shop_a, shop_b):
    """Each Shop has one Service with a name that cannot be mistaken for the other's."""
    service_a = ServiceFactory(shop=shop_a, name_de="Schnitt Kiez", name_en="Cut Kiez")
    service_b = ServiceFactory(
        shop=shop_b, name_de="Fadenlicht Spezial", name_en="Fadenlicht Special"
    )
    return service_a, service_b


def test_barber_form_edits_name_display_order_and_leaving_date(admin_session, shop_a):
    admin_session.select(shop_a)

    response = admin_session.get(url(Barber, "add"))

    assert {"name", "display_order", "leaving_date"} <= set(
        response.context["adminform"].form.fields
    )


def test_barber_added_in_the_admin_keeps_name_display_order_and_leaving_date(admin_session, shop_a):
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, leaving_date="2031-01-31")
    )

    assert response.status_code == 302
    barber = Barber.unscoped.get(name="Cem")
    assert (barber.display_order, barber.leaving_date, barber.shop_id) == (
        4,
        day(2031, 1, 31),
        shop_a.pk,
    )


def test_barber_without_a_leaving_date_has_none(admin_session, shop_a):
    admin_session.select(shop_a)

    admin_session.post(url(Barber, "add"), barber_form("Cem", 4))

    assert Barber.unscoped.get(name="Cem").leaving_date is None


def test_service_terms_added_with_a_new_barber_are_saved_for_that_barber(
    admin_session, shop_a, two_shops_with_services
):
    service_a, _ = two_shops_with_services
    admin_session.select(shop_a)
    rows = [new_override_row(service_a, price="30.00", duration="45")]

    response = admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, overrides=formset(OVERRIDES, rows))
    )

    assert response.status_code == 302
    override = BarberServiceOverride.unscoped.get()
    assert override.barber.name == "Cem"
    assert override.service_id == service_a.pk
    assert override.shop_id == shop_a.pk
    assert (override.offered, str(override.price), override.duration_minutes) == (True, "30.00", 45)


def test_empty_price_and_duration_in_service_terms_mean_use_the_default(
    admin_session, shop_a, two_shops_with_services
):
    service_a, _ = two_shops_with_services
    admin_session.select(shop_a)
    rows = [new_override_row(service_a)]

    admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, overrides=formset(OVERRIDES, rows))
    )

    override = BarberServiceOverride.unscoped.get()
    assert (override.price, override.duration_minutes) == (None, None)


def test_a_barber_can_be_set_to_not_offer_a_service(admin_session, shop_a, two_shops_with_services):
    service_a, _ = two_shops_with_services
    admin_session.select(shop_a)
    rows = [new_override_row(service_a, offered=False)]

    admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, overrides=formset(OVERRIDES, rows))
    )

    assert BarberServiceOverride.unscoped.get().offered is False


def test_existing_service_terms_can_be_changed_in_the_inline(
    admin_session, shop_a, two_shops_with_services
):
    service_a, _ = two_shops_with_services
    barber = make_barber(shop_a, "Cem", 4)
    override = make_override(barber, service_a, price="30.00", duration_minutes=45)
    admin_session.select(shop_a)
    rows = [existing_override_row(override, price="33.50", duration="50")]

    response = admin_session.post(
        url(Barber, "change", barber.pk),
        barber_form("Cem", 4, overrides=formset(OVERRIDES, rows, initial=1)),
    )

    assert response.status_code == 302
    override.refresh_from_db()
    assert (str(override.price), override.duration_minutes) == ("33.50", 50)


def test_service_terms_can_be_removed_in_the_inline(admin_session, shop_a, two_shops_with_services):
    service_a, _ = two_shops_with_services
    barber = make_barber(shop_a, "Cem", 4)
    override = make_override(barber, service_a, offered=False)
    admin_session.select(shop_a)
    rows = [existing_override_row(override, offered=False) | {"DELETE": "on"}]

    admin_session.post(
        url(Barber, "change", barber.pk),
        barber_form("Cem", 4, overrides=formset(OVERRIDES, rows, initial=1)),
    )

    assert not BarberServiceOverride.unscoped.filter(pk=override.pk).exists()


def test_two_term_rows_for_the_same_service_are_a_form_error_not_a_server_error(
    admin_session, shop_a, two_shops_with_services
):
    service_a, _ = two_shops_with_services
    admin_session.select(shop_a)
    rows = [new_override_row(service_a, price="30.00"), new_override_row(service_a, price="31.00")]

    response = admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, overrides=formset(OVERRIDES, rows))
    )

    assert has_form_errors(response)
    assert not BarberServiceOverride.unscoped.exists()


@pytest.mark.parametrize("field, value", [("duration_minutes", "0"), ("price", "-1.00")])
def test_service_terms_with_a_zero_duration_or_negative_price_are_a_form_error(
    admin_session, shop_a, two_shops_with_services, field, value
):
    service_a, _ = two_shops_with_services
    admin_session.select(shop_a)
    rows = [new_override_row(service_a) | {field: value}]

    response = admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, overrides=formset(OVERRIDES, rows))
    )

    assert has_form_errors(response)
    assert not Barber.unscoped.filter(name="Cem").exists()


def test_service_dropdown_in_the_inline_lists_only_the_selected_shops_services(
    admin_session, shop_a, two_shops_with_services
):
    service_a, service_b = two_shops_with_services
    admin_session.select(shop_a)

    response = admin_session.get(url(Barber, "add"), **EN)

    offered = inline_formset(response, BarberServiceOverride).empty_form.fields["service"].queryset
    assert {s.pk for s in offered} == {service_a.pk}
    assert "Fadenlicht" not in response.content.decode()


def test_service_dropdown_on_an_existing_barbers_page_lists_only_the_selected_shops_services(
    admin_session, shop_a, two_shops_with_services
):
    service_a, service_b = two_shops_with_services
    barber = make_barber(shop_a, "Cem", 4)
    make_override(barber, service_a, price="30.00")
    admin_session.select(shop_a)

    response = admin_session.get(url(Barber, "change", barber.pk), **EN)

    formset_ = inline_formset(response, BarberServiceOverride)
    for form in [*formset_.forms, formset_.empty_form]:
        assert {s.pk for s in form.fields["service"].queryset} == {service_a.pk}
    assert "Fadenlicht" not in response.content.decode()


def test_posting_another_shops_service_in_the_inline_is_a_form_error_and_writes_nothing(
    admin_session, shop_a, two_shops_with_services
):
    _, service_b = two_shops_with_services
    admin_session.select(shop_a)
    rows = [new_override_row(service_b, price="1.00")]

    response = admin_session.post(
        url(Barber, "add"), barber_form("Cem", 4, overrides=formset(OVERRIDES, rows))
    )

    assert has_form_errors(response)
    assert not BarberServiceOverride.unscoped.exists()
    assert not Barber.unscoped.filter(name="Cem").exists()


def test_posting_another_shops_service_terms_row_changes_nothing(
    admin_session, shop_a, shop_b, two_shops_with_services
):
    """A hand-made POST names Shop B's row (its id) inside Shop A's Barber page."""
    service_a, service_b = two_shops_with_services
    barber_a = make_barber(shop_a, "Cem", 4)
    barber_b = make_barber(shop_b, "Dora", 4)
    theirs = make_override(barber_b, service_b, price="30.00", duration_minutes=45)
    admin_session.select(shop_a)
    rows = [{"id": theirs.pk, "barber": barber_a.pk} | new_override_row(service_a, price="1.00")]

    admin_session.post(
        url(Barber, "change", barber_a.pk),
        barber_form("Cem", 4, overrides=formset(OVERRIDES, rows, initial=1)),
    )

    theirs.refresh_from_db()
    assert (theirs.barber_id, theirs.service_id, str(theirs.price)) == (
        barber_b.pk,
        service_b.pk,
        "30.00",
    )
    assert not BarberServiceOverride.unscoped.filter(barber=barber_a).exists()


# =================================================================================================
# Decision 5: Barbers are retired with a leaving date, never deleted
# =================================================================================================


def test_barber_delete_page_is_refused(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 4)
    admin_session.select(shop_a)

    response = admin_session.get(url(Barber, "delete", barber.pk))

    assert response.status_code == 403


def test_confirming_a_barber_deletion_is_refused_and_the_barber_stays(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 4)
    admin_session.select(shop_a)

    response = admin_session.post(url(Barber, "delete", barber.pk), {"post": "yes"})

    assert response.status_code == 403
    assert Barber.unscoped.filter(pk=barber.pk).exists()


def test_delete_selected_is_not_offered_for_barbers_and_a_hand_made_bulk_post_deletes_nothing(
    admin_session, shop_a
):
    barber = make_barber(shop_a, "Cem", 4)
    admin_session.select(shop_a)

    page = admin_session.get(url(Barber, "changelist"))
    admin_session.post(
        url(Barber, "changelist"),
        {"action": "delete_selected", "_selected_action": [barber.pk], "post": "yes"},
    )

    action_form = page.context.get("action_form")
    offered = [name for name, _label in action_form.fields["action"].choices] if action_form else []
    assert "delete_selected" not in offered
    assert Barber.unscoped.filter(pk=barber.pk).exists()


def test_barber_page_has_no_delete_link(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 4)
    admin_session.select(shop_a)

    response = admin_session.get(url(Barber, "change", barber.pk))

    assert response.status_code == 200
    assert url(Barber, "delete", barber.pk) not in response.content.decode()


def test_a_barber_is_retired_by_setting_a_leaving_date(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 4)
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Barber, "change", barber.pk), barber_form("Cem", 4, leaving_date="2027-09-30")
    )

    assert response.status_code == 302
    barber.refresh_from_db()
    assert barber.leaving_date == day(2027, 9, 30)


def test_rota_pattern_closure_and_absence_can_still_be_deleted(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 4)
    pattern = make_rota(barber, {}, starts_on=day(2027, 6, 7))
    closure = make_closure(shop_a, local(day(2027, 8, 2), "09:00"), local(day(2027, 8, 2), "12:00"))
    absence = make_absence(barber, local(day(2027, 8, 2), "09:00"), local(day(2027, 8, 2), "12:00"))
    admin_session.select(shop_a)

    for model, row in [(RotaPattern, pattern), (Closure, closure), (Absence, absence)]:
        admin_session.post(url(model, "delete", row.pk), {"post": "yes"})
        assert not model.unscoped.filter(pk=row.pk).exists(), model.__name__


def test_deleting_a_rota_pattern_removes_its_intervals(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 4)
    pattern = make_rota(barber, {0: [("10:00", "14:00")]}, starts_on=day(2027, 6, 7))
    admin_session.select(shop_a)

    admin_session.post(url(RotaPattern, "delete", pattern.pk), {"post": "yes"})

    assert not RotaInterval.unscoped.filter(pattern_id=pattern.pk).exists()


# =================================================================================================
# Decision 2 and 6: Rota patterns with their intervals
# =================================================================================================

START = "2027-01-04"  # a Monday


@pytest.fixture
def rota_shop(shop_a):
    """Shop A is open Monday to Saturday 09:00-19:00 and has one Barber, Cem."""
    open_shop(shop_a)
    return make_barber(shop_a, "Cem", 4)


def test_rota_pattern_with_intervals_is_saved_for_the_barber(admin_session, shop_a, rota_shop):
    admin_session.select(shop_a)
    rows = [new_interval_row(0, "10:00", "14:00"), new_interval_row(0, "15:00", "19:00")]

    response = admin_session.post(
        url(RotaPattern, "add"),
        rota_pattern_form(rota_shop, START, formset(INTERVALS, rows)),
    )

    assert response.status_code == 302
    pattern = RotaPattern.unscoped.get()
    assert (pattern.barber_id, pattern.starts_on, pattern.shop_id) == (
        rota_shop.pk,
        day(2027, 1, 4),
        shop_a.pk,
    )
    assert intervals_of(pattern) == [(0, t("10:00"), t("14:00")), (0, t("15:00"), t("19:00"))]
    assert {i.shop_id for i in RotaInterval.unscoped.all()} == {shop_a.pk}


def test_rota_intervals_that_touch_are_accepted(admin_session, shop_a, rota_shop):
    """One ends at 14:00, the next starts at 14:00: no overlap."""
    admin_session.select(shop_a)
    rows = [new_interval_row(1, "10:00", "14:00"), new_interval_row(1, "14:00", "18:00")]

    response = admin_session.post(
        url(RotaPattern, "add"), rota_pattern_form(rota_shop, START, formset(INTERVALS, rows))
    )

    assert response.status_code == 302
    assert RotaInterval.unscoped.count() == 2


def test_rota_interval_covering_exactly_the_opening_hours_is_accepted(
    admin_session, shop_a, rota_shop
):
    admin_session.select(shop_a)
    rows = [new_interval_row(2, "09:00", "19:00")]

    response = admin_session.post(
        url(RotaPattern, "add"), rota_pattern_form(rota_shop, START, formset(INTERVALS, rows))
    )

    assert response.status_code == 302


@pytest.mark.parametrize(
    "weekday, start, end",
    [
        (0, "08:00", "12:00"),  # starts before opening
        (0, "15:00", "19:01"),  # ends a minute after closing
        (6, "10:00", "14:00"),  # Sunday: the Shop is closed all day
    ],
    ids=["starts-before-opening", "ends-after-closing", "on-a-closed-day"],
)
def test_rota_interval_outside_the_opening_hours_is_a_form_error_and_saves_nothing(
    admin_session, shop_a, rota_shop, weekday, start, end
):
    admin_session.select(shop_a)
    rows = [new_interval_row(weekday, start, end)]

    response = admin_session.post(
        url(RotaPattern, "add"), rota_pattern_form(rota_shop, START, formset(INTERVALS, rows))
    )

    assert has_form_errors(response)
    assert not RotaPattern.unscoped.exists()
    assert not RotaInterval.unscoped.exists()


def test_rota_interval_that_ends_before_it_starts_is_a_form_error(admin_session, shop_a, rota_shop):
    admin_session.select(shop_a)
    rows = [new_interval_row(0, "14:00", "10:00")]

    response = admin_session.post(
        url(RotaPattern, "add"), rota_pattern_form(rota_shop, START, formset(INTERVALS, rows))
    )

    assert has_form_errors(response)
    assert not RotaInterval.unscoped.exists()


def test_new_rota_interval_overlapping_a_saved_one_is_a_form_error(
    admin_session, shop_a, rota_shop
):
    pattern = make_rota(rota_shop, {0: [("10:00", "14:00")]}, starts_on=day(2027, 1, 4))
    (saved,) = RotaInterval.unscoped.filter(pattern=pattern)
    admin_session.select(shop_a)
    rows = [existing_interval_row(saved), new_interval_row(0, "13:00", "16:00")]

    response = admin_session.post(
        url(RotaPattern, "change", pattern.pk),
        rota_pattern_form(rota_shop, START, formset(INTERVALS, rows, initial=1)),
    )

    assert has_form_errors(response)
    assert intervals_of(pattern) == [(0, t("10:00"), t("14:00"))]


def test_two_new_rota_intervals_that_overlap_each_other_are_a_form_error(
    admin_session, shop_a, rota_shop
):
    """Neither is saved yet when the other is checked, so the pair has to be compared as a set."""
    admin_session.select(shop_a)
    rows = [new_interval_row(0, "10:00", "14:00"), new_interval_row(0, "12:00", "16:00")]

    response = admin_session.post(
        url(RotaPattern, "add"), rota_pattern_form(rota_shop, START, formset(INTERVALS, rows))
    )

    assert has_form_errors(response)
    assert not RotaInterval.unscoped.exists()


def test_the_same_hours_on_different_weekdays_do_not_overlap(admin_session, shop_a, rota_shop):
    admin_session.select(shop_a)
    rows = [new_interval_row(0, "10:00", "14:00"), new_interval_row(1, "10:00", "14:00")]

    response = admin_session.post(
        url(RotaPattern, "add"), rota_pattern_form(rota_shop, START, formset(INTERVALS, rows))
    )

    assert response.status_code == 302


def test_a_rota_interval_can_be_changed_and_another_removed_in_one_save(
    admin_session, shop_a, rota_shop
):
    pattern = make_rota(
        rota_shop, {0: [("10:00", "14:00"), ("15:00", "19:00")]}, starts_on=day(2027, 1, 4)
    )
    morning, afternoon = RotaInterval.unscoped.filter(pattern=pattern).order_by("start")
    admin_session.select(shop_a)
    rows = [
        existing_interval_row(morning, end="13:00"),
        existing_interval_row(afternoon, delete=True),
    ]

    response = admin_session.post(
        url(RotaPattern, "change", pattern.pk),
        rota_pattern_form(rota_shop, START, formset(INTERVALS, rows, initial=2)),
    )

    assert response.status_code == 302
    assert intervals_of(pattern) == [(0, t("10:00"), t("13:00"))]


def test_two_rota_patterns_for_one_barber_starting_the_same_day_is_a_form_error(
    admin_session, shop_a, rota_shop
):
    make_rota(rota_shop, {}, starts_on=day(2027, 1, 4))
    admin_session.select(shop_a)

    response = admin_session.post(url(RotaPattern, "add"), rota_pattern_form(rota_shop, START))

    assert has_form_errors(response)
    assert RotaPattern.unscoped.count() == 1


def test_barber_dropdown_on_the_rota_pattern_form_lists_only_the_selected_shops_barbers(
    admin_session, shop_a, shop_b
):
    ours = make_barber(shop_a, "Cem", 1)
    make_barber(shop_b, "Fadenbart Zoltan", 1)
    admin_session.select(shop_a)

    response = admin_session.get(url(RotaPattern, "add"))

    assert {b.pk for b in response.context["adminform"].form.fields["barber"].queryset} == {ours.pk}
    assert "Fadenbart" not in response.content.decode()


def test_posting_another_shops_barber_for_a_rota_pattern_is_a_form_error_and_writes_nothing(
    admin_session, shop_a, shop_b
):
    theirs = make_barber(shop_b, "Fadenbart Zoltan", 1)
    admin_session.select(shop_a)

    response = admin_session.post(url(RotaPattern, "add"), rota_pattern_form(theirs, START))

    assert response.status_code == 200
    assert "barber" in field_errors(response)
    assert not RotaPattern.unscoped.exists()


# =================================================================================================
# Decision 2 and 6: Closures and Absences
# =================================================================================================


def test_barber_dropdown_on_the_absence_form_lists_only_the_selected_shops_barbers(
    admin_session, shop_a, shop_b
):
    ours = make_barber(shop_a, "Cem", 1)
    make_barber(shop_b, "Fadenbart Zoltan", 1)
    admin_session.select(shop_a)

    response = admin_session.get(url(Absence, "add"))

    assert {b.pk for b in response.context["adminform"].form.fields["barber"].queryset} == {ours.pk}
    assert "Fadenbart" not in response.content.decode()


def test_barber_dropdown_on_an_existing_absence_lists_only_the_selected_shops_barbers(
    admin_session, shop_a, shop_b
):
    ours = make_barber(shop_a, "Cem", 1)
    make_barber(shop_b, "Fadenbart Zoltan", 1)
    absence = make_absence(ours, local(day(2027, 8, 2), "09:00"), local(day(2027, 8, 2), "12:00"))
    admin_session.select(shop_a)

    response = admin_session.get(url(Absence, "change", absence.pk))

    assert {b.pk for b in response.context["adminform"].form.fields["barber"].queryset} == {ours.pk}


def test_posting_another_shops_barber_for_an_absence_is_a_form_error_and_writes_nothing(
    admin_session, shop_a, shop_b
):
    theirs = make_barber(shop_b, "Fadenbart Zoltan", 1)
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Absence, "add"),
        {"barber": theirs.pk} | period_form("2027-08-02", "2027-08-02", "09:00:00", "12:00:00"),
    )

    assert response.status_code == 200
    assert "barber" in field_errors(response)
    assert not Absence.unscoped.exists()


def test_moving_an_absence_to_another_shops_barber_is_rejected(admin_session, shop_a, shop_b):
    ours = make_barber(shop_a, "Cem", 1)
    theirs = make_barber(shop_b, "Fadenbart Zoltan", 1)
    absence = make_absence(ours, local(day(2027, 8, 2), "09:00"), local(day(2027, 8, 2), "12:00"))
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Absence, "change", absence.pk),
        {"barber": theirs.pk} | period_form("2027-08-02", "2027-08-02", "09:00:00", "12:00:00"),
    )

    assert response.status_code == 200
    absence.refresh_from_db()
    assert absence.barber_id == ours.pk


def test_absence_for_a_barber_of_the_selected_shop_is_saved(admin_session, shop_a):
    barber = make_barber(shop_a, "Cem", 1)
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Absence, "add"),
        {"barber": barber.pk} | period_form("2027-08-02", "2027-08-03", "09:00:00", "12:00:00"),
    )

    assert response.status_code == 302
    absence = Absence.unscoped.get()
    assert (absence.barber_id, absence.shop_id) == (barber.pk, shop_a.pk)


def test_closure_that_ends_before_it_starts_is_a_form_error_not_a_server_error(
    admin_session, shop_a
):
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Closure, "add"), period_form("2027-08-02", "2027-08-01", "09:00:00", "12:00:00")
    )

    assert response.status_code == 200
    assert not Closure.unscoped.exists()


def test_closure_that_ends_exactly_when_it_starts_is_a_form_error(admin_session, shop_a):
    """Boundary: a Closure must last some time."""
    admin_session.select(shop_a)

    response = admin_session.post(
        url(Closure, "add"), period_form("2027-08-02", "2027-08-02", "09:00:00", "09:00:00")
    )

    assert response.status_code == 200
    assert not Closure.unscoped.exists()


# =================================================================================================
# Decision 3: Appointments are read-only
# =================================================================================================


@pytest.fixture
def tokyo_appointment():
    """A Shop in a zone far from Berlin (UTC+9, no daylight saving), so a time shown in Berlin or
    UTC time can never be mistaken for the Shop's. Booked 10:20-10:50 Tokyo time."""
    from zoneinfo import ZoneInfo

    shop = ShopFactory(name="Tokyo Cuts", slug="tokyo-cuts", time_zone="Asia/Tokyo")
    barber = make_barber(shop, "Kenji", 1)
    service = ServiceFactory(
        shop=shop, name_de="Skin Fade", name_en="Skin fade", default_price="25.00"
    )
    appointment = make_appointment(
        barber,
        service,
        local(day(2027, 5, 3), "10:20", tz=ZoneInfo("Asia/Tokyo")),
        source="STAFF",
        price="27.50",
    )
    return shop, appointment


def test_appointment_list_shows_barber_service_time_status_source_and_price(
    admin_session, tokyo_appointment
):
    shop, appointment = tokyo_appointment
    admin_session.select(shop)

    response = admin_session.get(url(Appointment, "changelist"), **EN)

    body = response.content.decode()
    assert response.status_code == 200
    for expected in ["Kenji", "Skin fade", "10:20", "10:50", "Booked", "Staff Entry", "27.50"]:
        assert expected in body, expected


def test_appointment_detail_shows_the_same_facts(admin_session, tokyo_appointment):
    shop, appointment = tokyo_appointment
    admin_session.select(shop)

    response = admin_session.get(url(Appointment, "change", appointment.pk), **EN)

    body = response.content.decode()
    assert response.status_code == 200
    for expected in ["Kenji", "Skin fade", "10:20", "10:50", "Booked", "Staff Entry", "27.50"]:
        assert expected in body, expected


@pytest.mark.parametrize("page", ["changelist", "change"])
def test_appointment_times_are_shown_in_the_shops_time_zone_not_berlin_or_utc(
    admin_session, tokyo_appointment, page
):
    """10:20 in Tokyo is 03:20 in Berlin and 01:20 UTC (likewise 10:50, 03:50, 01:50)."""
    shop, appointment = tokyo_appointment
    admin_session.select(shop)
    args = [appointment.pk] if page == "change" else []

    response = admin_session.get(url(Appointment, page, *args), **EN)

    body = response.content.decode()
    assert "10:20" in body
    for wrong in ["3:20", "1:20", "3:50", "1:50"]:
        assert wrong not in body, wrong


def test_appointment_detail_page_has_no_save_buttons(admin_session, tokyo_appointment):
    shop, appointment = tokyo_appointment
    admin_session.select(shop)

    response = admin_session.get(url(Appointment, "change", appointment.pk))

    body = response.content.decode()
    assert response.status_code == 200
    assert 'name="_save"' not in body
    assert 'name="_addanother"' not in body
    assert url(Appointment, "delete", appointment.pk) not in body


def test_appointment_list_offers_no_add_link(admin_session, tokyo_appointment):
    shop, _ = tokyo_appointment
    admin_session.select(shop)

    response = admin_session.get(url(Appointment, "changelist"))

    assert url(Appointment, "add") not in response.content.decode()


def test_adding_an_appointment_in_the_admin_is_refused(admin_session, tokyo_appointment):
    shop, appointment = tokyo_appointment
    admin_session.select(shop)

    page = admin_session.get(url(Appointment, "add"))
    posted = admin_session.post(
        url(Appointment, "add"),
        {
            "barber": appointment.barber_id,
            "service": appointment.service_id,
            "starts_at_0": "2027-05-04",
            "starts_at_1": "10:00:00",
            "ends_at_0": "2027-05-04",
            "ends_at_1": "10:30:00",
            "duration_minutes": "30",
            "price": "10.00",
            "status": "booked",
            "source": "staff",
        },
    )

    assert (page.status_code, posted.status_code) == (403, 403)
    assert Appointment.unscoped.count() == 1


def test_changing_an_appointment_in_the_admin_is_refused(admin_session, tokyo_appointment):
    shop, appointment = tokyo_appointment
    original_start = appointment.starts_at
    admin_session.select(shop)

    response = admin_session.post(
        url(Appointment, "change", appointment.pk),
        {
            "barber": appointment.barber_id,
            "service": appointment.service_id,
            "starts_at_0": "2027-05-03",
            "starts_at_1": "11:00:00",
            "ends_at_0": "2027-05-03",
            "ends_at_1": "11:30:00",
            "duration_minutes": "30",
            "price": "1.00",
            "status": "cancelled",
            "source": "staff",
            "note": "Gehackt",
        },
    )

    assert response.status_code == 403
    appointment.refresh_from_db()
    assert (appointment.status, str(appointment.price), appointment.note) == ("booked", "27.50", "")
    assert appointment.starts_at == original_start


def test_deleting_an_appointment_in_the_admin_is_refused(admin_session, tokyo_appointment):
    shop, appointment = tokyo_appointment
    admin_session.select(shop)

    page = admin_session.get(url(Appointment, "delete", appointment.pk))
    posted = admin_session.post(url(Appointment, "delete", appointment.pk), {"post": "yes"})

    assert (page.status_code, posted.status_code) == (403, 403)
    assert Appointment.unscoped.filter(pk=appointment.pk).exists()


def test_bulk_deleting_appointments_by_a_hand_made_post_deletes_nothing(
    admin_session, tokyo_appointment
):
    shop, appointment = tokyo_appointment
    admin_session.select(shop)

    page = admin_session.get(url(Appointment, "changelist"))
    admin_session.post(
        url(Appointment, "changelist"),
        {"action": "delete_selected", "_selected_action": [appointment.pk], "post": "yes"},
    )

    action_form = page.context.get("action_form")
    offered = [name for name, _label in action_form.fields["action"].choices] if action_form else []
    assert "delete_selected" not in offered
    assert Appointment.unscoped.filter(pk=appointment.pk).exists()


# =================================================================================================
# Decision 4: "N Appointments no longer fit" after a save that can cause it
# =================================================================================================
#
# The warning counts what ``affected_appointments`` reports for the whole Shop, so every test here
# starts from ``make_rota_world``: one Appointment that fits everything, on a Monday at least two
# weeks ahead. Closures and the like are entered as whole days around that Monday, so the answer
# does not depend on which time zone the admin reads date-times in.

APPOINTMENTS_URL = "/admin/booking/appointment/"


@pytest.fixture
def world(shop_a):
    return make_rota_world(shop_a)


def whole_days(world, before=1, after=1):
    return period_form(
        world.monday - datetime.timedelta(days=before),
        world.monday + datetime.timedelta(days=after),
        "00:00:00",
        "23:00:00",
    )


def far_away_days(world):
    far = world.monday + datetime.timedelta(days=300)
    return period_form(far, far, "09:00:00", "12:00:00")


def add_closure(admin_session, world, data, **extra):
    admin_session.select(world.shop)
    return admin_session.post(url(Closure, "add"), data, **extra)


def add_absence(admin_session, world, data, **extra):
    admin_session.select(world.shop)
    return admin_session.post(url(Absence, "add"), {"barber": world.barber.pk} | data, **extra)


def second_appointment(world):
    return make_appointment(world.barber, world.service, world.on("11:00"))


def test_appointment_that_fits_is_not_reported_before_anything_changes(admin_session, world):
    """Control for the tests below: the starting position really is clean."""
    response = add_closure(admin_session, world, far_away_days(world), **EN)

    assert response.status_code == 302
    assert warning_messages(response) == []


def test_closure_over_an_appointment_warns_with_the_count(admin_session, world):
    response = add_closure(admin_session, world, whole_days(world), **EN)

    assert response.status_code == 302
    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")
    assert "no longer fit" in message


def test_closure_warning_counts_every_affected_appointment(admin_session, world):
    second_appointment(world)

    response = add_closure(admin_session, world, whole_days(world), **EN)

    (message,) = warning_messages(response)
    assert counted(message) == (2, "Appointments")


def test_editing_an_existing_closure_to_cover_an_appointment_warns(admin_session, world):
    closure = make_closure(
        world.shop,
        world.on("09:00", days=300),
        world.on("12:00", days=300),
    )
    admin_session.select(world.shop)

    response = admin_session.post(url(Closure, "change", closure.pk), whole_days(world), **EN)

    assert response.status_code == 302
    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_absence_of_the_barber_warns(admin_session, world):
    response = add_absence(admin_session, world, whole_days(world), **EN)

    assert response.status_code == 302
    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_absence_of_another_barber_does_not_warn(admin_session, world):
    other = make_barber(world.shop, "Ben", 2)
    admin_session.select(world.shop)

    response = admin_session.post(
        url(Absence, "add"), {"barber": other.pk} | whole_days(world), **EN
    )

    assert response.status_code == 302
    assert warning_messages(response) == []


def test_new_rota_pattern_that_leaves_an_appointment_without_a_rota_warns(admin_session, world):
    """From the week before, the Barber works Tuesdays only: the Monday 10:00 has no Rota."""
    admin_session.select(world.shop)
    starts = world.monday - datetime.timedelta(days=7)
    rows = [new_interval_row(1, "10:00", "14:00")]

    response = admin_session.post(
        url(RotaPattern, "add"),
        rota_pattern_form(world.barber, starts, formset(INTERVALS, rows)),
        **EN,
    )

    assert response.status_code == 302
    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_new_rota_pattern_that_still_covers_the_appointment_does_not_warn(admin_session, world):
    admin_session.select(world.shop)
    starts = world.monday - datetime.timedelta(days=7)
    rows = [new_interval_row(0, "10:00", "10:30")]  # exactly the Appointment's time

    response = admin_session.post(
        url(RotaPattern, "add"),
        rota_pattern_form(world.barber, starts, formset(INTERVALS, rows)),
        **EN,
    )

    assert response.status_code == 302
    assert warning_messages(response) == []


def test_removing_a_rota_interval_from_an_existing_pattern_warns(admin_session, world):
    """Only the intervals change here, not the pattern itself."""
    pattern = make_rota(
        world.barber,
        {0: [("09:00", "19:00")]},
        starts_on=world.monday - datetime.timedelta(days=7),
    )
    (monday_hours,) = RotaInterval.unscoped.filter(pattern=pattern)
    admin_session.select(world.shop)
    rows = [existing_interval_row(monday_hours, delete=True)]

    response = admin_session.post(
        url(RotaPattern, "change", pattern.pk),
        rota_pattern_form(world.barber, pattern.starts_on, formset(INTERVALS, rows, initial=1)),
        **EN,
    )

    assert response.status_code == 302
    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_leaving_date_on_the_day_of_an_appointment_warns(admin_session, world):
    """Boundary: from the leaving date on the Barber has no Rota, so that day is affected."""
    admin_session.select(world.shop)

    response = admin_session.post(
        url(Barber, "change", world.barber.pk),
        barber_form("Ali", 1, leaving_date=world.monday.isoformat()),
        **EN,
    )

    assert response.status_code == 302
    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_leaving_date_the_day_after_the_last_appointment_does_not_warn(admin_session, world):
    admin_session.select(world.shop)
    day_after = world.monday + datetime.timedelta(days=1)

    response = admin_session.post(
        url(Barber, "change", world.barber.pk),
        barber_form("Ali", 1, leaving_date=day_after.isoformat()),
        **EN,
    )

    assert response.status_code == 302
    assert warning_messages(response) == []


def test_saving_a_barber_with_nothing_affected_shows_no_warning(admin_session, world):
    admin_session.select(world.shop)

    response = admin_session.post(
        url(Barber, "change", world.barber.pk), barber_form("Ali Neu", 1), **EN
    )

    assert response.status_code == 302
    assert warning_messages(response) == []


def test_closure_that_ends_when_the_appointment_starts_does_not_warn(admin_session, world):
    """Boundary: the closure runs up to 10:00 and the Appointment starts at 10:00."""
    data = period_form(world.monday, world.monday, "00:00:00", "10:00:00")

    response = add_closure(admin_session, world, data, **EN)

    assert response.status_code == 302
    assert warning_messages(response) == []


def test_closure_that_fails_validation_shows_the_form_and_no_warning(admin_session, world):
    data = period_form(world.monday, world.monday - datetime.timedelta(days=1))

    response = add_closure(admin_session, world, data, **EN)

    assert response.status_code == 200
    assert warning_messages(response) == []


def test_warning_links_to_the_appointment_list(admin_session, world):
    response = add_closure(admin_session, world, whole_days(world), **EN)

    (message,) = warning_messages(response)
    assert reverse("admin:booking_appointment_changelist") == APPOINTMENTS_URL
    assert APPOINTMENTS_URL in message


def test_appointment_list_the_warning_links_to_shows_the_affected_appointments(
    admin_session, world
):
    add_closure(admin_session, world, whole_days(world), **EN)

    response = admin_session.get(APPOINTMENTS_URL)

    assert world.appointment.pk in {a.pk for a in response.context["cl"].result_list}


def test_the_affected_appointments_are_left_booked_and_unchanged(admin_session, world):
    """Existing Appointments are never auto-cancelled by a Closure or Absence."""
    add_closure(admin_session, world, whole_days(world), **EN)
    add_absence(admin_session, world, whole_days(world), **EN)

    appointment = Appointment.unscoped.get(pk=world.appointment.pk)
    assert appointment.status == Appointment.Status.BOOKED
    assert appointment.starts_at == world.appointment.starts_at


def test_warning_counts_appointments_that_were_already_broken_before_this_save(
    admin_session, world
):
    """The warning reports the Shop's whole list of affected Appointments, as
    ``affected_appointments`` returns it, not only those this save caused."""
    make_closure(world.shop, world.on("09:00"), world.on("12:00"))
    admin_session.select(world.shop)

    response = admin_session.post(url(Closure, "add"), far_away_days(world), **EN)

    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_another_shops_broken_appointments_are_not_counted(admin_session, world, shop_b):
    """Tenant isolation: Shop B has an Appointment under a Closure; Shop A's save is clean."""
    theirs = make_rota_world(shop_b, barber_name="Dora")
    make_closure(shop_b, theirs.on("09:00"), theirs.on("12:00"))

    response = add_closure(admin_session, world, far_away_days(world), **EN)

    assert warning_messages(response) == []


def test_warning_counts_only_the_selected_shops_appointments(admin_session, world, shop_b):
    theirs = make_rota_world(shop_b, barber_name="Dora")
    make_appointment(theirs.barber, theirs.service, theirs.on("11:00"))
    make_closure(shop_b, theirs.on("09:00"), theirs.on("13:00"))

    response = add_closure(admin_session, world, whole_days(world), **EN)

    (message,) = warning_messages(response)
    assert counted(message) == (1, "Appointment")


def test_warning_uses_the_singular_for_one_appointment_and_the_plural_for_several(
    admin_session, world
):
    one = add_closure(admin_session, world, whole_days(world), **EN)
    (single,) = warning_messages(one)
    admin_session.get(reverse("admin:index"))  # shows, and so clears, the first warning
    second_appointment(world)
    two = admin_session.post(url(Closure, "add"), whole_days(world, before=2), **EN)
    (plural,) = warning_messages(two)

    assert counted(single) == (1, "Appointment")
    assert counted(plural) == (2, "Appointments")


def test_warning_is_in_german_for_a_german_operator(admin_session, world):
    second_appointment(world)

    response = add_closure(admin_session, world, whole_days(world), **DE)

    (message,) = warning_messages(response)
    assert counted(message) == (2, "Termine")
    assert "Appointment" not in message
    assert APPOINTMENTS_URL in message


def test_german_warning_uses_the_singular_for_one_appointment(admin_session, world):
    response = add_closure(admin_session, world, whole_days(world), **DE)

    (message,) = warning_messages(response)
    assert counted(message) == (1, "Termin")
    assert "Appointment" not in message


def test_warning_text_differs_between_the_two_languages(admin_session, world):
    english = add_closure(admin_session, world, whole_days(world), **EN)
    in_english = warning_messages(english)
    german = admin_session.post(url(Closure, "add"), whole_days(world, before=2), **DE)
    in_german = warning_messages(german)

    assert in_english and in_german and in_english != in_german


def test_warning_page_renders_after_following_the_redirect(admin_session, world):
    """The message is shown on the page the Operator lands on (the Closure list)."""
    admin_session.select(world.shop)

    response = admin_session.post(url(Closure, "add"), whole_days(world), follow=True, **EN)

    assert response.status_code == 200
    texts = [str(m) for m in response.context["messages"] if m.level_tag == "warning"]
    assert len(texts) == 1
    assert counted(texts[0]) == (1, "Appointment")
