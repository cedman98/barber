"""Staff Entries, rescheduling and cancelling on the Counter Screen (docs/specs/counter.md,
section 3; availability spec section 6; clients spec sections 4 and 5).

Staff see every warning before saving and confirm to save anyway. A double booking is refused and
can never be confirmed. Staff are not bound by the Cancellation Cutoff (24 hours in the fixture
Shop). Now is Monday 2027-03-01 08:00 unless a test moves the clock.
"""

import datetime

import pytest

from barber.booking.tests.factories import make_absence, make_appointment, make_closure

from .support import (
    B_HOST,
    MON_ISO,
    PHONE,
    PHONE_LOCAL,
    UTC,
    appointment_of,
    appointments_of,
    at,
    attach,
    client_count,
    entry_form,
    fresh,
    get,
    local,
    make_client,
    messages,
    post,
    readable,
    set_counter_password,
    url,
)

ENTRY = "counter:entry_new"


def first_post(counter, world, lang="de", **form):
    return post(counter, url(ENTRY, lang=lang), entry_form(world, **form))


def confirm_post(counter, world, lang="de", **form):
    return post(counter, url(ENTRY, lang=lang), entry_form(world, **form) | {"confirm": "1"})


def save_entry(counter, world, committed, **form):
    """What staff do: send the entry and, if it was not saved straight away, confirm it."""
    before = len(appointments_of(world))
    with committed():
        first_post(counter, world, **form)
        if len(appointments_of(world)) == before:
            confirm_post(counter, world, **form)
    return appointments_of(world)[before:]


# --- The form -------------------------------------------------------------------------------------


def test_the_entry_form_offers_this_shops_services_and_barbers_only(world, other_world, counter):
    page = readable(get(counter, url(ENTRY)))

    for mine in (world.skin_fade, world.beard_trim, world.colour, world.ali, world.ben):
        assert f'value="{mine.pk}"' in page
    for theirs in (other_world.skin_fade, other_world.colour, other_world.ali, other_world.ben):
        assert f'value="{theirs.pk}"' not in page


def test_the_entry_form_offers_the_staff_entry_only_service_too(world, counter):
    assert f'value="{world.colour.pk}"' in readable(get(counter, url(ENTRY)))


# --- Saving an entry ------------------------------------------------------------------------------


def test_an_entry_without_warnings_ends_up_as_a_booked_staff_appointment(world, counter, committed):
    [appointment] = save_entry(counter, world, committed, note="Regular, wants a #2")

    assert appointment.barber == world.ali
    assert appointment.service == world.skin_fade
    assert appointment.starts_at == at("10:00")
    assert appointment.ends_at == at("10:30")
    assert appointment.status == "booked"
    assert appointment.source == "staff"
    assert appointment.note == "Regular, wants a #2"
    assert appointment.client is None


def test_the_time_is_read_in_the_shops_time_zone(world, counter, committed):
    [appointment] = save_entry(counter, world, committed, time="10:00")

    assert appointment.starts_at.astimezone(UTC).hour == 9  # winter time: 10:00 Berlin is 09:00 UTC


def test_the_time_is_read_in_summer_time_after_the_clocks_change(world, counter, committed):
    [appointment] = save_entry(counter, world, committed, date="2027-03-29", time="10:00")

    assert appointment.starts_at.astimezone(UTC).hour == 8  # summer time: 10:00 Berlin is 08:00 UTC


def test_the_barbers_own_duration_and_price_are_used(world, counter, committed):
    [appointment] = save_entry(counter, world, committed, barber=world.ben.pk)

    assert appointment.duration_minutes == 45
    assert str(appointment.price) == "30.00"


def test_staff_can_book_a_service_that_is_staff_entry_only(world, counter, committed):
    [appointment] = save_entry(
        counter, world, committed, service=world.colour.pk, barber=world.ben.pk, time="10:00"
    )

    assert appointment.service == world.colour


def test_an_entry_that_ends_exactly_when_another_appointment_starts_is_saved(
    world, counter, committed
):
    make_appointment(world.ali, world.skin_fade, at("10:30"))

    [appointment] = save_entry(counter, world, committed, time="10:00")

    assert appointment.starts_at == at("10:00")


