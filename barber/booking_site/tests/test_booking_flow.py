"""Steps 5 to 7: details, Verification and Done, with the Verified Device shortcut (spec 2, 3)."""

import datetime

from barber.booking_site.tests.support import (
    A_HOST,
    NOW,
    PHONE,
    at,
    book_by_sms,
    booking,
    details_form,
    details_url,
    get,
    latest_code,
    link_tokens,
    local,
    messages,
    post,
    start_booking,
    text,
    url,
    verification_messages,
    verified_device_cookie,
)


def _only_appointment():
    found = list(booking.Appointment.objects.all())
    assert len(found) == 1, f"expected one Appointment, found {len(found)}"
    return found[0]


# --- The SMS path ---------------------------------------------------------------------------


def test_nothing_is_booked_until_the_code_is_entered(world, web, committed):
    response = start_booking(web, world, committed)
    assert response.status_code == 302
    assert response["Location"] == url("booking:verify")
    assert booking.Appointment.objects.count() == 0
    assert len(verification_messages(world)) == 1


def test_the_sms_path_books_the_chosen_slot_and_shows_it_on_the_done_page(world, web, committed):
    _first, second = book_by_sms(web, world, committed, note="Bitte kurz an den Seiten")
    assert second.status_code == 302
    assert second["Location"] == url("booking:done")

    appointment = _only_appointment()
    assert appointment.barber == world.ali
    assert appointment.service == world.skin_fade
    assert appointment.starts_at == at("10:00")
    assert appointment.note == "Bitte kurz an den Seiten"
    assert appointment.source == booking.Appointment.Source.ONLINE
    assert appointment.client.phone == PHONE
    assert appointment.client.name == "Kai Kruse"

    done = text(get(web, url("booking:done")))
    assert "Skin Fade" in done
    assert "Ali" in done
    assert "10:00" in done


def test_the_confirmation_goes_to_the_phone_that_was_verified(world, web, committed):
    book_by_sms(web, world, committed)
    sent = messages(world.shop, "CONFIRMATION")
    assert len(sent) == 1
    assert sent[0].to == PHONE


def test_booking_with_any_barber_assigns_a_barber_who_can_take_the_slot(world, web, committed):
    path = details_url(world, barber="any", start=at("09:00"))  # only Ben works at 09:00
    with committed():
        post(web, path, details_form())
        post(web, url("booking:verify"), {"code": latest_code(world)})
    assert _only_appointment().barber == world.ben


def test_the_booking_uses_the_barbers_own_price_and_duration(world, web, committed):
    book_by_sms(web, world, committed, barber="ben")
    appointment = _only_appointment()
    assert appointment.duration_minutes == 45
    assert str(appointment.price) == "30.00"


def test_a_phone_written_the_german_way_becomes_one_international_number(world, web, committed):
    book_by_sms(web, world, committed, phone="0151 123 456 78")
    assert _only_appointment().client.phone == PHONE


def test_the_verify_page_asks_for_the_code(world, web, committed):
    start_booking(web, world, committed)
    page = get(web, url("booking:verify"))
    assert page.status_code == 200
    assert 'name="code"' in text(page)


def test_a_wrong_code_is_shown_as_a_form_error_and_books_nothing(world, web, committed):
    from barber.booking_site.tests.support import other_code

    start_booking(web, world, committed)
    with committed():
        response = post(web, url("booking:verify"), {"code": other_code(latest_code(world))})
    assert response.status_code == 200
    assert 'name="code"' in text(response)
    assert booking.Appointment.objects.count() == 0


def test_the_right_code_still_works_after_one_wrong_try(world, web, committed):
    from barber.booking_site.tests.support import other_code

    start_booking(web, world, committed)
    code = latest_code(world)
    with committed():
        post(web, url("booking:verify"), {"code": other_code(code)})
        response = post(web, url("booking:verify"), {"code": code})
    assert response.status_code == 302
    assert booking.Appointment.objects.count() == 1


def test_five_wrong_codes_use_the_code_up_even_if_the_right_one_follows(world, web, committed):
    from barber.booking_site.tests.support import other_code

    start_booking(web, world, committed)
    code = latest_code(world)
    with committed():
        for _ in range(5):
            post(web, url("booking:verify"), {"code": other_code(code)})
        response = post(web, url("booking:verify"), {"code": code})
    assert response.status_code == 200
    assert booking.Appointment.objects.count() == 0


