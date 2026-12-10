"""Access to the Counter Screen (docs/specs/counter.md, section 1; ADR-0005, ADR-0009).

One shared Counter Login (a password) per Booking Plan Shop. Ten wrong passwords within 15 minutes
lock the login for 15 minutes for that Shop and device. A login lasts 30 days. A Counter Login only
ever opens its own Shop's Counter Screen and never the internal admin.
"""

import datetime

import pytest
from django.contrib.sessions.models import Session
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

from barber.tenancy.context import shop_context

from .support import (
    A_HOST,
    B_HOST,
    NOW,
    PASSWORD,
    all_database_text,
    appointment_of,
    fresh,
    get,
    is_logged_in,
    make_client,
    post,
    readable,
    set_counter_password,
    text,
    url,
    wrong_passwords,
)

SECOND = datetime.timedelta(seconds=1)
MINUTE = datetime.timedelta(minutes=1)
DAY = datetime.timedelta(days=1)

# Every Counter Screen URL that does not need an id, then those that do (with an id that need not
# exist: logged-out visitors are sent to the login before anything is looked up).
OPEN_URLS = [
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
GUARDED = [(name, ()) for name in OPEN_URLS] + [(name, (1,)) for name in ID_URLS]
GUARDED += [("counter:logout", ())]
GUARDED_IDS = [name for name, _ in GUARDED]


# --- The login page -------------------------------------------------------------------------------


def test_the_counter_lives_under_theke_in_german_and_counter_in_english(world):
    assert url("counter:login").startswith("/theke/")
    assert url("counter:login", lang="en").startswith("/en/counter/")


def test_the_login_page_asks_for_a_password(world, web):
    response = get(web, url("counter:login"))

    assert response.status_code == 200
    assert 'type="password"' in text(response)


def test_the_login_page_is_in_german_by_default_and_in_english_on_request(world, web):
    assert "Passwort" in text(get(web, url("counter:login")))
    assert "Password" in text(get(web, url("counter:login", lang="en")))


def test_the_right_password_opens_the_counter_screen(world, web):
    set_counter_password(world.shop)

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 302
    assert is_logged_in(web)


def test_after_logging_in_staff_land_in_the_counter_screen_not_elsewhere(world, web):
    set_counter_password(world.shop)

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response["Location"].startswith("/theke/")


def test_logging_in_through_the_english_page_lands_on_the_english_counter_screen(world, web):
    set_counter_password(world.shop)

    response = post(web, url("counter:login", lang="en"), {"password": PASSWORD})

    assert response["Location"].startswith("/en/counter/")


def test_a_wrong_password_does_not_open_the_counter_screen(world, web):
    set_counter_password(world.shop)

    response = post(web, url("counter:login"), {"password": PASSWORD + "x"})

    assert response.status_code == 200
    assert not is_logged_in(web)


def test_an_empty_password_does_not_open_the_counter_screen(world, web):
    set_counter_password(world.shop)

    post(web, url("counter:login"), {"password": ""})
    post(web, url("counter:login"), {})

    assert not is_logged_in(web)


def test_the_password_is_case_sensitive_and_not_trimmed_into_a_match(world, web):
    set_counter_password(world.shop)

    post(web, url("counter:login"), {"password": PASSWORD.upper()})

    assert not is_logged_in(web)


def test_a_shop_without_a_counter_login_cannot_be_logged_in_to_with_any_password(world, web):
    for guess in ["", "password", "!", "None", "admin", "unusable"]:
        post(web, url("counter:login"), {"password": guess})

    assert not is_logged_in(web)


def test_the_login_does_not_follow_a_next_address_to_another_site(world, web):
    set_counter_password(world.shop)

    response = post(
        web, url("counter:login") + "?next=https://evil.example/steal", {"password": PASSWORD}
    )

    assert response.status_code == 302
    assert "evil.example" not in response["Location"]


# --- Logging out ----------------------------------------------------------------------------------


def test_logging_out_ends_the_login(world, counter):
    assert is_logged_in(counter)

    response = post(counter, url("counter:logout"))

    assert response.status_code == 302
    assert not is_logged_in(counter)


def test_logging_out_needs_a_post_so_a_link_cannot_do_it(world, counter):
    response = get(counter, url("counter:logout"))

    assert response.status_code == 405
    assert is_logged_in(counter)


def test_after_logging_out_the_password_works_again(world, counter):
    post(counter, url("counter:logout"))

    post(counter, url("counter:login"), {"password": PASSWORD})

    assert is_logged_in(counter)


# --- Who is let in --------------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "args"), GUARDED, ids=GUARDED_IDS)
def test_every_counter_page_sends_a_logged_out_visitor_to_the_login(world, web, name, args):
    path = url(name, *args)

    for send in (get, post):
        response = send(web, path)
        assert response.status_code in (302, 405), (send.__name__, response.status_code)
        if response.status_code == 302:
            assert response["Location"].startswith(url("counter:login"))


@pytest.mark.parametrize(("name", "args"), GUARDED, ids=GUARDED_IDS)
def test_an_english_visitor_is_sent_to_the_english_login(world, web, name, args):
    response = get(web, url(name, *args, lang="en"))

    if response.status_code == 302:
        assert response["Location"].startswith(url("counter:login", lang="en"))


def test_a_logged_out_post_changes_nothing(world, web, committed):
    appointment = appointment_of(world, make_client(world.shop))

    with committed():
        post(web, url("counter:appointment_cancel", appointment.pk))

    assert fresh(appointment).status == "booked"


def test_a_shops_counter_login_is_useless_on_another_shops_domain(world, other_world, counter):
    assert is_logged_in(counter, host=A_HOST)

    # The browser sends the same session cookie to the other Shop's domain.
    assert not is_logged_in(counter, host=B_HOST)


def test_one_shops_password_does_not_open_another_shops_counter_screen(world, other_world, web):
    set_counter_password(world.shop, "password-of-shop-a")
    set_counter_password(other_world.shop, "password-of-shop-b")

    post(web, url("counter:login"), {"password": "password-of-shop-a"}, host=B_HOST)

    assert not is_logged_in(web, host=B_HOST)
    assert not is_logged_in(web, host=A_HOST)


def test_each_shop_is_opened_by_its_own_password(world, other_world, web):
    set_counter_password(world.shop, "password-of-shop-a")
    set_counter_password(other_world.shop, "password-of-shop-b")

    post(web, url("counter:login"), {"password": "password-of-shop-b"}, host=B_HOST)

    assert is_logged_in(web, host=B_HOST)


def test_an_operator_logged_in_to_the_admin_is_not_let_into_a_shops_counter_screen(
    world, web, operator
):
    set_counter_password(world.shop)  # the Shop has a Counter Login, but this visitor lacks it
    web.force_login(operator)

    assert not is_logged_in(web)


def test_an_operator_cannot_use_the_counter_screen_of_a_shop_that_has_no_counter_login(
    world, web, operator
):
    web.force_login(operator)

    assert not is_logged_in(web)
    assert get(web, url("counter:login")).status_code == 200


def test_a_counter_login_never_reaches_the_internal_admin(world, counter):
    for path in ["/admin/", "/en/admin/", "/theke/admin/"]:
        response = get(counter, path)
        assert response.status_code != 200, path
        assert "Site administration" not in text(response)


# --- Storing the password -------------------------------------------------------------------------


def test_the_counter_login_checks_a_password_against_its_hash(world):
    row = set_counter_password(world.shop)

    assert row.check_password(PASSWORD) is True
    assert row.check_password(PASSWORD + "x") is False
    assert row.check_password("") is False


def test_setting_a_new_password_replaces_the_old_one(world, web):
    set_counter_password(world.shop, "the-old-password")
    row = set_counter_password(world.shop, "the-new-password")

    assert row.check_password("the-new-password")
    assert not row.check_password("the-old-password")
    post(web, url("counter:login"), {"password": "the-old-password"})
    assert not is_logged_in(web)
    post(web, url("counter:login"), {"password": "the-new-password"})
    assert is_logged_in(web)


def test_after_an_operator_changes_the_password_the_old_one_no_longer_logs_in(world, counter):
    set_counter_password(world.shop, "changed-by-an-operator")

    other_browser = Client()
    post(other_browser, url("counter:login"), {"password": PASSWORD})

    assert not is_logged_in(other_browser)


def test_the_password_is_stored_only_as_a_hash(world):
    set_counter_password(world.shop, "very-distinctive-raw-password-4711")

    assert "very-distinctive-raw-password-4711" not in all_database_text()


def test_a_shop_has_at_most_one_counter_login(world):
    from barber.counter.models import CounterLogin

    set_counter_password(world.shop)
    second = CounterLogin()
    second.set_password("another")

    with shop_context(world.shop), pytest.raises(IntegrityError), transaction.atomic():
        second.save()


def test_two_shops_can_each_have_a_counter_login_with_the_same_password(world, other_world, web):
    set_counter_password(world.shop, "same-password")
    set_counter_password(other_world.shop, "same-password")

    post(web, url("counter:login"), {"password": "same-password"}, host=A_HOST)

    assert is_logged_in(web, host=A_HOST)
    assert not is_logged_in(web, host=B_HOST)


def test_the_admin_never_shows_a_counter_login_password_or_hash(world, admin_session):
    set_counter_password(world.shop, "very-distinctive-raw-password-4711")

    response = admin_session.get(reverse("admin:shops_shop_change", args=[world.shop.pk]))

    assert response.status_code == 200
    page = readable(response)
    assert "very-distinctive-raw-password-4711" not in page
    for hash_marker in ["pbkdf2_", "argon2", "bcrypt", "scrypt$"]:
        assert hash_marker not in page


# --- Too many wrong passwords ---------------------------------------------------------------------


def test_nine_wrong_passwords_do_not_lock_the_login(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 9)

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 302
    assert is_logged_in(web)


def test_ten_wrong_passwords_lock_the_login_even_for_the_right_password(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 10)

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code in (200, 403, 429)
    assert not is_logged_in(web)


def test_the_lock_is_still_on_just_before_15_minutes_are_over(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 10)

    clock.set(NOW + 14 * MINUTE + 59 * SECOND)
    post(web, url("counter:login"), {"password": PASSWORD})

    assert not is_logged_in(web)


def test_the_lock_is_released_after_15_minutes(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 10)

    clock.set(NOW + 16 * MINUTE)
    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 302
    assert is_logged_in(web)


def test_wrong_passwords_more_than_15_minutes_apart_do_not_add_up(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 5)
    clock.set(NOW + 16 * MINUTE)
    wrong_passwords(web, 5)

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 302
    assert is_logged_in(web)


def test_the_lock_is_per_device_another_address_can_still_log_in(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 10, ip="10.0.0.1")

    response = post(web, url("counter:login"), {"password": PASSWORD}, ip="10.0.0.2")

    assert response.status_code == 302
    assert is_logged_in(web, ip="10.0.0.2")


def test_the_lock_is_per_shop_wrong_passwords_at_another_shop_do_not_count(
    world, other_world, web, clock
):
    set_counter_password(world.shop)
    set_counter_password(other_world.shop, "password-of-shop-b")
    wrong_passwords(web, 10, host=B_HOST)

    response = post(web, url("counter:login"), {"password": PASSWORD}, host=A_HOST)

    assert response.status_code == 302


def test_the_lock_follows_the_client_address_header_a_proxy_sets(world, web, clock, settings):
    settings.CLIENT_IP_HEADER = "HTTP_X_REAL_IP"
    set_counter_password(world.shop)

    for attempt in range(10):
        web.post(
            url("counter:login"),
            {"password": f"wrong-{attempt}"},
            HTTP_HOST=A_HOST,
            REMOTE_ADDR="172.18.0.2",
            HTTP_X_REAL_IP="203.0.113.7",
        )

    locked = web.post(
        url("counter:login"),
        {"password": PASSWORD},
        HTTP_HOST=A_HOST,
        REMOTE_ADDR="172.18.0.2",
        HTTP_X_REAL_IP="203.0.113.7",
    )
    other_visitor = web.post(
        url("counter:login"),
        {"password": PASSWORD},
        HTTP_HOST=A_HOST,
        REMOTE_ADDR="172.18.0.2",
        HTTP_X_REAL_IP="203.0.113.8",
    )

    assert locked.status_code != 302
    assert other_visitor.status_code == 302


# --- How long a login lasts -----------------------------------------------------------------------


def test_a_login_lasts_30_days(world, counter):
    seconds = counter.session.get_expiry_age()

    assert abs(seconds - 30 * 24 * 3600) < 120


def test_the_browser_is_told_to_keep_the_login_cookie_for_30_days(world, counter):
    from django.conf import settings

    cookie = counter.cookies[settings.SESSION_COOKIE_NAME]

    assert abs(int(cookie["max-age"]) - 30 * 24 * 3600) < 120


def test_after_the_login_has_expired_the_password_is_asked_again(world, counter):
    assert is_logged_in(counter)

    Session.objects.update(expire_date=datetime.datetime.now(datetime.UTC) - MINUTE)

    assert not is_logged_in(counter)


def test_a_login_that_has_not_yet_expired_still_works(world, counter):
    Session.objects.update(expire_date=datetime.datetime.now(datetime.UTC) + 29 * DAY)

    assert is_logged_in(counter)
