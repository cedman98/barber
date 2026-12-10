"""Abuse limits (spec 5), form errors, CSRF and privacy (spec 6)."""

import datetime
import re

import pytest
from django.test import Client

from barber.booking.tests.factories import make_appointment
from barber.booking_site.tests.support import (
    A_HOST,
    B_HOST,
    NOW,
    PHONE_LOCAL,
    at,
    attach,
    booking,
    details_form,
    details_url,
    get,
    latest_code,
    make_client,
    messages,
    post,
    start_booking,
    text,
    url,
    verification_messages,
)
from barber.clients import manage_links

# --- Per device or IP limit ---------------------------------------------------------------------


def _phone(index):
    return f"+49151000{index:05d}"


def _start_with_new_phone(web, world, committed, index, *, ip="10.0.0.1", host=A_HOST):
    return start_booking(web, world, committed, phone=_phone(index), ip=ip, host=host)


def test_ten_verification_starts_from_one_ip_in_an_hour_are_allowed(world, web, committed):
    for index in range(10):
        response = _start_with_new_phone(web, world, committed, index)
        assert response.status_code == 302, f"start {index + 1}"
    assert len(verification_messages(world)) == 10


def test_the_eleventh_start_from_one_ip_in_an_hour_is_refused(world, web, committed):
    for index in range(10):
        _start_with_new_phone(web, world, committed, index)
    response = _start_with_new_phone(web, world, committed, 10)
    assert response.status_code != 302
    assert response.status_code < 500
    assert len(verification_messages(world)) == 10
    assert booking.Appointment.objects.count() == 0


def test_a_different_ip_is_not_held_back_by_another_ips_limit(world, web, committed):
    for index in range(10):
        _start_with_new_phone(web, world, committed, index)
    response = _start_with_new_phone(web, world, committed, 10, ip="10.0.0.2")
    assert response.status_code == 302


def test_after_an_hour_the_ip_may_start_again(world, web, committed, clock):
    for index in range(10):
        _start_with_new_phone(web, world, committed, index)
    clock.set(NOW + datetime.timedelta(hours=1, minutes=1))
    response = _start_with_new_phone(web, world, committed, 10)
    assert response.status_code == 302


def test_the_ip_limit_counts_per_shop(world, other_world, web, committed):
    for index in range(10):
        _start_with_new_phone(web, world, committed, index)
    other_start = details_url(other_world)
    with committed():
        response = post(web, other_start, details_form(phone=_phone(50)), host=B_HOST)
    assert response.status_code == 302


def test_an_unfinished_start_still_counts_towards_the_ip_limit(world, web, committed):
    # Codes are sent when a Client starts, whether or not they ever enter it.
    for index in range(10):
        _start_with_new_phone(web, world, committed, index)
    assert booking.Appointment.objects.count() == 0
    assert _start_with_new_phone(web, world, committed, 11).status_code != 302


def test_a_form_with_an_error_does_not_use_up_the_ip_limit(world, web, committed):
    for _ in range(12):
        start_booking(web, world, committed, phone="nonsense")
    assert _start_with_new_phone(web, world, committed, 1).status_code == 302


def test_a_fourth_code_for_the_same_phone_in_an_hour_shows_a_friendly_page(world, web, committed):
    for _ in range(3):
        assert start_booking(web, world, committed).status_code == 302
    response = start_booking(web, world, committed)
    assert response.status_code in (200, 429)
    assert response.status_code != 500
    assert len(verification_messages(world)) == 3


# --- Form errors --------------------------------------------------------------------------------


@pytest.mark.parametrize("phone", ["abc", "12", "+99 99999", ""])
def test_an_invalid_phone_is_a_form_error_and_nothing_is_sent(world, web, committed, phone):
    response = start_booking(web, world, committed, phone=phone)
    assert response.status_code == 200
    assert "Kai Kruse" in text(response)
    assert verification_messages(world) == []


def test_a_missing_name_is_a_form_error(world, web, committed):
    response = start_booking(web, world, committed, name="")
    assert response.status_code == 200
    assert verification_messages(world) == []


def test_choosing_email_without_an_email_address_is_a_form_error(world, web, committed):
    response = start_booking(web, world, committed, channel="email", email="")
    assert response.status_code == 200
    assert verification_messages(world) == []


def test_an_unknown_channel_is_a_form_error(world, web, committed):
    response = start_booking(web, world, committed, channel="carrier-pigeon")
    assert response.status_code == 200
    assert verification_messages(world) == []


def test_sms_required_is_a_form_error_that_says_to_use_sms(world, web, committed):
    make_client(world.shop, email="kai@example.org", channel="EMAIL")
    response = start_booking(web, world, committed, channel="email", email="other@example.org")
    assert response.status_code == 200
    assert "sms" in text(response).lower()
    assert "other@example.org" in text(response)
    assert verification_messages(world) == []