def test_a_code_older_than_ten_minutes_is_refused(world, web, committed, clock):
    start_booking(web, world, committed)
    code = latest_code(world)
    clock.set(NOW + datetime.timedelta(minutes=10))
    with committed():
        response = post(web, url("booking:verify"), {"code": code})
    assert response.status_code == 200
    assert booking.Appointment.objects.count() == 0


def test_a_code_nine_minutes_old_is_still_good(world, web, committed, clock):
    start_booking(web, world, committed)
    code = latest_code(world)
    clock.set(NOW + datetime.timedelta(minutes=9))
    with committed():
        response = post(web, url("booking:verify"), {"code": code})
    assert response.status_code == 302


def test_asking_for_a_new_code_makes_the_old_one_useless(world, web, committed):
    start_booking(web, world, committed)
    old = latest_code(world)
    start_booking(web, world, committed)
    new = latest_code(world)
    assert new != old
    with committed():
        refused = post(web, url("booking:verify"), {"code": old})
    assert refused.status_code == 200
    assert booking.Appointment.objects.count() == 0


def test_the_verify_page_without_a_pending_booking_books_nothing(world, web, committed):
    with committed():
        response = post(web, url("booking:verify"), {"code": "123456"})
    assert response.status_code < 500
    assert booking.Appointment.objects.count() == 0


def test_the_done_page_without_a_booking_shows_no_appointment(world, web):
    response = get(web, url("booking:done"))
    assert response.status_code in (302, 404)


def test_a_code_cannot_be_used_in_another_browser_session(world, web, committed):
    from django.test import Client

    start_booking(web, world, committed)
    code = latest_code(world)
    with committed():
        response = post(Client(), url("booking:verify"), {"code": code})
    assert response.status_code < 500
    assert response.status_code != 302 or response["Location"] != url("booking:done")
    assert booking.Appointment.objects.count() == 0


# --- The email path -------------------------------------------------------------------------


def _start_by_email(web, world, committed, **form):
    return start_booking(
        web,
        world,
        committed,
        channel="email",
        email="kai@example.org",
        **form,
    )


def test_the_email_link_books_the_appointment(world, web, committed):
    response = _start_by_email(web, world, committed)
    assert response.status_code == 302
    [message] = verification_messages(world)
    assert message.to == "kai@example.org"
    token = link_tokens(message)[0]
    with committed():
        opened = post(web, url("booking:verify_link", token))  # the confirm button
    assert opened.status_code == 302
    assert opened["Location"] == url("booking:done")
    appointment = _only_appointment()
    assert appointment.starts_at == at("10:00")
    assert appointment.client.email == "kai@example.org"
    assert [m.to for m in messages(world.shop, "CONFIRMATION")] == ["kai@example.org"]


def test_the_emailed_link_points_at_the_shops_verify_link_page(world, web, committed):
    _start_by_email(web, world, committed)
    [message] = verification_messages(world)
    token = link_tokens(message)[0]
    from barber.booking_site.tests.support import raw_of

    assert f"https://{A_HOST}{url('booking:verify_link', token)}" in raw_of(message)["body"]


def test_a_bad_email_link_books_nothing(world, web, committed):
    _start_by_email(web, world, committed)
    with committed():
        response = get(web, url("booking:verify_link", "not-the-token"))
    assert response.status_code in (200, 400, 404)
    assert booking.Appointment.objects.count() == 0


def test_an_email_link_works_once_only(world, web, committed):
    _start_by_email(web, world, committed)
    token = link_tokens(verification_messages(world)[0])[0]
    with committed():
        post(web, url("booking:verify_link", token))
        again = post(web, url("booking:verify_link", token))
    assert again.status_code != 302 or again["Location"] != url("booking:done")
    assert booking.Appointment.objects.count() == 1


def test_an_email_link_older_than_ten_minutes_books_nothing(world, web, committed, clock):
    _start_by_email(web, world, committed)
    token = link_tokens(verification_messages(world)[0])[0]
    clock.set(NOW + datetime.timedelta(minutes=11))
    with committed():
        response = post(web, url("booking:verify_link", token))
    assert response.status_code != 302
    assert booking.Appointment.objects.count() == 0


def test_a_phone_that_is_new_at_the_shop_may_verify_by_email(world, web, committed):
    _start_by_email(web, world, committed)
    assert len(verification_messages(world)) == 1


