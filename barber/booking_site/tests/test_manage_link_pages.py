"""The Manage Link pages: see, cancel, reschedule (spec 4)."""

import datetime

import pytest

from barber.booking.tests.factories import make_appointment
from barber.booking_site.tests.support import (
    A_HOST,
    B_HOST,
    NOW,
    TUE,
    at,
    attach,
    booking,
    get,
    iso,
    link_tokens,
    local,
    make_client,
    messages,
    post,
    starts_in,
    text,
    url,
)
from barber.clients import manage_links

CUTOFF = datetime.timedelta(hours=24)


@pytest.fixture
def appointment(world):
    """Kai's Booked Skin fade with Ali on Monday 2027-03-08 at 10:00, and a Manage Link for it."""
    client = make_client(world.shop, language="de")
    made = attach(make_appointment(world.ali, world.skin_fade, at("10:00")), client)
    made.token = manage_links.create(made, now=NOW)
    return made


def _status(appointment):
    appointment.refresh_from_db()
    return appointment.status


def test_the_manage_link_shows_the_appointment(world, web, appointment):
    response = get(web, url("booking:manage", appointment.token))
    assert response.status_code == 200
    body = text(response)
    assert "Skin Fade" in body
    assert "Ali" in body
    assert "10:00" in body
    assert "25" in body  # the price
    assert "08.03.2027" in body or "8. März 2027" in body or "2027" in body


def test_the_manage_link_shows_the_english_names_under_en(world, web, appointment):
    body = text(get(web, url("booking:manage", appointment.token, lang="en")))
    assert "Skin fade" in body


def test_the_manage_link_shows_the_local_time_not_utc(world, web, appointment):
    body = text(get(web, url("booking:manage", appointment.token)))
    assert "10:00" in body
    assert "09:00" not in body  # 10:00 Berlin is 09:00 UTC


def test_the_manage_link_shows_the_time_in_summer_time_after_the_clocks_change(world, web):
    summer = attach(
        make_appointment(world.ali, world.skin_fade, local("2027-03-29", "10:00")),
        make_client(world.shop),
    )
    token = manage_links.create(summer, now=NOW)
    body = text(get(web, url("booking:manage", token)))
    assert "10:00" in body
    assert "08:00" not in body


def test_the_manage_link_offers_cancel_and_reschedule_before_the_cutoff(world, web, appointment):
    body = text(get(web, url("booking:manage", appointment.token)))
    assert url("booking:manage_cancel", appointment.token) in body
    assert url("booking:manage_reschedule", appointment.token) in body


def test_opening_the_manage_link_changes_nothing(world, web, appointment):
    get(web, url("booking:manage", appointment.token))
    assert _status(appointment) == booking.Appointment.Status.BOOKED


# --- Cancelling ---------------------------------------------------------------------------------


def test_the_cancel_page_asks_for_confirmation_and_cancels_nothing_on_get(world, web, appointment):
    response = get(web, url("booking:manage_cancel", appointment.token))
    assert response.status_code == 200
    assert "<form" in text(response)
    assert _status(appointment) == booking.Appointment.Status.BOOKED


def test_confirming_cancels_the_appointment_and_sends_a_cancellation(
    world, web, appointment, committed
):
    with committed():
        response = post(web, url("booking:manage_cancel", appointment.token))
    assert response.status_code in (200, 302)
    assert _status(appointment) == booking.Appointment.Status.CANCELLED
    assert len(messages(world.shop, "CANCELLATION")) == 1


def test_a_cancelled_appointments_manage_link_stops_working(world, web, appointment, committed):
    with committed():
        post(web, url("booking:manage_cancel", appointment.token))
    assert get(web, url("booking:manage", appointment.token)).status_code == 404


def test_the_slot_of_a_cancelled_appointment_can_be_booked_again(
    world, web, appointment, committed
):
    with committed():
        post(web, url("booking:manage_cancel", appointment.token))
    path = url("booking:slots", service=world.skin_fade.pk, barber=world.ali.pk, date="2027-03-08")
    assert iso(at("10:00")) in starts_in(text(get(web, path)))


def test_cancelling_exactly_at_the_cutoff_is_still_allowed(
    world, web, appointment, clock, committed
):
    clock.set(at("10:00") - CUTOFF)
    with committed():
        post(web, url("booking:manage_cancel", appointment.token))
    assert _status(appointment) == booking.Appointment.Status.CANCELLED


