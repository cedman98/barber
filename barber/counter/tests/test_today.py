"""The day on the Counter Screen (docs/specs/counter.md, sections 2, 7 and 8).

One column per Barber who works the day or has Appointments or Walk-ins that day. Fixture Shop: Ali
works Monday to Friday, Ben Monday to Saturday. Monday is 2027-03-08, Saturday 2027-03-13.
"""

import datetime
import re

import pytest
from django.contrib.staticfiles import finders
from django.test import Client

from barber.booking.tests.factories import make_absence, make_closure

from .support import (
    MON_ISO,
    SECOND_PHONE,
    at,
    attach,
    external_resources,
    get,
    local,
    make_appointment,
    make_client,
    make_walk_in,
    readable,
    url,
)

SAT_ISO = "2027-03-13"
SAT = datetime.date(2027, 3, 13)


def day_page(counter, date=MON_ISO, lang="de", **query):
    return get(counter, url("counter:today", lang=lang, date=date, **query))


def shows(content, name):
    """The Barber's name appears as a word (Ali must not match 'Alias' or the like)."""
    return re.search(rf"\b{name}\b", content) is not None


# --- Which columns -------------------------------------------------------------------------------


def test_the_counter_screen_opens_on_today_by_default(world, counter, clock):
    clock.set(at("08:30"))
    make_appointment(world.ali, world.skin_fade, at("11:15"))
    attach(
        make_appointment(
            world.ben, world.skin_fade, at("12:20", datetime.date(2027, 3, 9)), duration=45
        ),
        make_client(world.shop, name="Tuesday Tilo"),
    )

    page = readable(get(counter, url("counter:today")))

    assert "11:15" in page
    assert "Tuesday Tilo" not in page


def test_a_column_is_shown_for_each_barber_who_works_that_day_in_display_order(world, counter):
    page = readable(day_page(counter))

    assert shows(page, "Ali") and shows(page, "Ben")
    assert re.search(r"\bAli\b.*\bBen\b", page, re.DOTALL)


def test_a_barber_who_does_not_work_that_day_has_no_column(world, counter):
    page = readable(day_page(counter, SAT_ISO))

    assert shows(page, "Ben")
    assert not shows(page, "Ali")


def test_an_off_barber_with_an_appointment_that_day_has_a_column(world, counter):
    make_appointment(world.ali, world.skin_fade, local(SAT, "10:00"))

    page = readable(day_page(counter, SAT_ISO))

    assert shows(page, "Ali") and shows(page, "Ben")


def test_an_off_barber_with_a_walk_in_that_day_has_a_column(world, counter, clock):
    clock.set(local(SAT, "09:30"))
    make_walk_in(world.ali, world.skin_fade, added_at=local(SAT, "09:00"))

    page = readable(day_page(counter, SAT_ISO))

    assert shows(page, "Ali")


# --- What a column shows -------------------------------------------------------------------------


def test_the_rota_intervals_of_the_day_are_shown(world, counter):
    page = readable(day_page(counter))

    for clock_time in ["10:00", "14:00", "15:00", "19:00", "09:00", "17:00"]:
        assert clock_time in page


def test_an_appointment_shows_time_service_client_and_note(world, counter):
    client = make_client(world.shop, name="Mia Meier")
    attach(
        make_appointment(world.ali, world.skin_fade, at("11:15"), note="Bring the old photo"),
        client,
    )

    page = readable(day_page(counter))

    assert "11:15" in page
    assert "Skin Fade" in page
    assert "Mia Meier" in page
    assert "Bring the old photo" in page


def test_the_service_is_shown_in_the_language_of_the_page(world, counter):
    make_appointment(world.ali, world.skin_fade, at("11:15"))

    assert "Skin Fade" in readable(day_page(counter, lang="de"))
    assert "Skin fade" in readable(day_page(counter, lang="en"))


def test_an_appointment_without_a_client_is_shown_too(world, counter):
    make_appointment(world.ali, world.skin_fade, at("11:15"), source="STAFF", note="Phone call")

    page = readable(day_page(counter))

    assert "11:15" in page
    assert "Phone call" in page


def test_a_cancelled_appointment_is_not_shown(world, counter):
    attach(
        make_appointment(world.ali, world.skin_fade, at("11:15"), status="CANCELLED"),
        make_client(world.shop, name="Cancelled Carla"),
    )

    page = readable(day_page(counter))

    assert "Cancelled Carla" not in page
    assert "11:15" not in page


def test_completed_and_no_show_appointments_are_shown(world, counter):
    attach(
        make_appointment(world.ali, world.skin_fade, at("11:15"), status="COMPLETED"),
        make_client(world.shop, name="Done Dora"),
    )
    attach(
        make_appointment(world.ali, world.skin_fade, at("12:20"), status="NO_SHOW"),
        make_client(world.shop, name="Absent Arno", phone=SECOND_PHONE),
    )

    page = readable(day_page(counter))

    assert "Done Dora" in page and "Absent Arno" in page


def test_a_closure_is_shown_on_the_day(world, counter):
    assert "11:20" not in readable(day_page(counter))
    make_closure(world.shop, at("11:20"), at("12:40"))

    page = readable(day_page(counter))

    assert "11:20" in page and "12:40" in page


def test_an_absence_is_shown_on_the_day(world, counter):
    assert "16:10" not in readable(day_page(counter))
    make_absence(world.ali, at("16:10"), at("17:50"))

    page = readable(day_page(counter))

    assert "16:10" in page and "17:50" in page


