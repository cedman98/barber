"""Spec section 7: deleting Client data.

A Client with no Appointment in the last 24 months, and created more than 24 months ago, is
deleted with their Client Notes and Verified Devices; their Appointments stay, without the
Client. A Shop can also ask for one Client to be deleted at any time.

Now is Monday 2027-03-01 08:00 Berlin, so the 24-month line is 2025-03-01 08:00 (exactly 730
days earlier, with no leap day between).
"""

import datetime

import pytest
from django.core.management import call_command

from barber.booking.tests.factories import make_appointment
from barber.clients.tests.support import (
    DAY,
    MINUTE,
    NOW,
    PHONE,
    age_message,
    appointment_of,
    at,
    attach,
    booking,
    cl,
    clients_of,
    local,
    make_client,
    messages,
    on,
    retention,
    set_status,
    verification,
)
from barber.tenancy.context import CrossShopAccess, shop_context

LINE = local(datetime.date(2025, 3, 1), "08:00")  # 24 months before NOW
LONG_AGO = LINE - 180 * DAY


def exists(client):
    return any(c.pk == client.pk for c in clients_of(client.shop))


def old_client(shop, **kwargs):
    kwargs.setdefault("created_at", LONG_AGO)
    return make_client(shop.shop, **kwargs)


# --- Who is purged ------------------------------------------------------------------------------


def test_a_client_without_appointments_created_over_24_months_ago_is_deleted(shop):
    client = old_client(shop, created_at=LINE - MINUTE)

    deleted = retention.purge(now=NOW)

    assert deleted == 1
    assert not exists(client)


def test_a_client_created_exactly_24_months_ago_is_kept(shop):
    client = old_client(shop, created_at=LINE)

    assert retention.purge(now=NOW) == 0
    assert exists(client)


def test_a_client_created_one_minute_less_than_24_months_ago_is_kept(shop):
    client = old_client(shop, created_at=LINE + MINUTE)

    assert retention.purge(now=NOW) == 0
    assert exists(client)


def test_a_client_who_never_booked_but_is_new_is_kept(shop):
    client = old_client(shop, created_at=NOW - 30 * DAY)

    retention.purge(now=NOW)

    assert exists(client)


def test_an_old_client_with_an_appointment_23_months_ago_is_kept(shop):
    client = old_client(shop)
    appointment_of(shop, client, start=local(datetime.date(2025, 4, 1), "10:00"))

    assert retention.purge(now=NOW) == 0
    assert exists(client)


def test_an_old_client_with_an_appointment_one_minute_inside_the_24_months_is_kept(shop):
    client = old_client(shop)
    appointment_of(shop, client, start=LINE + MINUTE)

    retention.purge(now=NOW)

    assert exists(client)


def test_an_old_client_whose_last_appointment_was_a_minute_before_24_months_is_deleted(shop):
    client = old_client(shop)
    appointment_of(shop, client, start=LINE - MINUTE)

    assert retention.purge(now=NOW) == 1
    assert not exists(client)


def test_only_the_most_recent_appointment_decides(shop):
    client = old_client(shop)
    appointment_of(shop, client, start=LONG_AGO)
    appointment_of(shop, client, start=NOW - 10 * DAY)

    retention.purge(now=NOW)

    assert exists(client)


@pytest.mark.parametrize("outcome", ["CANCELLED", "COMPLETED", "NO_SHOW"])
def test_an_appointment_of_any_outcome_counts_as_recent_contact(shop, outcome):
    client = old_client(shop)
    appointment = appointment_of(shop, client, start=NOW - 100 * DAY)
    set_status(appointment, outcome)

    retention.purge(now=NOW)

    assert exists(client)


def test_a_staff_entry_counts_as_an_appointment_too(shop):
    client = old_client(shop)
    attach(
        make_appointment(shop.ali, shop.skin_fade, NOW - 5 * DAY, source="STAFF"),
        client,
    )

    retention.purge(now=NOW)

    assert exists(client)


def test_purging_removes_only_the_clients_that_qualify(shop):
    stale = old_client(shop, name="Stale", phone=PHONE)
    recent = old_client(shop, name="Recent", phone="+4915187654321")
    appointment_of(shop, recent, start=NOW - 40 * DAY)
    newcomer = make_client(shop.shop, name="New", phone="+4915100000001", created_at=NOW)

    assert retention.purge(now=NOW) == 1

    assert [c.pk for c in clients_of(shop.shop)] == [recent.pk, newcomer.pk]
    assert not exists(stale)


def test_purging_twice_deletes_nothing_the_second_time(shop):
    old_client(shop)

    assert retention.purge(now=NOW) == 1
    assert retention.purge(now=NOW) == 0


