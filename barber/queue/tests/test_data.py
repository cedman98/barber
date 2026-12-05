"""Spec section 7: Walk-in names are deleted after 30 days. The visit stays as an anonymous record
(Barber, Service, date, outcome) for the Shop's own figures."""

import datetime

import pytest
from django.core.management import call_command
from django.utils import timezone

from barber.queue.tests.support import at, days_ago, make_walk_in, reload, status, wi
from barber.tenancy.context import shop_context

NOW = at("12:00")


def visit(world, name, added_at, state="COMPLETED", **kwargs):
    """A past visit of Ali's, with the given name, added at the given moment."""
    return make_walk_in(
        world.ali, world.skin_fade, name=name, state=state, added_at=added_at, **kwargs
    )


def test_a_name_older_than_thirty_days_is_blanked(shop):
    walk_in = visit(shop, "Jonas", days_ago(NOW, 31))

    wi.anonymise(now=NOW)

    assert reload(walk_in).name == ""


def test_a_name_added_exactly_thirty_days_ago_is_kept(shop):
    walk_in = visit(shop, "Jonas", days_ago(NOW, 30))

    wi.anonymise(now=NOW)

    assert reload(walk_in).name == "Jonas"


def test_a_name_added_one_minute_more_than_thirty_days_ago_is_blanked(shop):
    walk_in = visit(shop, "Jonas", days_ago(NOW, 30, minutes=1))

    wi.anonymise(now=NOW)

    assert reload(walk_in).name == ""


def test_a_name_added_twenty_nine_days_ago_is_kept(shop):
    walk_in = visit(shop, "Jonas", days_ago(NOW, 29))

    wi.anonymise(now=NOW)

    assert reload(walk_in).name == "Jonas"


def test_anonymising_returns_how_many_names_it_blanked(shop):
    for number in range(3):
        visit(shop, f"Old {number}", days_ago(NOW, 40 + number))
    visit(shop, "Recent", days_ago(NOW, 1))

    assert wi.anonymise(now=NOW) == 3


def test_anonymising_with_nothing_old_enough_blanks_nothing_and_returns_zero(shop):
    walk_in = visit(shop, "Recent", days_ago(NOW, 5))

    assert wi.anonymise(now=NOW) == 0
    assert reload(walk_in).name == "Recent"


@pytest.mark.parametrize("state", ["COMPLETED", "LEFT"])
def test_the_visit_stays_as_an_anonymous_record_with_barber_service_date_and_outcome(shop, state):
    added = days_ago(NOW, 45)
    walk_in = make_walk_in(
        shop.ben, shop.skin_fade, name="Jonas", state=state, added_at=added, duration=45
    )

    wi.anonymise(now=NOW)

    kept = reload(walk_in)
    assert kept.name == ""
    assert (kept.barber, kept.service, kept.status) == (shop.ben, shop.skin_fade, status(state))
    assert kept.added_at == added
    assert kept.duration_minutes == 45


def test_old_walk_ins_who_were_never_served_are_anonymised_too(shop):
    walk_in = visit(shop, "Jonas", days_ago(NOW, 60), state="LEFT")

    wi.anonymise(now=NOW)

    assert reload(walk_in).name == ""


def test_anonymising_does_not_change_recent_walk_ins_in_the_queue(shop):
    waiting = make_walk_in(shop.ali, shop.skin_fade, name="Today", added_at=at("11:00"))
    visit(shop, "Old", days_ago(NOW, 40))

    wi.anonymise(now=NOW)

    assert reload(waiting).name == "Today"
    assert [entry.walk_in.name for entry in wi.waiting(now=NOW)] == ["Today"]


# --- The management command, for every Shop -----------------------------------------------------


def days_before_now(days):
    return timezone.now() - datetime.timedelta(days=days)


def test_the_command_anonymises_the_old_names_of_every_shop(shop, other_shop):
    in_a = visit(shop, "Jonas", days_before_now(31))
    in_b = visit(other_shop, "Mehmet", days_before_now(31))

    call_command("anonymise_walk_ins")

    assert reload(in_a).name == ""
    assert reload(in_b).name == ""


def test_the_command_keeps_recent_names_in_every_shop(shop, other_shop):
    recent_a = visit(shop, "Jonas", days_before_now(2))
    recent_b = visit(other_shop, "Mehmet", days_before_now(0))

    call_command("anonymise_walk_ins")

    assert reload(recent_a).name == "Jonas"
    assert reload(recent_b).name == "Mehmet"


def test_anonymising_one_shop_never_touches_another_shops_walk_ins(shop, other_shop):
    in_b = visit(other_shop, "Mehmet", days_before_now(60))

    count = wi.anonymise(now=timezone.now())  # inside Shop A's context, which has none

    assert count == 0
    with shop_context(other_shop.shop):
        assert reload(in_b).name == "Mehmet"
