"""Review fixes for the online booking pages: client IP, prefetch-safe email link, headers,
language switch, privacy URL and rescheduling next to the Appointment itself."""

import importlib
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.exceptions import ValidationError
from django.test import Client

from barber.booking.tests.factories import make_appointment
from barber.booking_site.tests.support import (
    A_HOST,
    NOW,
    TUE,
    at,
    attach,
    booking,
    details_form,
    details_url,
    get,
    iso,
    link_tokens,
    make_client,
    post,
    start_booking,
    text,
    url,
    verification_messages,
)
from barber.clients import manage_links

# --- Fix 1 and 2: the client IP behind the proxy ------------------------------------------------


def _phone(index):
    return f"+49151000{index:05d}"


def _start_from(web, world, committed, index, *, real_ip=None, forwarded=None, remote="10.0.0.1"):
    extra = {}
    if real_ip is not None:
        extra["HTTP_X_REAL_IP"] = real_ip
    if forwarded is not None:
        extra["HTTP_X_FORWARDED_FOR"] = forwarded
    with committed():
        return web.post(
            details_url(world),
            details_form(phone=_phone(index)),
            HTTP_HOST=A_HOST,
            REMOTE_ADDR=remote,
            **extra,
        )


def test_the_client_ip_header_is_not_set_by_default(settings):
    assert settings.CLIENT_IP_HEADER is None


def test_with_a_client_ip_header_the_eleventh_start_from_the_same_real_ip_is_refused(
    world, web, committed, settings
):
    settings.CLIENT_IP_HEADER = "HTTP_X_REAL_IP"
    for index in range(10):
        assert _start_from(web, world, committed, index, real_ip="203.0.113.5").status_code == 302
    response = _start_from(web, world, committed, 10, real_ip="203.0.113.5")
    assert response.status_code != 302
    assert response.status_code < 500
    assert len(verification_messages(world)) == 10


def test_with_a_client_ip_header_different_real_ips_behind_one_proxy_are_counted_separately(
    world, web, committed, settings
):
    settings.CLIENT_IP_HEADER = "HTTP_X_REAL_IP"
    # The proxy is always 10.0.0.1 (REMOTE_ADDR); only the real IP tells Clients apart.
    for index in range(10):
        _start_from(web, world, committed, index, real_ip="203.0.113.5")
    other = _start_from(web, world, committed, 10, real_ip="203.0.113.6")
    assert other.status_code == 302


def test_without_a_client_ip_header_the_remote_address_is_used_and_x_real_ip_is_ignored(
    world, web, committed
):
    for index in range(10):
        _start_from(web, world, committed, index, real_ip=f"203.0.113.{index}")
    response = _start_from(web, world, committed, 10, real_ip="203.0.113.99")
    assert response.status_code != 302


def test_x_forwarded_for_is_never_trusted_when_a_client_ip_header_is_set(
    world, web, committed, settings
):
    settings.CLIENT_IP_HEADER = "HTTP_X_REAL_IP"
    # A forged, changing X-Forwarded-For must not give a fresh allowance.
    for index in range(10):
        _start_from(web, world, committed, index, real_ip="203.0.113.5", forwarded=f"1.1.1.{index}")
    response = _start_from(web, world, committed, 10, real_ip="203.0.113.5", forwarded="9.9.9.9")
    assert response.status_code != 302


def test_x_forwarded_for_is_never_trusted_without_a_client_ip_header(world, web, committed):
    for index in range(10):
        _start_from(web, world, committed, index, forwarded=f"1.1.1.{index}")
    response = _start_from(web, world, committed, 10, forwarded="9.9.9.9")
    assert response.status_code != 302


def test_with_a_client_ip_header_set_but_missing_on_the_request_the_remote_address_is_used(
    world, web, committed, settings
):
    settings.CLIENT_IP_HEADER = "HTTP_X_REAL_IP"
    for index in range(10):
        _start_from(web, world, committed, index)
    assert _start_from(web, world, committed, 10).status_code != 302