def test_the_walk_in_in_the_chair_is_shown(world, counter, clock):
    clock.set(at("10:20"))
    make_walk_in(
        world.ali,
        world.skin_fade,
        name="Hakan Hereandnow",
        state="IN_THE_CHAIR",
        added_at=at("09:55"),
        started_at=at("10:10"),
    )

    assert "Hakan Hereandnow" in readable(day_page(counter))


def test_the_day_is_in_the_shops_time_zone_in_summer_time_too(world, counter):
    summer_monday = datetime.date(2027, 3, 29)  # UTC+2: 10:20 local is 08:20 UTC
    make_appointment(world.ali, world.skin_fade, local(summer_monday, "10:20"))

    page = readable(day_page(counter, "2027-03-29"))

    assert "10:20" in page
    assert "08:20" not in page


# --- Moving between days -------------------------------------------------------------------------


def test_the_page_links_to_the_previous_and_the_next_day(world, counter):
    page = readable(day_page(counter))

    assert "date=2027-03-07" in page
    assert "date=2027-03-09" in page


def test_the_page_has_a_date_picker_that_sends_a_date(world, counter):
    page = readable(day_page(counter))

    assert 'name="date"' in page


def test_a_past_day_can_be_opened_and_shows_its_appointments(world, counter, clock):
    clock.set(at("12:00", datetime.date(2027, 3, 10)))
    attach(
        make_appointment(world.ali, world.skin_fade, at("11:15"), status="COMPLETED"),
        make_client(world.shop, name="Past Paul"),
    )

    response = day_page(counter)

    assert response.status_code == 200
    assert "Past Paul" in readable(response)


def test_a_date_that_is_not_a_date_does_not_break_the_page(world, counter):
    response = day_page(counter, "not-a-date")

    assert response.status_code in (200, 400, 404)


# --- Refreshing ----------------------------------------------------------------------------------


def test_the_page_refreshes_its_columns_about_every_30_seconds(world, counter):
    page = readable(day_page(counter))

    assert url("counter:today_columns", date=MON_ISO) in page
    assert re.search(r"every\s+30s", page)


def test_the_refresh_gets_only_the_columns_not_the_whole_page(world, counter):
    make_appointment(world.ali, world.skin_fade, at("11:15"))

    response = get(counter, url("counter:today_columns", date=MON_ISO))

    page = readable(response)
    assert response.status_code == 200
    assert "<html" not in page.lower()
    assert "11:15" in page


def test_the_refreshed_columns_follow_the_date_that_is_open(world, counter):
    page = readable(get(counter, url("counter:today_columns", date=SAT_ISO)))

    assert shows(page, "Ben")
    assert not shows(page, "Ali")


def test_the_refreshed_columns_hold_no_text_boxes_so_typing_is_never_lost(world, counter):
    page = readable(get(counter, url("counter:today_columns", date=MON_ISO)))

    assert "<textarea" not in page
    assert 'type="text"' not in page


# --- Banners ------------------------------------------------------------------------------------


def test_a_banner_links_to_appointments_that_no_longer_fit(world, counter, clock):
    clock.set(at("08:30"))
    make_closure(
        world.shop, at("11:00", datetime.date(2027, 3, 9)), at("12:00", datetime.date(2027, 3, 9))
    )
    make_appointment(world.ali, world.skin_fade, at("11:15", datetime.date(2027, 3, 9)))

    assert url("counter:affected") in readable(day_page(counter))


def test_there_is_no_banner_when_every_appointment_still_fits(world, counter, clock):
    clock.set(at("08:30"))
    make_appointment(world.ali, world.skin_fade, at("11:15", datetime.date(2027, 3, 9)))

    assert url("counter:affected") not in readable(day_page(counter))


def test_the_page_links_to_the_list_of_appointments_that_need_an_outcome(world, counter):
    assert url("counter:needs_outcome") in readable(day_page(counter))


# --- Look and language ---------------------------------------------------------------------------


def test_the_counter_screen_is_german_by_default_and_english_on_request(world, counter):
    assert '<html lang="de"' in readable(day_page(counter, lang="de"))
    assert '<html lang="en"' in readable(day_page(counter, lang="en"))


def test_the_page_is_made_for_a_tablet_with_a_viewport(world, counter):
    assert '<meta name="viewport"' in readable(day_page(counter))


PAGES = [
    ("counter:login", (), False),
    ("counter:today", (), True),
    ("counter:entry_new", (), True),
    ("counter:needs_outcome", (), True),
    ("counter:affected", (), True),
    ("counter:queue", (), True),
    ("counter:clients", (), True),
]


@pytest.mark.parametrize(("name", "args", "needs_login"), PAGES)
def test_no_counter_page_loads_anything_from_another_site(world, counter, name, args, needs_login):
    browser = counter if needs_login else Client()
    page = readable(get(browser, url(name, *args)))

    assert external_resources(page) == []


@pytest.mark.parametrize(("name", "args", "needs_login"), PAGES)
def test_every_script_on_a_counter_page_is_a_file_of_ours(world, counter, name, args, needs_login):
    browser = counter if needs_login else Client()
    page = readable(get(browser, url(name, *args)))

    for source in re.findall(r"""<script[^>]+src=["']([^"']+)["']""", page):
        assert source.startswith("/static/"), source
        assert finders.find(source.removeprefix("/static/").split("?")[0]), source


def test_the_day_page_names_no_content_delivery_network(world, counter):
    page = readable(day_page(counter))

    assert "cdn" not in page.lower()
    assert "unpkg" not in page.lower()
