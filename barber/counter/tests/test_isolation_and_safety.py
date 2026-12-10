"""Who gets a Counter Screen, tenant isolation and request safety (docs/specs/counter.md, sections 1
and 9; ADR-0005, ADR-0007, ADR-0009).

Shop A is the Shop the counter is logged in to. Shop B is an identical Shop with its own Clients,
Appointments, Walk-ins and Client Notes, all named so they cannot be mistaken for Shop A's.
"""

import copy

import pytest
from django.test import Client as Browser

from barber.clients.models import ClientNote
from barber.tenancy.context import shop_context

from .support import (
    A_HOST,
    B_HOST,
    PASSWORD,
    appointment_of,
    appointments_of,
    at,
    attach,
    client_count,
    entry_form,
    exists,
    fresh,
    get,
    make_appointment,
    make_client,
    make_walk_in,
    post,
    readable,
    reload,
    set_counter_password,
    status,
    url,
)

OPEN_URLS = [
    "counter:login",
    "counter:today",
    "counter:today_columns",
    "counter:entry_new",
    "counter:needs_outcome",
    "counter:affected",
    "counter:queue",
    "counter:walk_in_add",
    "counter:clients",
]
ID_URLS = [
    "counter:appointment",
    "counter:appointment_reschedule",
    "counter:appointment_cancel",
    "counter:appointment_outcome",
    "counter:appointment_correct",
    "counter:walk_in_action",
    "counter:walk_in_barber",
    "counter:client",
    "counter:client_edit",
    "counter:note_add",
    "counter:note_edit",
    "counter:note_delete",
]
ALL_URLS = [(name, ()) for name in OPEN_URLS] + [(name, (1,)) for name in ID_URLS]
ALL_URLS += [("counter:logout", ())]
ALL_IDS = [name for name, _ in ALL_URLS]


POST_ONLY = [
    "counter:logout",
    "counter:appointment_cancel",
    "counter:appointment_outcome",
    "counter:appointment_correct",
    "counter:walk_in_action",
    "counter:walk_in_barber",
    "counter:walk_in_add",
    "counter:client_edit",
    "counter:note_add",
    "counter:note_edit",
    "counter:note_delete",
]


def allowed_404(name, send):
    """A Site Plan Shop answers 404. Using a method the URL does not take may say 405 instead."""
    wrong_method = send is post or name in POST_ONLY
    return (404, 405) if wrong_method else (404,)


def make_site_plan(shop):
    from barber.shops.models import Shop

    shop.plan = Shop.Plan.SITE
    shop.save()


# --- Only Booking Plan Shops have a Counter Screen ------------------------------------------------


@pytest.mark.parametrize(("name", "args"), ALL_URLS, ids=ALL_IDS)
@pytest.mark.parametrize("lang", ["de", "en"])
def test_a_site_plan_shop_has_no_counter_screen_at_all(world, web, name, args, lang):
    set_counter_password(world.shop)
    make_site_plan(world.shop)

    for send in (get, post):
        response = send(web, url(name, *args, lang=lang))
        assert response.status_code in allowed_404(name, send)


@pytest.mark.parametrize(("name", "args"), ALL_URLS, ids=ALL_IDS)
def test_a_shop_that_drops_to_the_site_plan_loses_its_counter_screen_even_when_logged_in(
    world, counter, name, args
):
    make_site_plan(world.shop)

    assert get(counter, url(name, *args)).status_code in allowed_404(name, get)


def test_a_site_plan_shop_cannot_log_in_even_with_the_right_password(world, web):
    set_counter_password(world.shop)
    make_site_plan(world.shop)

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 404
    assert get(web, url("counter:today")).status_code == 404


def test_one_shops_plan_does_not_switch_the_counter_screen_of_another_shop(
    world, other_world, counter
):
    set_counter_password(other_world.shop)
    make_site_plan(other_world.shop)

    assert get(counter, url("counter:today"), host=A_HOST).status_code == 200
    assert get(Browser(), url("counter:login"), host=B_HOST).status_code == 404


# --- Another Shop's ids ---------------------------------------------------------------------------