# --- What goes and what stays -------------------------------------------------------------------


def test_a_purged_client_takes_their_notes_and_verified_devices_with_them(shop):
    client = old_client(shop)
    cl.ClientNote.objects.create(client=client, text="Prefers scissors.")
    token = verification.remember_device(client, now=LONG_AGO)

    retention.purge(now=NOW)

    assert cl.ClientNote.objects.count() == 0
    assert verification.client_for_device(token, now=LONG_AGO + MINUTE) is None


def test_a_purged_clients_old_appointments_stay_without_the_client(shop):
    client = old_client(shop)
    appointment = appointment_of(shop, client, start=LINE - 30 * DAY)

    retention.purge(now=NOW)

    appointment.refresh_from_db()
    assert appointment.client is None
    assert appointment.starts_at == LINE - 30 * DAY
    assert appointment.status == booking.Appointment.Status.BOOKED


def test_purging_leaves_other_clients_notes_alone(shop):
    stale = old_client(shop, phone=PHONE)
    keeper = old_client(shop, phone="+4915187654321")
    appointment_of(shop, keeper, start=NOW - 5 * DAY)
    cl.ClientNote.objects.create(client=stale, text="Gone.")
    note = cl.ClientNote.objects.create(client=keeper, text="Stays.")

    retention.purge(now=NOW)

    assert list(cl.ClientNote.objects.all()) == [note]


# --- A Shop asks for one Client to be deleted ---------------------------------------------------


def test_a_shop_can_have_one_client_deleted_at_any_time(shop):
    client = make_client(shop.shop, created_at=NOW - DAY)
    other = make_client(shop.shop, phone="+4915187654321")

    retention.delete_client(client)

    assert [c.pk for c in clients_of(shop.shop)] == [other.pk]


def test_deleting_one_client_removes_their_notes_and_devices_but_keeps_their_appointments(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client, start=at("10:00"))
    cl.ClientNote.objects.create(client=client, text="Prefers scissors.")
    token = verification.remember_device(client, now=NOW)

    retention.delete_client(client)

    assert cl.ClientNote.objects.count() == 0
    assert verification.client_for_device(token, now=NOW + MINUTE) is None
    appointment.refresh_from_db()
    assert appointment.client is None


def test_deleting_a_client_with_an_upcoming_appointment_is_allowed_when_the_shop_asks(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client, start=at("10:00"))

    retention.delete_client(client)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED


def test_the_same_phone_at_another_shop_is_not_deleted_with_it(shop, other_shop):
    mine = make_client(shop.shop, phone=PHONE)
    theirs = make_client(other_shop.shop, phone=PHONE)

    retention.delete_client(mine)

    assert [c.pk for c in clients_of(other_shop.shop)] == [theirs.pk]


def test_a_shop_cannot_delete_another_shops_client(shop, other_shop):
    theirs = make_client(other_shop.shop)

    with pytest.raises(CrossShopAccess):
        retention.delete_client(theirs)

    assert exists(theirs)


# --- The daily run for every Shop ---------------------------------------------------------------


def test_the_purge_command_runs_for_every_shop_with_no_current_shop(shop, other_shop):
    """The command runs on the real clock, so the Clients are created years before today."""
    today = datetime.datetime.now(datetime.UTC)
    long_ago = today - 5 * 365 * DAY
    stale_in_a = make_client(shop.shop, phone=PHONE, created_at=long_ago)
    stale_in_b = make_client(other_shop.shop, phone=PHONE, created_at=long_ago)
    fresh_in_a = make_client(shop.shop, phone="+4915187654321", created_at=today)

    with shop_context(None):
        call_command("purge_clients")

    assert not exists(stale_in_a)
    assert not exists(stale_in_b)
    assert exists(fresh_in_a)


# --- Deleting a Client deletes their Messages ---------------------------------------------------

NINETY_DAYS = 90 * DAY


def message_about(shop, client, *, start=None):
    """A Confirmation to the Client (for an Appointment of theirs), made to look a day old."""
    appointment = appointment_of(shop, client, start=start)
    message = on.on_booked(appointment, now=NOW)
    assert message is not None
    age_message(message, NOW - DAY)
    return message


def stored(shop):
    return messages(shop.shop)


def test_deleting_a_client_deletes_their_messages(shop):
    client = make_client(shop.shop)
    message_about(shop, client)

    retention.delete_client(client)

    assert stored(shop) == []


def test_deleting_a_client_deletes_all_kinds_of_their_messages(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client)
    for send in (on.on_booked, on.on_rescheduled, on.on_cancelled):
        age_message(send(appointment, now=NOW), NOW - DAY)
    assert len(stored(shop)) == 3

    retention.delete_client(client)

    assert stored(shop) == []