def test_cancelling_one_second_after_the_cutoff_is_refused(
    world, web, appointment, clock, committed
):
    clock.set(at("10:00") - CUTOFF + datetime.timedelta(seconds=1))
    with committed():
        response = post(web, url("booking:manage_cancel", appointment.token))
    assert response.status_code < 500
    assert _status(appointment) == booking.Appointment.Status.BOOKED
    assert messages(world.shop, "CANCELLATION") == []


def test_after_the_cutoff_the_manage_page_says_so_and_offers_no_cancel_or_reschedule(
    world, web, appointment, clock
):
    clock.set(at("10:00") - CUTOFF + datetime.timedelta(minutes=1))
    body = text(get(web, url("booking:manage", appointment.token, lang="en")))
    assert url("booking:manage_cancel", appointment.token, lang="en") not in body
    assert url("booking:manage_reschedule", appointment.token, lang="en") not in body
    assert "cutoff" in body.lower() or "call" in body.lower()


def test_the_cutoff_follows_the_shops_own_setting(world, web, appointment, clock, committed):
    world.configure(cancellation_cutoff_hours=2)
    clock.set(at("10:00") - datetime.timedelta(hours=3))
    with committed():
        post(web, url("booking:manage_cancel", appointment.token))
    assert _status(appointment) == booking.Appointment.Status.CANCELLED


def test_after_the_cutoff_the_cancel_page_offers_no_confirm_button(world, web, appointment, clock):
    clock.set(at("10:00") - datetime.timedelta(hours=1))
    response = get(web, url("booking:manage_cancel", appointment.token, lang="en"))
    assert response.status_code < 500
    assert "<form" not in text(response)


# --- Rescheduling -------------------------------------------------------------------------------


def test_the_reschedule_page_offers_days_for_the_same_service_and_barber(world, web, appointment):
    body = text(get(web, url("booking:manage_reschedule", appointment.token)))
    assert "date=2027-03-09" in body
    assert "date=2027-03-13" not in body  # Saturday: Ali does not work, and it is his Appointment


def test_the_reschedule_page_lists_that_days_slots_of_the_same_barber(world, web, appointment):
    path = url("booking:manage_reschedule", appointment.token, date="2027-03-09")
    body = text(get(web, path))
    assert iso(at("10:00", day=TUE)) in body
    assert iso(at("09:00", day=TUE)) not in body  # before Ali's Rota; Ben would have it


def test_choosing_a_new_slot_moves_the_same_appointment_and_sends_a_change(
    world, web, appointment, committed
):
    path = url("booking:manage_reschedule", appointment.token)
    with committed():
        response = post(web, path, {"start": iso(at("11:00", day=TUE))})
    assert response.status_code in (200, 302)
    appointment.refresh_from_db()
    assert appointment.starts_at == at("11:00", day=TUE)
    assert appointment.barber == world.ali
    assert appointment.status == booking.Appointment.Status.BOOKED
    assert booking.Appointment.objects.count() == 1
    assert len(messages(world.shop, "CHANGE")) == 1


def test_the_manage_link_keeps_working_after_a_reschedule(world, web, appointment, committed):
    with committed():
        post(
            web,
            url("booking:manage_reschedule", appointment.token),
            {"start": iso(at("11:00", day=TUE))},
        )
    response = get(web, url("booking:manage", appointment.token))
    assert response.status_code == 200


def test_rescheduling_onto_a_taken_slot_keeps_the_old_time_and_says_just_taken(
    world, web, appointment, committed
):
    make_appointment(world.ali, world.skin_fade, at("11:00", day=TUE))
    with committed():
        response = post(
            web,
            url("booking:manage_reschedule", appointment.token, lang="en"),
            {"start": iso(at("11:00", day=TUE))},
        )
    assert response.status_code == 200
    assert "just taken" in text(response).lower()
    appointment.refresh_from_db()
    assert appointment.starts_at == at("10:00")


def test_rescheduling_to_a_time_the_barber_does_not_work_is_refused(
    world, web, appointment, committed
):
    with committed():
        response = post(
            web,
            url("booking:manage_reschedule", appointment.token),
            {"start": iso(at("09:00", day=TUE))},
        )
    assert response.status_code < 500
    appointment.refresh_from_db()
    assert appointment.starts_at == at("10:00")


def test_rescheduling_after_the_cutoff_is_refused(world, web, appointment, clock, committed):
    clock.set(at("10:00") - CUTOFF + datetime.timedelta(seconds=1))
    with committed():
        post(
            web,
            url("booking:manage_reschedule", appointment.token),
            {"start": iso(at("11:00", day=TUE))},
        )
    appointment.refresh_from_db()
    assert appointment.starts_at == at("10:00")
    assert messages(world.shop, "CHANGE") == []


