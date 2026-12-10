"""Clients on the Counter Screen (docs/specs/counter.md, section 6; clients spec).

Search by name or phone (a local number like "0151 12345678" finds +4915112345678). A Client page
shows details, upcoming and past Appointments at this Shop and Client Notes. Staff add, edit and
delete Client Notes and correct a Client's name and email, but never the phone: a new phone is a
new Client. Deleting a Client is an Operator's job, not offered here.

Now is Monday 2027-03-08 08:30 (the ``monday`` fixture).
"""

import datetime
import re

import pytest

from barber.clients.models import Client, ClientNote
from barber.tenancy.context import shop_context

from .support import (
    PHONE,
    PHONE_LOCAL,
    SECOND_PHONE,
    THIRD_PHONE,
    appointment_of,
    at,
    client_count,
    fresh,
    get,
    make_client,
    mentions_date,
    post,
    readable,
    url,
)

pytestmark = pytest.mark.usefixtures("monday")


def search(counter, q, lang="de"):
    return readable(get(counter, url("counter:clients", lang=lang, q=q)))


def make_note(client, text="Prefers the quiet chair"):
    with shop_context(client.shop):
        return ClientNote.objects.create(client=client, text=text)


def notes_of(client):
    with shop_context(client.shop):
        return list(ClientNote.objects.filter(client=client).order_by("pk"))


def squashed(page):
    return re.sub(r"[\s\-()]", "", page)


# --- Search ---------------------------------------------------------------------------------------


def test_a_client_is_found_by_part_of_their_name(world, counter):
    make_client(world.shop, name="Kai Kruse")
    make_client(world.shop, name="Mia Meier", phone=SECOND_PHONE)

    page = search(counter, "Kru")

    assert "Kai Kruse" in page
    assert "Mia Meier" not in page


def test_a_search_by_name_ignores_upper_and_lower_case(world, counter):
    make_client(world.shop, name="Kai Kruse")

    assert "Kai Kruse" in search(counter, "kAI krUSE")


def test_a_client_is_found_by_their_phone_written_the_german_way(world, counter):
    make_client(world.shop, name="Kai Kruse", phone=PHONE)
    make_client(world.shop, name="Mia Meier", phone=SECOND_PHONE)

    page = search(counter, PHONE_LOCAL)

    assert "Kai Kruse" in page
    assert "Mia Meier" not in page


@pytest.mark.parametrize(
    "written", ["+4915112345678", "+49 151 12345678", "0151/12345678", "015112345678"]
)
def test_a_client_is_found_by_their_phone_however_it_is_written(world, counter, written):
    make_client(world.shop, name="Kai Kruse", phone=PHONE)

    assert "Kai Kruse" in search(counter, written)


def test_a_search_with_no_match_shows_no_clients(world, counter):
    make_client(world.shop, name="Kai Kruse")

    page = search(counter, "Zacharias")

    assert "Kai Kruse" not in page


def test_a_search_that_is_neither_a_name_nor_a_phone_does_not_break_the_page(world, counter):
    make_client(world.shop, name="Kai Kruse")

    response = get(counter, url("counter:clients", q="%%%___;--"))

    assert response.status_code == 200


def test_the_client_list_opens_without_a_search(world, counter):
    assert get(counter, url("counter:clients")).status_code == 200


