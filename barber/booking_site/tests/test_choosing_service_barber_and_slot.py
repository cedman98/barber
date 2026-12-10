"""Steps 1 to 4 of the flow: Service, Barber, day and Slot (spec 2)."""

import re

import pytest

from barber.booking.tests.factories import make_override
from barber.booking_site.tests.support import (
    at,
    booking,
    details_form,
    details_url,
    get,
    local,
    messages,
    post,
    starts_in,
    text,
    url,
)


def test_the_service_list_has_each_online_service_with_price_range_and_duration(world, web):
    body = text(get(web, url("booking:services")))
    # Skin fade: 25 EUR / 30 min by default, Ben charges 30 EUR for 45 min.
    assert "Skin Fade" in body
    assert "25" in body
    assert "30" in body
    assert "45" in body
    # Beard trim: only Ben offers it, at the default 12 EUR for 15 min.
    assert "Bartpflege" in body
    assert "12" in body


def test_the_service_list_is_in_english_under_en(world, web):
    body = text(get(web, url("booking:services", lang="en")))
    assert "Beard trim" in body
    assert "Bartpflege" not in body


def test_a_staff_entry_only_service_is_not_offered_online(world, web):
    assert "Farbe" not in text(get(web, url("booking:services")))
    assert "Colour" not in text(get(web, url("booking:services", lang="en")))


@pytest.mark.parametrize(
    "path",
    [
        lambda w: url("booking:barbers", service=w.colour.pk),
        lambda w: url("booking:days", service=w.colour.pk, barber="any"),
        lambda w: url("booking:slots", service=w.colour.pk, barber="any", date="2027-03-08"),
        lambda w: details_url(w, service=w.colour),
    ],
)
def test_a_staff_entry_only_service_cannot_be_reached_by_a_crafted_url(world, web, path):
    assert get(web, path(world)).status_code in (400, 404)


def test_a_staff_entry_only_service_cannot_be_booked_by_a_crafted_post(world, web, committed):
    with committed():
        response = post(web, details_url(world, service=world.colour), details_form())
    assert response.status_code in (200, 400, 404)
    assert response.status_code != 302
    assert booking.Appointment.objects.count() == 0
    assert messages(world.shop) == []


def test_a_service_that_no_barber_offers_is_not_listed(world, web):
    make_override(world.ben, world.beard_trim, offered=False)
    assert "Bartpflege" not in text(get(web, url("booking:services")))


def test_the_barbers_page_has_any_first_then_barbers_in_display_order_with_their_price(world, web):
    body = text(get(web, url("booking:barbers", lang="en", service=world.skin_fade.pk)))
    ali, ben = re.search(r"\bAli\b", body), re.search(r"\bBen\b", body)
    assert ali and ben
    assert body.lower().index("any") < ali.start() < ben.start()
    assert "30" in body[ben.start() :]  # Ben's own price for a Skin fade


def test_the_barbers_page_leaves_out_a_barber_who_does_not_offer_the_service(world, web):
    body = text(get(web, url("booking:barbers", lang="en", service=world.beard_trim.pk)))
    assert re.search(r"\bBen\b", body)
    assert not re.search(r"\bAli\b", body)


def test_the_days_page_links_days_with_slots_and_leaves_out_closed_days(world, web):
    body = text(get(web, url("booking:days", service=world.skin_fade.pk, barber="any")))
    assert "date=2027-03-08" in body  # an ordinary Monday
    assert "date=2027-03-14" not in body  # a Sunday: the Shop is closed


def test_the_days_page_stops_at_the_booking_horizon(world, web):
    body = text(get(web, url("booking:days", service=world.skin_fade.pk, barber="any")))
    assert "date=2027-04-12" in body  # today + 42 days
    assert "date=2027-04-13" not in body


def test_a_barber_who_is_not_working_that_day_has_no_slots_that_day(world, web):
    # Ali's Rota has no Saturday; Ben works Saturdays.
    path = url("booking:days", service=world.skin_fade.pk, barber=world.ali.pk)
    assert "date=2027-03-13" not in text(get(web, path))
    path = url("booking:days", service=world.skin_fade.pk, barber=world.ben.pk)
    assert "date=2027-03-13" in text(get(web, path))