def test_rescheduling_exactly_at_the_cutoff_is_allowed(world, web, appointment, clock, committed):
    clock.set(at("10:00") - CUTOFF)
    with committed():
        post(
            web,
            url("booking:manage_reschedule", appointment.token),
            {"start": iso(at("11:00", day=TUE))},
        )
    appointment.refresh_from_db()
    assert appointment.starts_at == at("11:00", day=TUE)


def test_rescheduling_can_keep_overlapping_its_own_old_time(world, web, appointment, committed):
    with committed():
        post(
            web,
            url("booking:manage_reschedule", appointment.token),
            {"start": iso(at("10:15"))},
        )
    appointment.refresh_from_db()
    assert appointment.starts_at == at("10:15")


# --- Links that do not work ---------------------------------------------------------------------


def _generic_page(path, web, host=A_HOST):
    response = get(web, path, host=host)
    return response.status_code, text(response)


def test_an_unknown_link_is_a_plain_not_found_page(world, web):
    response = get(web, url("booking:manage", "no-such-token"))
    assert response.status_code == 404
    assert "<form" not in text(response)


def test_unknown_ended_and_cancelled_links_show_the_identical_page(world, web, appointment, clock):
    ended = attach(
        make_appointment(world.ali, world.skin_fade, at("12:00")),
        make_client(world.shop, phone="+4915100000001"),
    )
    ended_token = manage_links.create(ended, now=NOW)
    cancelled = attach(
        make_appointment(world.ali, world.skin_fade, at("16:00")),
        make_client(world.shop, phone="+4915100000002"),
    )
    cancelled_token = manage_links.create(cancelled, now=NOW)
    cancelled.status = booking.Appointment.Status.CANCELLED
    cancelled.save(update_fields=["status"])

    unknown = _generic_page(url("booking:manage", "no-such-token"), web)
    cancelled_page = _generic_page(url("booking:manage", cancelled_token), web)
    clock.set(at("12:30"))
    ended_page = _generic_page(url("booking:manage", ended_token), web)

    assert unknown[0] == cancelled_page[0] == ended_page[0] == 404
    assert unknown[1] == cancelled_page[1] == ended_page[1]


@pytest.mark.parametrize(
    "name", ["booking:manage", "booking:manage_cancel", "booking:manage_reschedule"]
)
def test_an_invalid_link_gives_the_same_page_on_every_manage_step(world, web, name):
    reference = _generic_page(url("booking:manage", "no-such-token"), web)
    assert _generic_page(url(name, "no-such-token"), web) == reference


def test_posting_with_an_invalid_link_changes_nothing(world, web, appointment, committed):
    with committed():
        cancel = post(web, url("booking:manage_cancel", "no-such-token"))
        move = post(
            web,
            url("booking:manage_reschedule", "no-such-token"),
            {"start": iso(at("11:00", day=TUE))},
        )
    assert cancel.status_code == move.status_code == 404
    assert _status(appointment) == booking.Appointment.Status.BOOKED


def test_the_generic_page_names_no_appointment_details(world, web, appointment):
    body = text(get(web, url("booking:manage", "no-such-token")))
    assert "Kai Kruse" not in body
    assert "Skin Fade" not in body


def test_an_appointment_with_an_outcome_has_no_working_link(world, web, appointment):
    appointment.status = booking.Appointment.Status.NO_SHOW
    appointment.save(update_fields=["status"])
    assert get(web, url("booking:manage", appointment.token)).status_code == 404


def test_a_manage_link_of_another_shop_shows_the_generic_page_and_cannot_cancel(
    world, other_world, web, appointment, committed
):
    with committed():
        cancel = post(web, url("booking:manage_cancel", appointment.token), host=B_HOST)
    assert cancel.status_code == 404
    assert _status(appointment) == booking.Appointment.Status.BOOKED


def test_the_confirmation_message_links_to_the_manage_page_on_the_shops_domain(
    world, web, committed
):
    from barber.booking_site.tests.support import book_by_sms, raw_of

    book_by_sms(web, world, committed)
    [confirmation] = messages(world.shop, "CONFIRMATION")
    token = link_tokens(confirmation)[0]
    assert f"https://{A_HOST}{url('booking:manage', token)}" in raw_of(confirmation)["body"]
    assert get(web, url("booking:manage", token)).status_code == 200


def test_the_manage_link_in_an_english_confirmation_opens_the_appointment(world, web, committed):
    from barber.booking_site.tests.support import book_by_sms

    book_by_sms(web, world, committed, lang="en")
    [confirmation] = messages(world.shop, "CONFIRMATION")
    token = link_tokens(confirmation)[0]
    assert get(web, url("booking:manage", token)).status_code == 200