def test_attempts_refused_for_sms_required_count_towards_the_ip_limit(world, web, committed):
    make_client(world.shop, email="kai@example.org", channel="EMAIL")
    for _ in range(10):
        with committed():
            response = post(
                web,
                details_url(world),
                details_form(channel="email", email="other@example.org"),
            )
        assert response.status_code == 200  # "use SMS" form error, nothing sent
    assert verification_messages(world) == []

    fresh = start_booking(web, world, committed, phone=_phone(1))
    assert fresh.status_code != 302
    assert verification_messages(world) == []


def test_probing_known_phones_with_email_cannot_go_on_beyond_ten_attempts(world, web, committed):
    for index in range(10):
        make_client(world.shop, phone=_phone(index), email="kai@example.org", channel="EMAIL")
    for index in range(10):
        start_booking(
            web, world, committed, phone=_phone(index), channel="email", email="x@example.org"
        )
    # The 11th probe is refused outright, not answered with the "use SMS" form error.
    response = start_booking(
        web, world, committed, phone=_phone(0), channel="email", email="x@example.org"
    )
    assert response.status_code != 200 or "sms" not in text(response).lower()


# --- Fix 3: the emailed link survives link prefetchers ------------------------------------------


def _start_by_email(web, world, committed):
    start_booking(web, world, committed, channel="email", email="kai@example.org")
    return link_tokens(verification_messages(world)[0])[0]


def test_opening_the_emailed_link_shows_one_confirm_button_and_books_nothing(world, web, committed):
    token = _start_by_email(web, world, committed)
    with committed():
        response = get(web, url("booking:verify_link", token))
    assert response.status_code == 200
    body = text(response)
    assert re.search(r"<form[^>]*method=[\"']post[\"']", body, flags=re.I)
    assert "csrfmiddlewaretoken" in body
    assert len(re.findall(r"<button\b|type=[\"']submit[\"']", body, flags=re.I)) == 1
    assert booking.Appointment.objects.count() == 0


def test_opening_the_emailed_link_twice_still_books_nothing(world, web, committed):
    token = _start_by_email(web, world, committed)
    with committed():
        first = get(web, url("booking:verify_link", token))
        second = get(web, url("booking:verify_link", token))
    assert first.status_code == second.status_code == 200
    assert booking.Appointment.objects.count() == 0


def test_the_confirm_button_after_prefetching_books_the_appointment(world, web, committed):
    token = _start_by_email(web, world, committed)
    with committed():
        get(web, url("booking:verify_link", token))  # a prefetcher
        get(web, url("booking:verify_link", token))
        response = post(web, url("booking:verify_link", token))
    assert response.status_code == 302
    assert response["Location"] == url("booking:done")
    [appointment] = booking.Appointment.objects.all()
    assert appointment.starts_at == at("10:00")
    assert appointment.client.email == "kai@example.org"


def test_a_prefetcher_without_the_session_cannot_use_up_the_link(world, web, committed):
    token = _start_by_email(web, world, committed)
    with committed():
        get(Client(), url("booking:verify_link", token), host=A_HOST)
        response = post(web, url("booking:verify_link", token))
    assert response.status_code == 302
    assert booking.Appointment.objects.count() == 1


def test_confirming_the_emailed_link_twice_books_only_once(world, web, committed):
    token = _start_by_email(web, world, committed)
    with committed():
        post(web, url("booking:verify_link", token))
        again = post(web, url("booking:verify_link", token))
    assert again.status_code != 302 or again["Location"] != url("booking:done")
    assert booking.Appointment.objects.count() == 1


def test_the_emailed_link_confirm_button_is_refused_without_a_csrf_token(world, web, committed):
    token = _start_by_email(web, world, committed)
    strict = Client(enforce_csrf_checks=True)
    strict.cookies = web.cookies
    with committed():
        response = post(strict, url("booking:verify_link", token))
    assert response.status_code == 403
    assert booking.Appointment.objects.count() == 0