def test_an_entry_at_the_time_of_a_cancelled_appointment_is_saved(world, counter, committed):
    make_appointment(world.ali, world.skin_fade, at("10:00"), status="CANCELLED")

    assert len(save_entry(counter, world, committed)) == 1


# --- Warnings are shown first, then confirmed ----------------------------------------------------

WARNING_CASES = [
    ("grid", {"time": "10:10"}, None, "Not on the start-time grid"),
    ("rota", {"date": "2027-03-13"}, None, "Outside the Barber's Rota"),
    ("not_offered", {"service": "beard_trim"}, None, "The Barber does not offer this Service"),
    ("horizon", {"date": "2027-04-13"}, None, "Beyond the booking horizon"),
    ("closure", {}, "closure", "During a Closure"),
    ("absence", {}, "absence", "During the Barber's Absence"),
    (
        "opening_hours",
        {"date": "2027-03-14", "barber": "ben"},
        None,
        "Outside the Opening Hours",
    ),
    ("notice", {}, "late", "Inside the minimum notice"),
]


def case_form(world, clock, form, setup):
    """The entry form data for a warning case, and the setup it needs."""
    form = dict(form)
    if form.get("service") == "beard_trim":
        form["service"] = world.beard_trim.pk
    if form.get("barber") == "ben":
        form["barber"] = world.ben.pk
    if setup == "closure":
        make_closure(world.shop, at("10:00"), at("11:00"))
    elif setup == "absence":
        make_absence(world.ali, at("10:00"), at("11:00"))
    elif setup == "late":
        clock.set(at("09:30"))
    return form


@pytest.mark.parametrize(("_id", "form", "setup", "label"), WARNING_CASES)
def test_an_entry_that_breaks_a_rule_is_not_saved_until_staff_confirm(
    world, counter, clock, _id, form, setup, label
):
    form = case_form(world, clock, form, setup)

    response = first_post(counter, world, lang="en", **form)

    assert response.status_code == 200
    assert label in readable(response)
    assert appointments_of(world) == []
    assert 'name="confirm"' in readable(response)


@pytest.mark.parametrize(("_id", "form", "setup", "label"), WARNING_CASES)
def test_confirming_saves_the_entry_despite_the_warning(
    world, counter, clock, _id, form, setup, label
):
    form = case_form(world, clock, form, setup)

    response = confirm_post(counter, world, lang="en", **form)

    assert response.status_code == 302
    assert len(appointments_of(world)) == 1


def test_every_warning_is_shown_not_just_the_first(world, counter, clock):
    saturday = datetime.date(2027, 3, 13)
    make_closure(world.shop, at("14:00", saturday), at("15:00", saturday))
    clock.set(at("14:00", saturday))  # ten minutes before the entry: inside the minimum notice

    response = first_post(counter, world, lang="en", date="2027-03-13", time="14:10")

    page = readable(response)
    assert "Not on the start-time grid" in page
    assert "Outside the Barber's Rota" in page
    assert "During a Closure" in page
    assert "Inside the minimum notice" in page


def test_the_confirm_form_carries_the_entry_so_staff_need_not_type_it_again(world, counter):
    response = first_post(counter, world, lang="en", time="10:10", note="Wants a #2")

    page = readable(response)
    assert 'value="10:10"' in page
    assert "Wants a #2" in page
    assert f'value="{world.skin_fade.pk}"' in page
    assert f'value="{world.ali.pk}"' in page


def test_a_confirmed_entry_with_warnings_is_a_booked_staff_appointment(world, counter):
    confirm_post(counter, world, date="2027-03-13", note="Late favour")

    [appointment] = appointments_of(world)
    assert (appointment.status, appointment.source) == ("booked", "staff")
    assert appointment.note == "Late favour"


# --- A double booking is refused ------------------------------------------------------------------


