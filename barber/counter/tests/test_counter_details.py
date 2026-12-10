"""Details of the Counter Screen decided in review (docs/specs/counter.md, sections 3, 6 and 8).

- Changing a Client's email on the counter makes their channel SMS (the new email is unproven).
- A Staff Entry or staff reschedule at a local time that does not exist (the hour skipped when the
  clocks go forward) is a form error; in the repeated autumn hour the first occurrence is meant.
- Dates follow the active language's format.
- When a new Client typed into a Staff Entry matches an existing phone, the confirm page says the
  existing Client is used.

Berlin clocks: forward on Sunday 2027-03-28 (02:00 becomes 03:00), back on Sunday 2027-10-31
(03:00 becomes 02:00, so 02:30 happens twice). Now is Monday 2027-03-01 08:00 unless stated.
"""

import datetime
import re

import pytest

from barber.booking.tests.factories import make_appointment

from .support import (
    PHONE,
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
    mentions_date,
    messages,
    post,
    readable,
    url,
)

ENTRY = "counter:entry_new"
GAP_DAY = "2027-03-28"
REPEAT_DAY = "2027-10-31"


def entry(counter, world, *, confirm=False, lang="de", **form):
    data = entry_form(world, **form) | ({"confirm": "1"} if confirm else {})
    return post(counter, url(ENTRY, lang=lang), data)


def booked_client_appointment(world):
    return appointment_of(world, make_client(world.shop, name="Mia Meier"), at("10:00"))


def moved(counter, appointment, date, time, confirm=True, lang="de"):
    data = {"date": date, "time": time} | ({"confirm": "1"} if confirm else {})
    return post(counter, url("counter:appointment_reschedule", appointment.pk, lang=lang), data)


# --- Changing the email changes the channel to SMS ------------------------------------------------


def edit(counter, client, **form):
    return post(counter, url("counter:client_edit", client.pk), form)


def test_a_new_email_set_by_staff_switches_a_client_who_heard_by_email_to_sms(world, counter):
    client = make_client(world.shop, name="Kai Kruse", email="kai@example.com", channel="EMAIL")

    edit(counter, client, name="Kai Kruse", email="kai.kruse@example.org")

    saved = fresh(client)
    assert saved.email == "kai.kruse@example.org"
    assert saved.channel == "sms"