def test_an_existing_client_with_another_email_is_told_to_use_sms(world, web, committed):
    from barber.booking_site.tests.support import make_client

    make_client(world.shop, email="kai@example.org", channel="EMAIL")
    response = start_booking(
        web, world, committed, channel="email", email="somebody-else@example.org"
    )
    assert response.status_code == 200
    assert "sms" in text(response).lower()
    assert verification_messages(world) == []


def test_an_existing_client_with_the_email_on_file_may_verify_by_email(world, web, committed):
    from barber.booking_site.tests.support import make_client

    make_client(world.shop, email="kai@example.org", channel="EMAIL")
    response = _start_by_email(web, world, committed)
    assert response.status_code == 302


# --- Language ---------------------------------------------------------------------------------


def test_an_english_booking_under_en_gets_an_english_confirmation(world, web, committed):
    _first, second = book_by_sms(
        web, world, committed, lang="en", service=world.beard_trim, barber="ben"
    )
    assert second.status_code == 302
    assert second["Location"] == url("booking:done", lang="en")
    assert second["Location"].startswith("/en/")

    appointment = _only_appointment()
    assert appointment.language == "en"
    assert appointment.client.language == "en"
    body = messages(world.shop, "CONFIRMATION")[0].body
    assert "Beard trim" in body
    assert "Bartpflege" not in body


def test_a_german_booking_gets_a_german_confirmation(world, web, committed):
    book_by_sms(web, world, committed, service=world.beard_trim, barber="ben")
    appointment = _only_appointment()
    assert appointment.language == "de"
    body = messages(world.shop, "CONFIRMATION")[0].body
    assert "Bartpflege" in body
    assert "Beard trim" not in body


def test_the_details_page_is_translated_into_german_and_english(world, web):
    german = text(get(web, details_url(world)))
    english = text(get(web, details_url(world, lang="en")))
    assert any(word in german for word in ("Telefon", "Handynummer", "Mobilnummer"))
    assert "phone" in english.lower()
    assert "Telefon" not in english


# --- Verified Device ------------------------------------------------------------------------


def test_a_returning_client_on_a_verified_device_sees_their_details_filled_in(world, web):
    _client, token = verified_device_cookie(world, name="Kai Kruse")
    web.cookies["kamm_device"] = token
    body = text(get(web, details_url(world)))
    assert "Kai Kruse" in body
    assert "15112345678" in body


def test_a_verified_device_books_straight_away_without_a_code(world, web, committed):
    client, token = verified_device_cookie(world)
    web.cookies["kamm_device"] = token
    with committed():
        response = post(web, details_url(world), details_form(name="Kai Kruse", phone=PHONE))
    assert response.status_code == 302
    assert response["Location"] == url("booking:done")
    assert verification_messages(world) == []
    appointment = _only_appointment()
    assert appointment.client == client
    assert len(messages(world.shop, "CONFIRMATION")) == 1


def test_a_verified_device_that_has_run_out_is_asked_for_a_code_again(world, web, committed, clock):
    _client, token = verified_device_cookie(world)
    web.cookies["kamm_device"] = token
    clock.set(NOW + datetime.timedelta(days=91))
    with committed():
        response = post(
            web,
            details_url(world, start=at("10:00", day=datetime.date(2027, 6, 7))),
            details_form(),
        )
    assert response["Location"] == url("booking:verify")
    assert booking.Appointment.objects.count() == 0


def test_an_unknown_device_cookie_is_ignored(world, web, committed):
    web.cookies["kamm_device"] = "forged-token"
    response = start_booking(web, world, committed)
    assert response["Location"] == url("booking:verify")


def test_a_successful_verification_makes_the_device_a_verified_device_for_90_days(
    world, web, committed
):
    _first, second = book_by_sms(web, world, committed)
    cookie = second.cookies["kamm_device"]
    assert cookie.value
    assert cookie["httponly"]
    assert cookie["samesite"] == "Lax"
    assert int(cookie["max-age"]) == 90 * 24 * 3600


def test_the_next_booking_on_that_device_needs_no_code(world, web, committed):
    book_by_sms(web, world, committed)
    verifications_before = len(verification_messages(world))
    with committed():
        response = post(
            web,
            details_url(world, start=at("11:00")),
            details_form(),
        )
    assert response["Location"] == url("booking:done")
    assert len(verification_messages(world)) == verifications_before
    assert booking.Appointment.objects.count() == 2