def test_an_entry_inside_another_appointment_is_refused_with_an_error(world, counter):
    make_appointment(world.ali, world.skin_fade, at("10:00"))

    response = first_post(counter, world, lang="en", time="10:15")

    assert response.status_code == 200
    assert len(appointments_of(world)) == 1


def test_a_double_booking_cannot_be_confirmed_and_no_confirm_is_offered(world, counter):
    make_appointment(world.ali, world.skin_fade, at("10:00"))

    first = first_post(counter, world, lang="en", time="10:15")
    forced = confirm_post(counter, world, lang="en", time="10:15")

    assert 'name="confirm"' not in readable(first)
    assert 'name="confirm"' not in readable(forced)
    assert forced.status_code == 200
    assert len(appointments_of(world)) == 1


def test_an_entry_that_runs_into_the_next_appointment_is_refused(world, counter):
    make_appointment(world.ali, world.skin_fade, at("10:00"))

    confirm_post(counter, world, time="09:45")

    assert len(appointments_of(world)) == 1


def test_a_double_booking_with_other_rules_broken_too_is_still_refused(world, counter):
    make_appointment(world.ali, world.skin_fade, at("14:15"))  # in Ali's break

    confirm_post(counter, world, time="14:15")

    assert len(appointments_of(world)) == 1


def test_another_barbers_appointment_at_the_same_time_is_no_double_booking(world, counter):
    make_appointment(world.ben, world.skin_fade, at("10:00"), duration=45)

    confirm_post(counter, world, time="10:00")

    assert len(appointments_of(world)) == 2


# --- The Client of an entry -----------------------------------------------------------------------


def test_an_entry_can_be_for_an_existing_client_found_by_pk(world, counter, committed):
    client = make_client(world.shop, name="Mia Meier")

    [appointment] = save_entry(counter, world, committed, client=client.pk)

    assert appointment.client == client


def test_the_client_of_an_entry_gets_a_confirmation(world, counter, committed):
    client = make_client(world.shop, name="Mia Meier")

    save_entry(counter, world, committed, client=client.pk)

    [message] = messages(world.shop, "CONFIRMATION")
    assert message.to == client.phone


def test_an_entry_without_a_client_sends_no_message(world, counter, committed):
    save_entry(counter, world, committed)

    assert messages(world.shop) == []


def test_a_new_client_is_made_from_name_and_phone_with_the_phone_normalised(
    world, counter, committed
):
    [appointment] = save_entry(counter, world, committed, name="Kai Kruse", phone=PHONE_LOCAL)

    assert appointment.client.name == "Kai Kruse"
    assert appointment.client.phone == PHONE
    assert client_count(world) == 1


def test_a_client_made_by_staff_has_not_proven_their_phone(world, counter, committed):
    [appointment] = save_entry(counter, world, committed, name="Kai Kruse", phone=PHONE_LOCAL)

    assert appointment.client.phone_verified is False


def test_a_new_client_gets_a_confirmation_by_sms(world, counter, committed):
    save_entry(counter, world, committed, name="Kai Kruse", phone=PHONE_LOCAL)

    [message] = messages(world.shop, "CONFIRMATION")
    assert (message.channel, message.to) == ("sms", PHONE)


def test_an_existing_client_is_found_by_phone_whatever_way_it_is_written(world, counter, committed):
    existing = make_client(world.shop, name="Kai Kruse", phone=PHONE)

    [appointment] = save_entry(counter, world, committed, name="Kai K.", phone="+49 151 1234 5678")

    assert appointment.client == existing
    assert client_count(world) == 1


def test_an_existing_client_found_by_phone_keeps_their_name(world, counter, committed):
    existing = make_client(world.shop, name="Kai Kruse", phone=PHONE)

    save_entry(counter, world, committed, name="Someone Else", phone=PHONE_LOCAL)

    assert fresh(existing).name == "Kai Kruse"


def test_a_phone_that_is_not_a_phone_number_saves_nothing(world, counter):
    response = confirm_post(counter, world, name="Kai Kruse", phone="not a phone")

    assert response.status_code == 200
    assert appointments_of(world) == []
    assert client_count(world) == 0