# --- CSRF ---------------------------------------------------------------------------------------


def test_every_form_carries_a_csrf_token(world, web):
    assert "csrfmiddlewaretoken" in text(get(web, details_url(world)))


def test_the_details_form_is_refused_without_a_csrf_token(world, committed):
    strict = Client(enforce_csrf_checks=True)
    with committed():
        response = post(strict, details_url(world), details_form())
    assert response.status_code == 403
    assert messages(world.shop) == []


def test_the_details_form_is_accepted_with_the_csrf_token_from_the_page(world, committed):
    strict = Client(enforce_csrf_checks=True)
    page = get(strict, details_url(world))
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', text(page)).group(1)
    with committed():
        response = post(strict, details_url(world), details_form() | {"csrfmiddlewaretoken": token})
    assert response.status_code == 302


def test_the_code_form_is_refused_without_a_csrf_token(world, web, committed):
    start_booking(web, world, committed)
    code = latest_code(world)
    strict = Client(enforce_csrf_checks=True)
    strict.cookies = web.cookies
    with committed():
        response = post(strict, url("booking:verify"), {"code": code})
    assert response.status_code == 403
    assert booking.Appointment.objects.count() == 0


def test_cancelling_is_refused_without_a_csrf_token(world):
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    token = manage_links.create(made, now=NOW)
    response = post(Client(enforce_csrf_checks=True), url("booking:manage_cancel", token))
    assert response.status_code == 403
    made.refresh_from_db()
    assert made.status == booking.Appointment.Status.BOOKED


def test_rescheduling_is_refused_without_a_csrf_token(world):
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    token = manage_links.create(made, now=NOW)
    response = post(
        Client(enforce_csrf_checks=True),
        url("booking:manage_reschedule", token),
        {"start": "2027-03-09T10:00:00Z"},
    )
    assert response.status_code == 403
    made.refresh_from_db()
    assert made.starts_at == at("10:00")


# --- No Client data in URLs -----------------------------------------------------------------------


def test_no_phone_or_email_appears_in_any_url_of_the_flow(world, web, committed):
    form = {"phone": PHONE_LOCAL, "email": "kai@example.org", "channel": "sms", "name": "Kai Kruse"}
    first = start_booking(web, world, committed, **form)
    with committed():
        second = post(web, url("booking:verify"), {"code": latest_code(world)})
    third = get(web, url("booking:done"))
    for response in (first, second):
        location = response["Location"]
        for secret in ("15112345678", "0151", "kai", "example.org", "Kruse", "%40", "@"):
            assert secret not in location, f"{secret!r} in {location!r}"
    assert third.status_code == 200


def test_the_manage_link_token_is_the_only_client_specific_part_of_its_urls(world, web):
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    token = manage_links.create(made, now=NOW)
    page = text(get(web, url("booking:manage", token)))
    for link in re.findall(r'(?:href|action)="([^"]*)"', page):
        assert "15112345678" not in link
        assert "Kai" not in link
        assert "%2B49" not in link


# --- Privacy ------------------------------------------------------------------------------------


def test_the_details_page_links_to_the_shops_datenschutz_page(world, web):
    world.shop.privacy_url = "https://kiezschnitt.example/datenschutz"
    world.shop.save()
    assert 'href="https://kiezschnitt.example/datenschutz"' in text(get(web, details_url(world)))


def _booking_pages(world):
    return [
        url("booking:services"),
        url("booking:barbers", service=world.skin_fade.pk),
        url("booking:days", service=world.skin_fade.pk, barber="any"),
        url("booking:slots", service=world.skin_fade.pk, barber="any", date="2027-03-08"),
        details_url(world),
    ]


def test_booking_pages_load_nothing_from_other_hosts(world, web):
    for path in _booking_pages(world):
        body = text(get(web, path))
        for tag in re.findall(r"<(?:script|link|img|iframe)\b[^>]*>", body, flags=re.I):
            assert not re.search(r"(?:src|href)=[\"']?(?:https?:)?//", tag, flags=re.I), (path, tag)
        assert "fonts.googleapis" not in body
        assert "googletagmanager" not in body


def test_the_details_page_says_what_is_stored_and_why(world, web):
    body = text(get(web, details_url(world, lang="en"))).lower()
    assert "store" in body
    assert "phone" in body


def test_the_details_page_asks_for_nothing_beyond_name_phone_email_channel_and_note(world, web):
    body = text(get(web, details_url(world)))
    fields = set(re.findall(r'<(?:input|textarea|select)[^>]*\bname="([^"]+)"', body))
    assert fields - {"csrfmiddlewaretoken"} <= {"name", "phone", "email", "channel", "note"}
    assert {"name", "phone"} <= fields