def test_the_slots_page_shows_the_barbers_slots_and_skips_his_lunch_gap(world, web):
    path = url("booking:slots", service=world.skin_fade.pk, barber=world.ali.pk, date="2027-03-08")
    body = text(get(web, path))
    assert "10:00" in body
    assert "13:30" in body  # the last 30-minute Slot before the break
    assert "13:45" not in body  # would run into the break at 14:00
    assert "14:30" not in body  # inside the break
    assert "15:00" in body
    assert "09:00" not in body  # before Ali's Rota starts


def test_slot_links_carry_the_start_as_iso_utc(world, web):
    path = url("booking:slots", service=world.skin_fade.pk, barber=world.ali.pk, date="2027-03-08")
    starts = starts_in(text(get(web, path)))
    assert "2027-03-08T09:00:00Z" in starts  # 10:00 Berlin, winter time (UTC+1)


def test_slot_links_follow_summer_time_after_the_clocks_change(world, web):
    path = url("booking:slots", service=world.skin_fade.pk, barber=world.ali.pk, date="2027-03-29")
    starts = starts_in(text(get(web, path)))
    assert "2027-03-29T08:00:00Z" in starts  # 10:00 Berlin, summer time (UTC+2)
    assert "2027-03-29T07:00:00Z" not in starts  # 09:00 Berlin: before Ali's Rota


def test_any_barber_slots_are_the_union_of_both_barbers(world, web):
    path = url("booking:slots", service=world.skin_fade.pk, barber="any", date="2027-03-08")
    body = text(get(web, path))
    assert "09:00" in body  # Ben only
    assert "14:30" in body  # Ben only: Ali is on his break


def test_a_slot_that_is_already_booked_is_no_longer_listed(world, web):
    from barber.booking.tests.factories import make_appointment

    make_appointment(world.ali, world.skin_fade, at("10:00"))
    path = url("booking:slots", service=world.skin_fade.pk, barber=world.ali.pk, date="2027-03-08")
    starts = starts_in(text(get(web, path)))
    assert "2027-03-08T09:00:00Z" not in starts
    assert "2027-03-08T09:30:00Z" in starts


def test_slots_follow_the_clock_the_views_are_given(world, web, clock):
    clock.set(local("2027-03-08", "09:30"))  # Minimum Notice is 60 minutes
    path = url("booking:slots", service=world.skin_fade.pk, barber=world.ali.pk, date="2027-03-08")
    starts = starts_in(text(get(web, path)))
    assert "2027-03-08T09:00:00Z" not in starts  # 10:00 is too soon
    assert "2027-03-08T10:00:00Z" in starts  # 11:00 is more than an hour away


@pytest.mark.parametrize("date", ["not-a-date", "2027-13-40", "", "2027-03-08T10:00"])
def test_a_malformed_date_is_refused_cleanly(world, web, date):
    path = url("booking:slots", service=world.skin_fade.pk, barber="any", date=date)
    assert get(web, path).status_code in (400, 404)


def test_a_date_beyond_the_booking_horizon_has_no_slots(world, web):
    path = url("booking:slots", service=world.skin_fade.pk, barber="any", date="2027-06-01")
    response = get(web, path)
    assert response.status_code in (200, 400, 404)
    assert starts_in(text(response)) == []


@pytest.mark.parametrize("barber", ["nobody", "0", "-1"])
def test_a_nonsense_barber_is_not_found(world, web, barber):
    path = url("booking:days", service=world.skin_fade.pk, barber=barber)
    assert get(web, path).status_code in (400, 404)


def test_a_barber_who_does_not_offer_the_service_cannot_be_chosen(world, web):
    path = url("booking:days", service=world.beard_trim.pk, barber=world.ali.pk)
    assert get(web, path).status_code in (400, 404)
    path = url("booking:slots", service=world.beard_trim.pk, barber=world.ali.pk, date="2027-03-08")
    assert get(web, path).status_code in (400, 404)