@pytest.fixture
def foreign(other_world):
    """Shop B's rows, with names that never appear in Shop A."""
    client = make_client(other_world.shop, name="Berta Fremd", phone="+4917099988877")
    appointment = appointment_of(other_world, client, at("10:00"))
    ended = attach(
        make_appointment(other_world.ben, other_world.skin_fade, at("09:00"), duration=45),
        make_client(other_world.shop, name="Egon Ended", phone="+4917099988876"),
    )
    with shop_context(other_world.shop):
        note = ClientNote.objects.create(client=client, text="Fremde Notiz")
    walk_in = make_walk_in(other_world.ali, other_world.skin_fade, name="Fremder Fritz")
    return {
        "client": client,
        "appointment": appointment,
        "ended": ended,
        "note": note,
        "walk_in": walk_in,
    }


FOREIGN_NAMES = ["Berta Fremd", "Egon Ended", "Fremde Notiz", "Fremder Fritz"]

# (url name, key of the foreign row, method, form data)
REACHES = [
    ("counter:appointment", "appointment", "get", {}),
    ("counter:appointment_reschedule", "appointment", "get", {}),
    (
        "counter:appointment_reschedule",
        "appointment",
        "post",
        {"date": "2027-03-08", "time": "11:00", "confirm": "1"},
    ),
    ("counter:appointment_cancel", "appointment", "post", {}),
    ("counter:appointment_outcome", "ended", "post", {"outcome": "completed"}),
    ("counter:appointment_correct", "ended", "post", {"outcome": "booked"}),
    ("counter:walk_in_action", "walk_in", "post", {"action": "start"}),
    ("counter:walk_in_action", "walk_in", "post", {"action": "leave"}),
    ("counter:client", "client", "get", {}),
    ("counter:client_edit", "client", "post", {"name": "Hijacked", "email": "h@example.com"}),
    ("counter:note_add", "client", "post", {"text": "Planted note"}),
    ("counter:note_edit", "note", "post", {"text": "Rewritten"}),
    ("counter:note_delete", "note", "post", {}),
]


@pytest.mark.parametrize(
    ("name", "key", "method", "data"),
    REACHES,
    ids=[f"{name.split(':')[1]}-{method}-{i}" for i, (name, _k, method, _d) in enumerate(REACHES)],
)
def test_another_shops_id_is_a_404_whatever_is_asked(
    world, foreign, counter, clock, name, key, method, data
):
    clock.set(at("12:00"))
    path = url(name, foreign[key].pk)

    response = get(counter, path) if method == "get" else post(counter, path, data)

    assert response.status_code == 404


def test_another_shops_id_changes_nothing_in_the_other_shop(world, foreign, counter, clock):
    clock.set(at("12:00"))
    for name, key, method, data in REACHES:
        row = foreign[key]
        if method == "post":
            post(counter, url(name, row.pk), data)

    assert fresh(foreign["appointment"]).status == "booked"
    assert fresh(foreign["appointment"]).starts_at == at("10:00")
    assert fresh(foreign["ended"]).status == "booked"
    assert fresh(foreign["client"]).name == "Berta Fremd"
    assert fresh(foreign["note"]).text == "Fremde Notiz"
    assert exists(foreign["note"])
    assert reload(foreign["walk_in"]).status == status("WAITING")
    with shop_context(foreign["client"].shop):
        assert ClientNote.objects.count() == 1


def test_walk_ins_of_another_shop_cannot_be_moved_or_given_to_a_barber_of_this_shop(
    world, foreign, counter
):
    walk_in = foreign["walk_in"]

    for action in ["up", "down", "undo", "complete"]:
        post(counter, url("counter:walk_in_action", walk_in.pk), {"action": action})
    response = post(counter, url("counter:walk_in_barber", walk_in.pk), {"barber": world.ben.pk})

    assert response.status_code == 404
    assert reload(walk_in).barber == foreign["walk_in"].barber


@pytest.mark.parametrize(
    "name",
    [
        "counter:today",
        "counter:today_columns",
        "counter:needs_outcome",
        "counter:affected",
        "counter:queue",
        "counter:clients",
    ],
)
def test_no_counter_page_shows_another_shops_clients_appointments_notes_or_walk_ins(
    world, foreign, counter, clock, name
):
    clock.set(at("12:00"))

    page = readable(get(counter, url(name, date="2027-03-08", q="Fremd")))

    for stranger in FOREIGN_NAMES:
        assert stranger not in page