def test_a_bad_token_on_the_emailed_link_page_books_nothing_on_post(world, web, committed):
    _start_by_email(web, world, committed)
    with committed():
        response = post(web, url("booking:verify_link", "not-the-token"))
    assert response.status_code != 302
    assert response.status_code < 500
    assert booking.Appointment.objects.count() == 0


# --- Fix 4: headers -----------------------------------------------------------------------------


def _sensitive_pages(world, web, committed):
    """(name, response) for the manage, verify, verify_link and done pages."""
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    manage_token = manage_links.create(made, now=NOW)
    start_booking(web, world, committed)
    return [
        ("manage", get(web, url("booking:manage", manage_token))),
        ("manage_cancel", get(web, url("booking:manage_cancel", manage_token))),
        ("manage_reschedule", get(web, url("booking:manage_reschedule", manage_token))),
        ("verify", get(web, url("booking:verify"))),
        ("verify_link", get(web, url("booking:verify_link", "any-token"))),
        ("done", get(web, url("booking:done"))),
    ]


def test_manage_verify_and_done_pages_are_never_cached(world, web, committed):
    for name, response in _sensitive_pages(world, web, committed):
        assert "no-store" in response.get("Cache-Control", ""), name


def test_the_invalid_link_page_is_never_cached(world, web):
    response = get(web, url("booking:manage", "no-such-token"))
    assert response.status_code == 404
    assert "no-store" in response.get("Cache-Control", "")


def test_the_referrer_policy_keeps_addresses_on_the_shops_own_site(settings):
    """same-origin, not no-referrer: no-referrer makes browsers post "Origin: null", which
    Django's CSRF check refuses, so no form would work in a real browser."""
    assert settings.SECURE_REFERRER_POLICY == "same-origin"


def test_booking_pages_send_the_same_origin_referrer_header(world, web, committed):
    for name, response in _sensitive_pages(world, web, committed):
        assert response.get("Referrer-Policy") == "same-origin", name
    assert get(web, url("booking:services")).get("Referrer-Policy") == "same-origin"


# --- Fix 5: privacy URL -------------------------------------------------------------------------


def test_the_deprecated_url_field_https_setting_is_gone(settings):
    module = importlib.import_module(settings.SETTINGS_MODULE)
    base = importlib.import_module("config.settings.base")
    assert not hasattr(module, "FORMS_URLFIELD_ASSUME_HTTPS")
    assert not hasattr(base, "FORMS_URLFIELD_ASSUME_HTTPS")


def test_a_privacy_url_without_a_scheme_is_made_https_or_refused(world):
    world.shop.privacy_url = "kiezschnitt.example/datenschutz"
    try:
        world.shop.full_clean()
    except ValidationError as error:
        assert "privacy_url" in error.message_dict
    else:
        assert world.shop.privacy_url == "https://kiezschnitt.example/datenschutz"


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "not a url"])
def test_a_privacy_url_that_is_not_a_web_address_is_refused(world, bad):
    world.shop.privacy_url = bad
    with pytest.raises(ValidationError) as error:
        world.shop.full_clean()
    assert "privacy_url" in error.value.message_dict


def test_a_shop_without_a_privacy_url_is_valid(world):
    world.shop.privacy_url = ""
    world.shop.full_clean()


def test_a_full_https_privacy_url_is_kept_as_it_is(world):
    world.shop.privacy_url = "https://kiezschnitt.example/datenschutz"
    world.shop.full_clean()
    assert world.shop.privacy_url == "https://kiezschnitt.example/datenschutz"


# --- Fix 6: the language switch keeps the step --------------------------------------------------


def _switch_href(body, code):
    for tag in re.findall(r"<a\b[^>]*>", body):
        if re.search(rf"hreflang=[\"']{code}[\"']", tag):
            return re.search(r"href=[\"']([^\"']+)[\"']", tag).group(1).replace("&amp;", "&")
    return None


def _same_place(href, expected):
    left, right = urlsplit(href), urlsplit(expected)
    return left.path == right.path and parse_qs(left.query) == parse_qs(right.query)


