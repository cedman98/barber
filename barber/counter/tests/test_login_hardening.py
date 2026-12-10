"""Hardening of the Counter Login (docs/specs/counter.md, section 1; ADR-0005, ADR-0009).

- Wrong-password counts are stored in the database, so they survive a restart and are shared by all
  server processes. A restart is simulated by clearing the cache (and a lock held only in the cache
  would be gone).
- The Counter Login password has at least 10 characters and passes Django's password checks. The
  Operator sets it on the Shop page of the admin and gets a form error otherwise.
- Logging in starts a new session; the Counter Screen cannot be framed; its self-refreshing parts
  are never cached and are only for logged-in staff.
"""

import pytest
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.urls import reverse

from barber.counter.models import CounterLogin
from barber.shops.tests.test_shop_admin import domain_formset, shop_form
from barber.tenancy.context import shop_context

from .support import (
    A_HOST,
    PASSWORD,
    get,
    is_logged_in,
    post,
    readable,
    set_counter_password,
    url,
    wrong_passwords,
)

# --- Wrong-password counts survive a restart ------------------------------------------------------


def test_the_lock_after_ten_wrong_passwords_survives_a_restart(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 10)

    cache.clear()  # what a restart or another server process does not remember
    post(web, url("counter:login"), {"password": PASSWORD})

    assert not is_logged_in(web)


def test_wrong_passwords_before_and_after_a_restart_add_up(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 5)
    cache.clear()
    wrong_passwords(web, 5)

    post(web, url("counter:login"), {"password": PASSWORD})

    assert not is_logged_in(web)


def test_nine_wrong_passwords_followed_by_a_restart_still_do_not_lock(world, web, clock):
    set_counter_password(world.shop)
    wrong_passwords(web, 9)
    cache.clear()

    response = post(web, url("counter:login"), {"password": PASSWORD})

    assert response.status_code == 302
    assert is_logged_in(web)


# --- The password an Operator may set -------------------------------------------------------------


def set_in_admin(admin_session, world, raw):
    primary = world.shop.domains.get()
    data = shop_form(world.shop) | domain_formset(existing=[primary]) | {"counter_password": raw}
    return admin_session.post(reverse("admin:shops_shop_change", args=[world.shop.pk]), data)


def stored_login(world):
    with shop_context(world.shop):
        return CounterLogin.objects.first()


def test_an_operator_can_set_a_counter_login_password_of_ten_characters(world, admin_session, web):
    password = "k7#Rq2!vXz"
    assert len(password) == 10

    response = set_in_admin(admin_session, world, password)

    assert response.status_code == 302
    post(web, url("counter:login"), {"password": password})
    assert is_logged_in(web)


def test_a_counter_login_password_of_nine_characters_is_a_form_error(world, admin_session):
    password = "k7#Rq2!vX"
    assert len(password) == 9

    response = set_in_admin(admin_session, world, password)

    assert response.status_code == 200
    assert stored_login(world) is None


def test_a_counter_login_password_that_is_too_common_is_a_form_error(world, admin_session):
    response = set_in_admin(admin_session, world, "password123")

    assert response.status_code == 200
    assert stored_login(world) is None


def test_a_counter_login_password_of_only_digits_is_a_form_error(world, admin_session):
    response = set_in_admin(admin_session, world, "8472915036")

    assert response.status_code == 200
    assert stored_login(world) is None


def test_a_refused_password_leaves_the_old_counter_login_password_working(
    world, admin_session, web
):
    set_counter_password(world.shop)

    set_in_admin(admin_session, world, "short")

    post(web, url("counter:login"), {"password": PASSWORD})
    assert is_logged_in(web)


def test_the_error_page_does_not_repeat_the_refused_password(world, admin_session):
    response = set_in_admin(admin_session, world, "tooshort7")

    assert response.status_code == 200
    assert "tooshort7" not in readable(response)


def test_leaving_the_password_field_empty_keeps_the_counter_login_password(
    world, admin_session, web
):
    set_counter_password(world.shop)

    response = set_in_admin(admin_session, world, "")

    assert response.status_code == 302
    post(web, url("counter:login"), {"password": PASSWORD})
    assert is_logged_in(web)


# --- Session and framing --------------------------------------------------------------------------


def test_logging_in_gives_the_browser_a_new_session_key(world, web):
    set_counter_password(world.shop)
    before_login = web.session
    before_login["anything"] = "set so that the session exists"
    before_login.save()
    key_before = before_login.session_key

    post(web, url("counter:login"), {"password": PASSWORD})

    key_after = web.session.session_key
    assert key_after and key_after != key_before
    assert not Session.objects.filter(session_key=key_before).exists()
    assert is_logged_in(web)


def test_a_session_key_planted_before_login_does_not_open_the_counter_screen(world, web, settings):
    from django.test import Client

    set_counter_password(world.shop)
    victim = web.session
    victim["anything"] = "x"
    victim.save()
    planted_key = victim.session_key
    post(web, url("counter:login"), {"password": PASSWORD})

    attacker = Client()
    attacker.cookies[settings.SESSION_COOKIE_NAME] = planted_key

    assert not is_logged_in(attacker)


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_login_page_cannot_be_shown_in_a_frame(world, web, lang):
    response = get(web, url("counter:login", lang=lang))

    assert response.status_code == 200
    assert response["X-Frame-Options"] == "DENY"


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_today_page_cannot_be_shown_in_a_frame(world, counter, lang):
    response = get(counter, url("counter:today", lang=lang))

    assert response.status_code == 200
    assert response["X-Frame-Options"] == "DENY"


# --- The self-refreshing parts --------------------------------------------------------------------


def htmx_get(browser, path):
    return browser.get(path, HTTP_HOST=A_HOST, REMOTE_ADDR="10.0.0.1", HTTP_HX_REQUEST="true")


@pytest.mark.parametrize("name", ["counter:today_columns", "counter:queue"])
def test_a_logged_out_visitor_asking_for_a_partial_is_sent_to_the_login(world, web, name):
    response = htmx_get(web, url(name))

    assert response.status_code == 302
    assert response["Location"].startswith(url("counter:login"))


@pytest.mark.parametrize("name", ["counter:today_columns", "counter:queue"])
def test_a_partial_is_never_cached_by_the_browser_or_a_proxy(world, counter, name):
    response = htmx_get(counter, url(name))

    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