def test_searching_for_another_shops_client_by_name_or_phone_finds_nothing(world, foreign, counter):
    by_name = readable(get(counter, url("counter:clients", q="Berta")))
    by_phone = readable(get(counter, url("counter:clients", q="0170 99988877")))

    assert "Berta Fremd" not in by_name
    assert "Berta Fremd" not in by_phone


def test_a_staff_entry_cannot_use_another_shops_client_even_when_the_phone_matches(
    world, foreign, counter, committed
):
    # Shop B's Berta has this phone; in Shop A the same number is a different, new Client.
    with committed():
        post(
            counter,
            url("counter:entry_new"),
            entry_form(world, name="Anna Neu", phone="0170 99988877", confirm="1"),
        )

    [appointment] = appointments_of(world)
    assert appointment.client.name == "Anna Neu"
    assert appointment.client.shop_id == world.shop.pk
    assert fresh(foreign["client"]).name == "Berta Fremd"
    assert client_count(world) == 1


def test_a_login_of_shop_b_does_not_open_shop_a_counter_screen(world, other_world, counter_b):
    assert get(counter_b, url("counter:today"), host=B_HOST).status_code == 200
    assert get(counter_b, url("counter:today"), host=A_HOST).status_code == 302


# --- Requests that are not from the Counter Screen's own pages ------------------------------------


def strict_browser(logged_in):
    """A browser with the same cookies that insists on CSRF tokens, as a real browser would."""
    strict = Browser(enforce_csrf_checks=True)
    strict.cookies = copy.copy(logged_in.cookies)
    return strict


def test_a_post_without_a_csrf_token_is_refused_and_changes_nothing(world, counter):
    client = make_client(world.shop)
    strict = strict_browser(counter)

    response = post(strict, url("counter:note_add", client.pk), {"text": "Sneaky"})

    assert response.status_code == 403
    with shop_context(world.shop):
        assert ClientNote.objects.count() == 0


def test_a_post_with_the_csrf_token_of_the_page_is_accepted(world, counter):
    client = make_client(world.shop)
    strict = strict_browser(counter)
    page = get(strict, url("counter:client", client.pk))
    assert page.status_code == 200
    token = strict.cookies["csrftoken"].value

    response = post(
        strict, url("counter:note_add", client.pk), {"text": "Honest", "csrfmiddlewaretoken": token}
    )

    assert response.status_code in (200, 302)
    with shop_context(world.shop):
        assert [note.text for note in ClientNote.objects.all()] == ["Honest"]


def test_cancelling_without_a_csrf_token_is_refused(world, counter):
    appointment = appointment_of(world, make_client(world.shop), at("10:00"))
    strict = strict_browser(counter)

    response = post(strict, url("counter:appointment_cancel", appointment.pk))

    assert response.status_code == 403
    assert fresh(appointment).status == "booked"


def test_the_login_form_is_protected_by_csrf_too(world):
    set_counter_password(world.shop)
    strict = Browser(enforce_csrf_checks=True)

    response = post(strict, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 403


LINK_UNSAFE = [name for name in POST_ONLY if name not in ("counter:logout", "counter:walk_in_add")]


@pytest.mark.parametrize("name", LINK_UNSAFE)
def test_pages_that_change_things_refuse_a_plain_link_visit(world, counter, name):
    client = make_client(world.shop)
    appointment = appointment_of(world, client, at("10:00"))
    walk_in = make_walk_in(world.ali, world.skin_fade, name="Wanda Wait")
    with shop_context(world.shop):
        note = ClientNote.objects.create(client=client, text="A note")
    row = {
        "counter:appointment_cancel": appointment,
        "counter:appointment_outcome": appointment,
        "counter:appointment_correct": appointment,
        "counter:walk_in_action": walk_in,
        "counter:walk_in_barber": walk_in,
        "counter:client_edit": client,
        "counter:note_add": client,
        "counter:note_edit": note,
        "counter:note_delete": note,
    }[name]

    response = get(counter, url(name, row.pk))

    assert response.status_code == 405
    assert fresh(appointment).status == "booked"
    assert exists(note)