def test_each_result_links_to_the_client_page(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    assert url("counter:client", client.pk) in search(counter, "Kruse")


def test_a_search_only_finds_clients_of_this_shop(world, other_world, counter):
    make_client(other_world.shop, name="Berta Kruse", phone=PHONE)
    make_client(world.shop, name="Kai Kruse", phone=SECOND_PHONE)

    by_name = search(counter, "Kruse")
    by_phone = search(counter, PHONE_LOCAL)

    assert "Kai Kruse" in by_name
    assert "Berta Kruse" not in by_name
    assert "Berta Kruse" not in by_phone


def test_the_same_phone_in_another_shop_is_not_the_same_client(world, other_world, counter):
    mine = make_client(world.shop, name="Kai Kruse", phone=PHONE)
    make_client(other_world.shop, name="Berta Kruse", phone=PHONE)

    page = search(counter, PHONE_LOCAL)

    assert url("counter:client", mine.pk) in page


# --- The Client page ------------------------------------------------------------------------------


def client_page(counter, client, lang="de"):
    return readable(get(counter, url("counter:client", client.pk, lang=lang)))


def test_the_client_page_shows_name_phone_and_email(world, counter):
    client = make_client(world.shop, name="Kai Kruse", email="kai@example.com")

    page = client_page(counter, client)

    assert "Kai Kruse" in page
    assert "kai@example.com" in page
    assert "15112345678" in squashed(page)


def test_the_client_page_shows_upcoming_and_past_appointments_at_this_shop(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    upcoming = datetime.date(2027, 3, 15)
    past = datetime.date(2027, 3, 1)
    appointment_of(world, client, at("10:00", upcoming))
    appointment_of(world, client, at("11:00", past), status="COMPLETED")

    page = client_page(counter, client)

    assert mentions_date(page, upcoming)
    assert mentions_date(page, past)
    assert "Skin Fade" in page


def test_the_client_page_shows_only_this_clients_appointments(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    other = make_client(world.shop, name="Mia Meier", phone=SECOND_PHONE)
    appointment_of(world, client, at("10:00", datetime.date(2027, 3, 15)))
    appointment_of(world, other, at("10:00", datetime.date(2027, 3, 19)))

    page = client_page(counter, client)

    assert mentions_date(page, datetime.date(2027, 3, 15))
    assert not mentions_date(page, datetime.date(2027, 3, 19))


def test_the_client_page_shows_the_client_notes(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    make_note(client, "Prefers the quiet chair")
    make_note(client, "Allergic to the blue aftershave")

    page = client_page(counter, client)

    assert "Prefers the quiet chair" in page
    assert "Allergic to the blue aftershave" in page


def test_the_client_page_does_not_offer_to_change_the_phone(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    page = client_page(counter, client)

    assert 'name="phone"' not in page


def test_the_client_page_is_in_german_or_english(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    appointment_of(world, client, at("10:00", datetime.date(2027, 3, 15)))

    assert "Skin Fade" in client_page(counter, client, lang="de")
    assert "Skin fade" in client_page(counter, client, lang="en")


# --- Correcting name and email --------------------------------------------------------------------


def edit(counter, client, **form):
    return post(counter, url("counter:client_edit", client.pk), form)


def test_staff_can_correct_a_clients_name_and_email(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    response = edit(counter, client, name="Kai Kruse-Lang", email="kai@example.com")

    saved = fresh(client)
    assert response.status_code in (200, 302)
    assert (saved.name, saved.email) == ("Kai Kruse-Lang", "kai@example.com")


def test_the_phone_cannot_be_changed_from_the_counter(world, counter):
    client = make_client(world.shop, name="Kai Kruse", phone=PHONE)

    edit(counter, client, name="Kai Kruse", email="", phone=THIRD_PHONE)

    assert fresh(client).phone == PHONE
    assert client_count(world) == 1


def test_a_changed_phone_sent_along_with_a_new_name_still_changes_only_the_name(world, counter):
    client = make_client(world.shop, name="Kai Kruse", phone=PHONE)

    edit(counter, client, name="Kai K.", email="", phone=THIRD_PHONE)

    saved = fresh(client)
    assert (saved.name, saved.phone) == ("Kai K.", PHONE)


def test_a_client_cannot_be_given_an_empty_name(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    edit(counter, client, name="", email="")

    assert fresh(client).name == "Kai Kruse"


def test_an_email_that_is_not_an_email_is_refused(world, counter):
    client = make_client(world.shop, name="Kai Kruse", email="kai@example.com")

    edit(counter, client, name="Kai Kruse", email="not-an-email")

    assert fresh(client).email == "kai@example.com"


def test_the_email_cannot_be_removed_from_a_client_who_wants_to_hear_by_email(world, counter):
    client = make_client(world.shop, name="Kai Kruse", email="kai@example.com", channel="EMAIL")

    edit(counter, client, name="Kai Kruse", email="")

    assert fresh(client).email == "kai@example.com"


def test_editing_a_client_needs_a_post(world, counter):
    client = make_client(world.shop)

    assert get(counter, url("counter:client_edit", client.pk)).status_code == 405


# --- Client Notes ---------------------------------------------------------------------------------


def test_staff_can_add_a_client_note(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    response = post(
        counter, url("counter:note_add", client.pk), {"text": "Prefers the quiet chair"}
    )

    assert response.status_code in (200, 302)
    [note] = notes_of(client)
    assert note.text == "Prefers the quiet chair"
    assert "Prefers the quiet chair" in client_page(counter, client)


def test_an_empty_client_note_is_not_saved(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    post(counter, url("counter:note_add", client.pk), {"text": ""})
    post(counter, url("counter:note_add", client.pk), {"text": "   "})

    assert notes_of(client) == []


def test_a_note_is_added_to_the_client_it_was_written_for(world, counter):
    kai = make_client(world.shop, name="Kai Kruse")
    mia = make_client(world.shop, name="Mia Meier", phone=SECOND_PHONE)

    post(counter, url("counter:note_add", mia.pk), {"text": "About Mia"})

    assert notes_of(kai) == []
    assert [note.text for note in notes_of(mia)] == ["About Mia"]


def test_staff_can_edit_a_client_note(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    note = make_note(client, "Prefers the quiet chair")

    response = post(
        counter, url("counter:note_edit", note.pk), {"text": "Prefers the window chair"}
    )

    assert response.status_code in (200, 302)
    assert [saved.text for saved in notes_of(client)] == ["Prefers the window chair"]


def test_a_client_note_cannot_be_edited_to_nothing(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    note = make_note(client, "Prefers the quiet chair")

    post(counter, url("counter:note_edit", note.pk), {"text": ""})

    assert [saved.text for saved in notes_of(client)] == ["Prefers the quiet chair"]


def test_staff_can_delete_a_client_note(world, counter):
    client = make_client(world.shop, name="Kai Kruse")
    note = make_note(client, "Prefers the quiet chair")
    keep = make_note(client, "Pays by card")

    response = post(counter, url("counter:note_delete", note.pk))

    assert response.status_code in (200, 302)
    assert [saved.pk for saved in notes_of(client)] == [keep.pk]
    assert "Prefers the quiet chair" not in client_page(counter, client)


@pytest.mark.parametrize("name", ["counter:note_edit", "counter:note_delete"])
def test_editing_or_deleting_a_note_needs_a_post(world, counter, name):
    note = make_note(make_client(world.shop))

    assert get(counter, url(name, note.pk)).status_code == 405
    assert len(notes_of(note.client)) == 1


def test_deleting_a_client_is_not_something_the_counter_screen_does(world, counter):
    client = make_client(world.shop, name="Kai Kruse")

    for path in [
        url("counter:client", client.pk) + "delete/",
        url("counter:client_edit", client.pk) + "delete/",
    ]:
        assert post(counter, path, {"delete": "1"}).status_code in (404, 405)

    with shop_context(world.shop):
        assert Client.objects.filter(pk=client.pk).exists()