def test_a_new_client_needs_a_name(world, counter):
    response = confirm_post(counter, world, name="", phone=PHONE_LOCAL)

    assert response.status_code == 200
    assert appointments_of(world) == []
    assert client_count(world) == 0


def test_a_refused_entry_does_not_leave_a_client_behind(world, counter):
    make_appointment(world.ali, world.skin_fade, at("10:00"))

    confirm_post(counter, world, time="10:00", name="Kai Kruse", phone=PHONE_LOCAL)

    assert client_count(world) == 0


# --- Reaching into another Shop -------------------------------------------------------------------


def test_a_client_of_another_shop_cannot_be_used_in_an_entry(world, other_world, counter):
    stranger = make_client(other_world.shop, name="Stranger Stefan", phone="+4917099988877")

    response = confirm_post(counter, world, client=stranger.pk)

    assert response.status_code in (200, 400, 404)
    assert appointments_of(world) == []


def test_a_barber_of_another_shop_cannot_be_used_in_an_entry(world, other_world, counter):
    response = confirm_post(counter, world, barber=other_world.ali.pk)

    assert response.status_code in (200, 400, 404)
    assert appointments_of(world) == []


def test_a_service_of_another_shop_cannot_be_used_in_an_entry(world, other_world, counter):
    response = confirm_post(counter, world, service=other_world.skin_fade.pk)

    assert response.status_code in (200, 400, 404)
    assert appointments_of(world) == []


def test_another_shops_appointment_at_the_same_time_does_not_block_an_entry(
    world, other_world, counter
):
    make_appointment(other_world.ali, other_world.skin_fade, at("10:00"))

    confirm_post(counter, world)

    assert len(appointments_of(world)) == 1


# --- Rescheduling ---------------------------------------------------------------------------------


def moved_to(counter, appointment, time="11:00", date=MON_ISO, lang="de", **extra):
    path = url("counter:appointment_reschedule", appointment.pk, lang=lang)
    return post(counter, path, {"date": date, "time": time} | extra)


def booked_client_appointment(world):
    client = make_client(world.shop, name="Mia Meier")
    return appointment_of(world, client, at("10:00"))


def test_the_reschedule_page_opens(world, counter):
    appointment = booked_client_appointment(world)

    response = get(counter, url("counter:appointment_reschedule", appointment.pk))

    assert response.status_code == 200


def test_rescheduling_to_a_clean_time_moves_the_same_appointment(world, counter, committed):
    appointment = booked_client_appointment(world)

    with committed():
        moved_to(counter, appointment)
        if fresh(appointment).starts_at != at("11:00"):
            moved_to(counter, appointment, confirm="1")

    moved = fresh(appointment)
    assert moved.starts_at == at("11:00")
    assert moved.ends_at == at("11:30")
    assert moved.barber == world.ali
    assert moved.status == "booked"
    assert len(appointments_of(world)) == 1


def test_rescheduling_to_a_time_with_warnings_waits_for_confirmation(world, counter):
    appointment = booked_client_appointment(world)

    response = moved_to(counter, appointment, date="2027-03-13", lang="en")

    assert response.status_code == 200
    assert "Outside the Barber's Rota" in readable(response)
    assert 'name="confirm"' in readable(response)
    assert fresh(appointment).starts_at == at("10:00")


def test_confirming_moves_the_appointment_despite_the_warnings(world, counter):
    appointment = booked_client_appointment(world)

    response = moved_to(counter, appointment, date="2027-03-13", confirm="1")

    assert response.status_code == 302
    assert fresh(appointment).starts_at == local(datetime.date(2027, 3, 13), "11:00")


def test_rescheduling_onto_another_appointment_is_refused_and_cannot_be_confirmed(world, counter):
    appointment = booked_client_appointment(world)
    make_appointment(world.ali, world.skin_fade, at("11:00"))

    first = moved_to(counter, appointment, lang="en")
    forced = moved_to(counter, appointment, lang="en", confirm="1")

    assert 'name="confirm"' not in readable(first)
    assert 'name="confirm"' not in readable(forced)
    assert fresh(appointment).starts_at == at("10:00")