def test_an_email_added_by_staff_leaves_the_client_on_sms(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    edit(counter, client, name="Kai Kruse", email="kai@example.com")

    saved = fresh(client)
    assert saved.email == "kai@example.com"
    assert saved.channel == "sms"


def test_correcting_only_the_name_keeps_the_clients_email_channel(world, counter):
    client = make_client(world.shop, name="Kai Kruse", email="kai@example.com", channel="EMAIL")

    edit(counter, client, name="Kai Kruse-Lang", email="kai@example.com")

    saved = fresh(client)
    assert saved.name == "Kai Kruse-Lang"
    assert saved.channel == "email"


def test_an_email_refused_as_invalid_does_not_change_the_channel(world, counter):
    client = make_client(world.shop, name="Kai Kruse", email="kai@example.com", channel="EMAIL")

    edit(counter, client, name="Kai Kruse", email="not-an-email")

    assert fresh(client).channel == "email"


# --- A time that does not exist on the local clock ------------------------------------------------


def test_a_staff_entry_in_the_skipped_spring_hour_is_a_form_error(world, counter):
    response = entry(counter, world, date=GAP_DAY, time="02:30", lang="en")

    assert response.status_code == 200
    assert appointments_of(world) == []
    assert 'name="confirm"' not in readable(response)


def test_confirming_a_staff_entry_in_the_skipped_spring_hour_saves_nothing(world, counter):
    response = entry(counter, world, confirm=True, date=GAP_DAY, time="02:30")

    assert response.status_code == 200
    assert appointments_of(world) == []


def test_a_refused_entry_in_the_skipped_hour_does_not_leave_a_client_behind(world, counter):
    entry(counter, world, confirm=True, date=GAP_DAY, time="02:30", name="Kai Kruse", phone=PHONE)

    assert client_count(world) == 0


def test_the_first_real_time_after_the_skipped_hour_is_accepted(world, counter):
    entry(counter, world, confirm=True, date=GAP_DAY, time="03:00")

    [appointment] = appointments_of(world)
    assert appointment.starts_at == datetime.datetime(2027, 3, 28, 1, 0, tzinfo=UTC)


def test_the_last_time_before_the_skipped_hour_is_accepted(world, counter):
    entry(counter, world, confirm=True, date=GAP_DAY, time="01:45")

    [appointment] = appointments_of(world)
    assert appointment.starts_at == datetime.datetime(2027, 3, 28, 0, 45, tzinfo=UTC)


def test_a_staff_reschedule_into_the_skipped_spring_hour_is_a_form_error(world, counter):
    appointment = booked_client_appointment(world)

    response = moved(counter, appointment, GAP_DAY, "02:30")

    assert response.status_code == 200
    assert fresh(appointment).starts_at == at("10:00")


def test_a_refused_reschedule_into_the_skipped_hour_tells_the_client_nothing(
    world, counter, committed
):
    appointment = booked_client_appointment(world)

    with committed():
        moved(counter, appointment, GAP_DAY, "02:30")

    assert messages(world.shop, "CHANGE") == []


# --- The repeated autumn hour: the first occurrence is meant --------------------------------------


def test_an_ambiguous_autumn_time_in_a_staff_entry_means_the_first_occurrence(world, counter):
    entry(counter, world, confirm=True, date=REPEAT_DAY, time="02:30")

    [appointment] = appointments_of(world)
    # The first 02:30 is still summer time (UTC+2); the second would be 01:30 UTC.
    assert appointment.starts_at == datetime.datetime(2027, 10, 31, 0, 30, tzinfo=UTC)


def test_an_ambiguous_autumn_time_in_a_staff_reschedule_means_the_first_occurrence(world, counter):
    appointment = booked_client_appointment(world)

    moved(counter, appointment, REPEAT_DAY, "02:30")

    assert fresh(appointment).starts_at == datetime.datetime(2027, 10, 31, 0, 30, tzinfo=UTC)


def test_the_time_after_the_repeated_hour_is_read_as_winter_time(world, counter):
    entry(counter, world, confirm=True, date=REPEAT_DAY, time="03:00")

    [appointment] = appointments_of(world)
    assert appointment.starts_at == datetime.datetime(2027, 10, 31, 2, 0, tzinfo=UTC)


# --- Dates in the active language's format --------------------------------------------------------

DOTTED_DATE = re.compile(r"\b\d{1,2}\.\d{1,2}\.\d{2,4}\b")
PAST_DAY = datetime.date(2027, 3, 5)  # a Friday before "now" (Monday 2027-03-08 08:30)


def a_finished_appointment_with_a_client(world):
    client = make_client(world.shop, name="Kai Kruse")
    return attach(
        make_appointment(world.ali, world.skin_fade, local(PAST_DAY, "10:00")),
        client,
    ), client


def date_pages(world, counter, lang):
    """The pages of the Counter Screen that name the date of the finished Appointment."""
    appointment, client = a_finished_appointment_with_a_client(world)
    paths = {
        "needs_outcome": url("counter:needs_outcome", lang=lang),
        "client": url("counter:client", client.pk, lang=lang),
        "appointment": url("counter:appointment", appointment.pk, lang=lang),
        "that_day": url("counter:today", lang=lang, date=PAST_DAY.isoformat()),
    }
    return {name: readable(get(counter, path)) for name, path in paths.items()}


@pytest.fixture
def march_8(clock):
    clock.set(local(datetime.date(2027, 3, 8), "08:30"))


@pytest.mark.usefixtures("march_8")
@pytest.mark.parametrize("page", ["needs_outcome", "client", "appointment", "that_day"])
def test_english_pages_show_dates_in_the_english_format_not_dotted(world, counter, page):
    content = date_pages(world, counter, "en")[page]

    assert mentions_date(content, PAST_DAY)
    assert DOTTED_DATE.search(content) is None


@pytest.mark.usefixtures("march_8")
@pytest.mark.parametrize("page", ["needs_outcome", "client", "appointment", "that_day"])
def test_german_pages_show_dates_in_the_german_format(world, counter, page):
    content = date_pages(world, counter, "de")[page]

    assert mentions_date(content, PAST_DAY)


# --- A new Client whose phone matches an existing Client ------------------------------------------


def confirm_page(counter, world, **form):
    """The first send of an entry that breaks a rule (not on the grid), so staff must confirm."""
    return entry(counter, world, lang="en", time="10:10", **form)


def test_the_confirm_page_says_the_existing_client_is_used_when_the_phone_matches(world, counter):
    make_client(world.shop, name="Kai Kruse", phone=PHONE)

    response = confirm_page(counter, world, name="Kai K.", phone="+49 151 1234 5678")

    page = readable(response)
    assert response.status_code == 200
    assert 'name="confirm"' in page
    assert "Kai Kruse" in page
    assert "existing" in page.lower()


def test_the_confirm_page_creates_no_client_before_staff_confirm(world, counter):
    make_client(world.shop, name="Kai Kruse", phone=PHONE)

    confirm_page(counter, world, name="Kai K.", phone="0151 12345678")

    assert client_count(world) == 1
    assert appointments_of(world) == []


def test_the_confirm_page_for_a_really_new_client_does_not_name_another_client(world, counter):
    make_client(world.shop, name="Kai Kruse", phone=PHONE)

    page = readable(confirm_page(counter, world, name="Mia Meier", phone="+4917012345678"))

    assert 'name="confirm"' in page
    assert "Kai Kruse" not in page


def test_the_existing_client_of_another_shop_is_not_named_on_the_confirm_page(
    world, other_world, counter
):
    make_client(other_world.shop, name="Berta Kruse", phone=PHONE)

    page = readable(confirm_page(counter, world, name="Kai K.", phone=PHONE))

    assert "Berta Kruse" not in page


def test_confirming_uses_the_existing_client_and_keeps_their_name(world, counter):
    existing = make_client(world.shop, name="Kai Kruse", phone=PHONE)

    entry(counter, world, confirm=True, time="10:10", name="Kai K.", phone="+49 151 1234 5678")

    [appointment] = appointments_of(world)
    assert appointment.client == existing
    assert fresh(existing).name == "Kai Kruse"
    assert client_count(world) == 1