def test_the_device_cookie_is_not_set_when_the_code_was_wrong(world, web, committed):
    from barber.booking_site.tests.support import other_code

    start_booking(web, world, committed)
    with committed():
        response = post(web, url("booking:verify"), {"code": other_code(latest_code(world))})
    assert "kamm_device" not in response.cookies


# --- Going back and the details form ------------------------------------------------------------


def test_the_details_form_keeps_what_was_typed_when_it_is_sent_back_with_an_error(
    world, web, committed
):
    response = start_booking(
        web, world, committed, name="Kai Kruse", phone="not a phone", note="Bitte ruhig"
    )
    assert response.status_code == 200
    body = text(response)
    assert "Kai Kruse" in body
    assert "Bitte ruhig" in body
    assert verification_messages(world) == []


def test_going_back_from_the_code_step_to_the_details_keeps_what_was_entered(world, web, committed):
    start_booking(web, world, committed, name="Kai Kruse", note="Bitte ruhig")
    body = text(get(web, details_url(world)))
    assert "Kai Kruse" in body
    assert "Bitte ruhig" in body


def test_the_details_page_keeps_the_chosen_service_barber_and_slot(world, web):
    body = text(get(web, details_url(world)))
    assert "Skin Fade" in body
    assert "Ali" in body
    assert "10:00" in body


# --- The Slot is taken at the last moment -----------------------------------------------------


def test_a_slot_taken_in_the_meantime_shows_just_taken_and_the_nearest_slots(world, web, committed):
    from barber.booking.tests.factories import make_appointment

    start_booking(web, world, committed, lang="en")
    code = latest_code(world)
    make_appointment(world.ali, world.skin_fade, at("10:00"))  # somebody else is faster
    with committed():
        response = post(web, url("booking:verify", lang="en"), {"code": code})
    assert response.status_code == 200
    body = text(response)
    assert "just taken" in body.lower()
    assert "10:30" in body  # the nearest free Slot with Ali
    assert booking.Appointment.objects.count() == 1  # only the other Client's


def test_after_just_taken_the_client_can_pick_another_slot_and_book_it(world, web, committed):
    from barber.booking.tests.factories import make_appointment

    start_booking(web, world, committed)
    code = latest_code(world)
    make_appointment(world.ali, world.skin_fade, at("10:00"))
    with committed():
        post(web, url("booking:verify"), {"code": code})

    # The code was used by the first try? Either way the Client picks again and may be asked
    # for a new code; with a Verified Device they are not.
    with committed():
        response = post(web, details_url(world, start=at("10:30")), details_form())
        if response["Location"] == url("booking:verify"):
            response = post(web, url("booking:verify"), {"code": latest_code(world)})
    assert response["Location"] == url("booking:done")
    assert [a.starts_at for a in booking.Appointment.objects.order_by("pk")][-1] == at("10:30")


def test_a_slot_taken_in_the_meantime_is_also_reported_to_a_verified_device(world, web, committed):
    from barber.booking.tests.factories import make_appointment

    _client, token = verified_device_cookie(world)
    web.cookies["kamm_device"] = token
    make_appointment(world.ali, world.skin_fade, at("10:00"))
    with committed():
        response = post(web, details_url(world, lang="en"), details_form())
    assert response.status_code == 200
    assert "just taken" in text(response).lower()
    assert booking.Appointment.objects.count() == 1
    assert messages(world.shop, "CONFIRMATION") == []


def test_a_slot_before_the_minimum_notice_cannot_be_booked_by_a_crafted_url(
    world, web, committed, clock
):
    clock.set(local("2027-03-08", "09:30"))
    verified = verified_device_cookie(world)[1]
    web.cookies["kamm_device"] = verified
    with committed():
        response = post(web, details_url(world, start=at("10:00")), details_form())
    assert response.status_code == 200
    assert booking.Appointment.objects.count() == 0


def test_a_malformed_start_time_is_refused_cleanly(world, web, committed):
    path = url("booking:details", service=world.skin_fade.pk, barber=world.ali.pk, start="soon")
    assert get(web, path).status_code in (400, 404)
    with committed():
        response = post(web, path, details_form())
    assert response.status_code in (400, 404)
    assert booking.Appointment.objects.count() == 0