def _steps(world):
    start = iso(at("10:00"))
    return [
        ("booking:services", (), {}),
        ("booking:barbers", (), {"service": world.skin_fade.pk}),
        ("booking:days", (), {"service": world.skin_fade.pk, "barber": "any"}),
        (
            "booking:slots",
            (),
            {"service": world.skin_fade.pk, "barber": "any", "date": "2027-03-08"},
        ),
        (
            "booking:details",
            (),
            {"service": world.skin_fade.pk, "barber": world.ali.pk, "start": start},
        ),
    ]


def test_the_english_switch_on_every_step_leads_to_the_same_step_in_english(world, web):
    for name, args, query in _steps(world):
        body = text(get(web, url(name, *args, **query)))
        href = _switch_href(body, "en")
        assert href, name
        assert _same_place(href, url(name, *args, lang="en", **query)), (name, href)


def test_the_german_switch_on_every_step_leads_to_the_same_step_in_german(world, web):
    for name, args, query in _steps(world):
        body = text(get(web, url(name, *args, lang="en", **query)))
        href = _switch_href(body, "de")
        assert href, name
        assert _same_place(href, url(name, *args, lang="de", **query)), (name, href)


def test_the_language_switch_on_the_manage_page_keeps_the_token(world, web):
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    token = manage_links.create(made, now=NOW)
    for name in ("booking:manage", "booking:manage_cancel", "booking:manage_reschedule"):
        href = _switch_href(text(get(web, url(name, token))), "en")
        assert href and _same_place(href, url(name, token, lang="en")), name


def test_the_language_switch_keeps_the_chosen_day_on_the_reschedule_page(world, web):
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    token = manage_links.create(made, now=NOW)
    page = text(get(web, url("booking:manage_reschedule", token, date="2027-03-09")))
    href = _switch_href(page, "en")
    assert href
    assert _same_place(href, url("booking:manage_reschedule", token, lang="en", date="2027-03-09"))


# --- Fix 7: rescheduling lists Slots as if the Appointment itself were not there ----------------


@pytest.fixture
def appointment(world):
    """Kai's Booked Skin fade with Ali on Monday 2027-03-08 at 10:00, with a Manage Link."""
    made = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00")), make_client(world.shop)
    )
    made.token = manage_links.create(made, now=NOW)
    return made


def _reschedule_page(web, appointment, date):
    return text(get(web, url("booking:manage_reschedule", appointment.token, date=date)))


def test_rescheduling_offers_a_time_overlapping_the_appointment_itself(world, web, appointment):
    body = _reschedule_page(web, appointment, "2027-03-08")
    assert iso(at("10:15")) in body


def test_rescheduling_offers_the_appointments_own_current_time(world, web, appointment):
    assert iso(at("10:00")) in _reschedule_page(web, appointment, "2027-03-08")


def test_rescheduling_still_hides_times_overlapping_another_appointment(world, web, appointment):
    make_appointment(world.ali, world.skin_fade, at("11:30"))
    body = _reschedule_page(web, appointment, "2027-03-08")
    assert iso(at("11:30")) not in body
    assert iso(at("11:15")) not in body
    assert iso(at("10:15")) in body


def test_rescheduling_by_15_minutes_moves_the_same_appointment(world, web, appointment, committed):
    with committed():
        response = post(
            web, url("booking:manage_reschedule", appointment.token), {"start": iso(at("10:15"))}
        )
    assert response.status_code in (200, 302)
    appointment.refresh_from_db()
    assert appointment.starts_at == at("10:15")
    assert booking.Appointment.objects.count() == 1


def test_the_online_slot_list_still_hides_the_appointment_for_a_new_booking(
    world, web, appointment
):
    body = text(
        get(
            web,
            url(
                "booking:slots",
                service=world.skin_fade.pk,
                barber=world.ali.pk,
                date="2027-03-08",
            ),
        )
    )
    assert iso(at("10:15")) not in body
    assert iso(at("10:00")) not in body


def test_rescheduling_on_another_day_is_unaffected(world, web, appointment):
    assert iso(at("10:00", day=TUE)) in _reschedule_page(web, appointment, "2027-03-09")