def test_deleting_a_client_leaves_the_messages_of_other_clients(shop):
    gone = make_client(shop.shop, phone=PHONE)
    kept = make_client(shop.shop, phone="+4915187654321")
    message_about(shop, gone, start=at("10:00"))
    kept_message = message_about(shop, kept, start=at("11:00"))

    retention.delete_client(gone)

    assert [m.pk for m in stored(shop)] == [kept_message.pk]


def test_deleting_a_client_leaves_the_messages_of_the_same_phone_at_another_shop(shop, other_shop):
    mine = make_client(shop.shop, phone=PHONE)
    theirs = make_client(other_shop.shop, phone=PHONE)
    message_about(shop, mine)
    with shop_context(other_shop.shop):
        their_message = on.on_booked(appointment_of(other_shop, theirs), now=NOW)

    retention.delete_client(mine)

    assert [m.pk for m in messages(other_shop.shop)] == [their_message.pk]


def test_deleting_a_client_keeps_their_appointments_though_their_messages_go(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client)
    age_message(on.on_booked(appointment, now=NOW), NOW - DAY)

    retention.delete_client(client)

    appointment.refresh_from_db()
    assert appointment.status == booking.Appointment.Status.BOOKED
    assert appointment.client is None


def test_purging_a_stale_client_deletes_their_messages_too(shop):
    client = old_client(shop)
    message_about(shop, client, start=LINE - 30 * DAY)

    assert retention.purge(now=NOW) == 1

    assert stored(shop) == []


def test_purging_leaves_the_messages_of_a_client_who_is_kept(shop):
    client = old_client(shop)
    message = message_about(shop, client, start=NOW - 5 * DAY)

    retention.purge(now=NOW)

    assert [m.pk for m in stored(shop)] == [message.pk]


# --- Every Message is deleted 90 days after it was created --------------------------------------


def old_verification_message(shop, created_at):
    """A Verification Message (it has no Client) that looks as if made at ``created_at``."""
    from barber.clients.tests.support import start_verification

    start_verification(now=NOW)
    message = messages(shop.shop)[-1]
    age_message(message, created_at)
    return message


def test_a_message_older_than_90_days_is_deleted_by_the_purge(shop):
    old_verification_message(shop, NOW - NINETY_DAYS - MINUTE)

    retention.purge(now=NOW)

    assert stored(shop) == []


def test_a_message_not_yet_90_days_old_is_kept_by_the_purge(shop):
    message = old_verification_message(shop, NOW - NINETY_DAYS + MINUTE)

    retention.purge(now=NOW)

    assert [m.pk for m in stored(shop)] == [message.pk]


def test_a_message_deleted_after_90_days_does_not_depend_on_whom_it_was_for(shop):
    """A Message to a Client who is still around goes after 90 days too."""
    client = make_client(shop.shop, created_at=NOW - DAY)
    message = message_about(shop, client)
    age_message(message, NOW - NINETY_DAYS - MINUTE)

    retention.purge(now=NOW)

    assert stored(shop) == []
    assert exists(client)


def test_the_purge_deletes_only_the_old_messages(shop):
    old = old_verification_message(shop, NOW - 200 * DAY)
    client = make_client(shop.shop)
    recent = message_about(shop, client)

    retention.purge(now=NOW)

    assert [m.pk for m in stored(shop)] == [recent.pk]
    assert old.pk not in [m.pk for m in stored(shop)]


def test_old_messages_do_not_count_as_purged_clients(shop):
    old_verification_message(shop, NOW - 200 * DAY)

    assert retention.purge(now=NOW) == 0


def test_the_purge_leaves_the_old_messages_of_another_shop_to_that_shops_own_run(shop, other_shop):
    """``purge`` works on the current Shop only; the command runs it for every Shop."""
    with shop_context(other_shop.shop):
        theirs = old_verification_message(other_shop, NOW - 200 * DAY)

    retention.purge(now=NOW)

    assert [m.pk for m in messages(other_shop.shop)] == [theirs.pk]


def test_the_purge_command_deletes_old_messages_in_every_shop(shop, other_shop):
    today = datetime.datetime.now(datetime.UTC)
    old_verification_message(shop, today - NINETY_DAYS - DAY)
    kept_in_a = old_verification_message(shop, today - NINETY_DAYS + DAY)
    with shop_context(other_shop.shop):
        old_verification_message(other_shop, today - NINETY_DAYS - DAY)

    with shop_context(None):
        call_command("purge_clients")

    assert [m.pk for m in messages(shop.shop)] == [kept_in_a.pk]
    assert messages(other_shop.shop) == []