def test_an_appointment_can_be_moved_a_little_over_its_own_current_time(world, counter):
    appointment = booked_client_appointment(world)

    moved_to(counter, appointment, time="10:15", confirm="1")

    assert fresh(appointment).starts_at == at("10:15")


def test_staff_can_reschedule_inside_the_cancellation_cutoff(world, counter, clock):
    appointment = booked_client_appointment(world)
    clock.set(at("08:30"))  # an hour and a half before: well inside the 24-hour Cutoff

    moved_to(counter, appointment, time="11:00", confirm="1")

    assert fresh(appointment).starts_at == at("11:00")


def test_rescheduling_tells_the_client_about_the_change(world, counter, committed):
    appointment = booked_client_appointment(world)

    with committed():
        moved_to(counter, appointment, time="11:00", confirm="1")

    [message] = messages(world.shop, "CHANGE")
    assert message.to == PHONE


@pytest.mark.parametrize("state", ["CANCELLED", "COMPLETED", "NO_SHOW"])
def test_only_a_booked_appointment_can_be_rescheduled(world, counter, state):
    appointment = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00"), status=state),
        make_client(world.shop),
    )

    response = moved_to(counter, appointment, confirm="1")

    assert response.status_code < 500
    assert fresh(appointment).starts_at == at("10:00")


# --- Cancelling -----------------------------------------------------------------------------------


def cancel(counter, appointment, lang="de"):
    return post(counter, url("counter:appointment_cancel", appointment.pk, lang=lang))


def test_staff_can_cancel_an_appointment_inside_the_cancellation_cutoff(world, counter, clock):
    appointment = booked_client_appointment(world)
    clock.set(at("09:59"))  # one minute before it starts

    response = cancel(counter, appointment)

    assert response.status_code == 302
    assert fresh(appointment).status == "cancelled"


def test_staff_can_cancel_an_appointment_long_before_it_too(world, counter):
    appointment = booked_client_appointment(world)

    cancel(counter, appointment)

    assert fresh(appointment).status == "cancelled"


def test_cancelling_tells_the_client(world, counter, committed):
    appointment = booked_client_appointment(world)

    with committed():
        cancel(counter, appointment)

    [message] = messages(world.shop, "CANCELLATION")
    assert message.to == PHONE


def test_cancelling_an_appointment_without_a_client_sends_nothing(world, counter, committed):
    appointment = make_appointment(world.ali, world.skin_fade, at("10:00"), source="STAFF")

    with committed():
        cancel(counter, appointment)

    assert fresh(appointment).status == "cancelled"
    assert messages(world.shop) == []


def test_a_cancelled_time_can_be_booked_again(world, counter):
    appointment = booked_client_appointment(world)
    cancel(counter, appointment)

    confirm_post(counter, world, time="10:00")

    assert len(appointments_of(world)) == 2


@pytest.mark.parametrize("state", ["COMPLETED", "NO_SHOW", "CANCELLED"])
def test_only_a_booked_appointment_can_be_cancelled(world, counter, committed, state):
    appointment = attach(
        make_appointment(world.ali, world.skin_fade, at("10:00"), status=state),
        make_client(world.shop),
    )

    with committed():
        response = cancel(counter, appointment)

    assert response.status_code < 500
    assert fresh(appointment).status == state.lower()
    assert messages(world.shop) == []


def test_cancelling_needs_a_post_so_a_link_cannot_do_it(world, counter):
    appointment = booked_client_appointment(world)

    response = get(counter, url("counter:appointment_cancel", appointment.pk))

    assert response.status_code == 405
    assert fresh(appointment).status == "booked"


def test_an_entry_sent_to_another_shops_domain_with_this_shops_login_saves_nothing(
    world, other_world, counter
):
    set_counter_password(other_world.shop, "password-of-shop-b")

    response = post(counter, url(ENTRY), entry_form(world) | {"confirm": "1"}, host=B_HOST)

    assert response.status_code == 302
    assert response["Location"].startswith(url("counter:login"))
    assert appointments_of(world) == []
