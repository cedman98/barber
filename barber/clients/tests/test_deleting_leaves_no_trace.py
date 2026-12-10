"""Spec section 7: deleting a Client, by any route, leaves nothing of their phone or email behind.

A Client's Messages, their pending Verifications and the Verification Messages sent to their phone
or email go with them. The routes: deleting the Client on its own, deleting through a queryset,
``retention.delete_client``, the 24-month purge and the admin. Also: the daily run deletes the
Manage Links of Appointments that have ended or no longer exist.
"""

import datetime

import pytest
from django.core.management import call_command
from django.urls import reverse

from barber.booking.tests.factories import make_appointment
from barber.clients.tests.support import (
    DAY,
    HOUR,
    NOW,
    PHONE,
    all_database_text,
    appointment_of,
    at,
    cl,
    make_client,
    manage_links,
    nm,
    retention,
)
from barber.tenancy.context import shop_context

EMAIL = "kai.kruse@example.org"
PHONE_DIGITS = "15112345678"
BYSTANDER_PHONE = "+4915187654321"
LONG_AGO = NOW - 5 * 365 * DAY


def add_message(shop, kind, to, *, client=None, channel="SMS"):
    with shop_context(shop):
        return nm.Message.objects.create(
            client=client,
            channel=cl.Client.Channel[channel],
            to=to,
            kind=nm.Message.Kind[kind],
            language="de",
            body="Hallo",
            status=nm.Message.Status.SENT,
        )


def add_verification(shop, phone, email="", *, spent=False):
    with shop_context(shop):
        return cl.Verification.objects.create(
            name="Kai Kruse",
            phone=phone,
            email=email,
            channel=cl.Client.Channel.EMAIL if email else cl.Client.Channel.SMS,
            language="de",
            secret_hash="0" * 64,
            created_at=NOW,
            expires_at=NOW + 10 * HOUR,
            spent=spent,
        )


def leave_traces(shop, **client_kwargs):
    """A Client with Messages, pending and used Verifications, and Verification Messages sent to
    their phone and email before they were a Client (so not linked to them)."""
    client = make_client(shop, phone=PHONE, email=EMAIL, channel="EMAIL", **client_kwargs)
    add_message(shop, "CONFIRMATION", EMAIL, client=client, channel="EMAIL")
    add_message(shop, "REMINDER", PHONE, client=client)
    add_message(shop, "VERIFICATION", PHONE)
    add_message(shop, "VERIFICATION", EMAIL, channel="EMAIL")
    add_verification(shop, PHONE, spent=True)
    add_verification(shop, PHONE, EMAIL)
    return client


def add_bystander(shop):
    """Someone else at the same Shop, who must be left alone."""
    other = make_client(shop, name="Lena Lang", phone=BYSTANDER_PHONE)
    add_message(shop, "CONFIRMATION", BYSTANDER_PHONE, client=other)
    add_message(shop, "VERIFICATION", BYSTANDER_PHONE)
    add_verification(shop, BYSTANDER_PHONE)
    return other


def rows_left(shop):
    with shop_context(shop):
        return (
            list(nm.Message.objects.values_list("to", flat=True)),
            list(cl.Verification.objects.values_list("phone", flat=True)),
            list(cl.Client.objects.values_list("phone", flat=True)),
        )


def assert_nothing_of_the_client_remains(shop):
    sent_to, verified_phones, client_phones = rows_left(shop)
    assert PHONE not in sent_to
    assert EMAIL not in sent_to
    assert PHONE not in verified_phones
    assert PHONE not in client_phones
    everything = all_database_text(excluding=())
    assert PHONE_DIGITS not in everything
    assert EMAIL not in everything


def assert_the_bystander_is_untouched(shop):
    sent_to, verified_phones, client_phones = rows_left(shop)
    assert sent_to.count(BYSTANDER_PHONE) == 2
    assert verified_phones == [BYSTANDER_PHONE]
    assert client_phones == [BYSTANDER_PHONE]


# --- Every route removes every trace -------------------------------------------------------------


def delete_the_instance(client):
    client.delete()


def delete_through_a_queryset(client):
    cl.Client.objects.filter(pk=client.pk).delete()


def delete_through_the_retention_function(client):
    retention.delete_client(client)


def delete_through_the_purge(client):
    with shop_context(client.shop):
        cl.Client.objects.filter(pk=client.pk).update(created_at=LONG_AGO)
    assert retention.purge(now=NOW) == 1


ROUTES = [
    delete_the_instance,
    delete_through_a_queryset,
    delete_through_the_retention_function,
    delete_through_the_purge,
]


@pytest.mark.parametrize("route", ROUTES, ids=lambda route: route.__name__)
def test_deleting_a_client_deletes_their_messages_and_verifications_by_every_route(shop, route):
    client = leave_traces(shop.shop)
    add_bystander(shop.shop)

    route(client)

    assert_nothing_of_the_client_remains(shop.shop)
    assert_the_bystander_is_untouched(shop.shop)


def test_deleting_several_clients_in_one_queryset_deletes_the_traces_of_each(shop):
    leave_traces(shop.shop)
    second = make_client(shop.shop, name="Lena Lang", phone=BYSTANDER_PHONE)
    add_message(shop.shop, "CONFIRMATION", BYSTANDER_PHONE, client=second)
    add_verification(shop.shop, BYSTANDER_PHONE)

    cl.Client.objects.all().delete()

    assert rows_left(shop.shop) == ([], [], [])


def test_a_verification_message_sent_to_the_phone_goes_even_though_no_client_was_linked(shop):
    client = make_client(shop.shop, phone=PHONE)
    unlinked = add_message(shop.shop, "VERIFICATION", PHONE)

    client.delete()

    assert not nm.Message.objects.filter(pk=unlinked.pk).exists()


def test_deleting_a_client_keeps_their_appointments_without_the_client(shop):
    client = leave_traces(shop.shop)
    appointment = appointment_of(shop, client)

    client.delete()

    appointment.refresh_from_db()
    assert appointment.client_id is None


def test_the_same_phone_at_another_shop_keeps_its_messages_and_verifications(shop, other_shop):
    mine = leave_traces(shop.shop)
    theirs = leave_traces(other_shop.shop)

    mine.delete()

    with shop_context(other_shop.shop):
        assert cl.Client.objects.filter(pk=theirs.pk).exists()
        assert nm.Message.objects.filter(to=PHONE).count() == 2
        assert nm.Message.objects.filter(to=EMAIL).count() == 2
        assert cl.Verification.objects.filter(phone=PHONE).count() == 2


def test_deleting_a_client_in_the_admin_deletes_their_messages_and_verifications(
    admin_session, shop_a
):
    client = leave_traces(shop_a)
    add_bystander(shop_a)
    admin_session.select(shop_a)

    response = admin_session.post(
        reverse("admin:clients_client_delete", args=[client.pk]), {"post": "yes"}
    )

    assert response.status_code == 302
    assert_nothing_of_the_client_remains(shop_a)
    assert_the_bystander_is_untouched(shop_a)


def test_the_admin_delete_action_on_the_list_deletes_their_messages_and_verifications(
    admin_session, shop_a
):
    client = leave_traces(shop_a)
    admin_session.select(shop_a)

    response = admin_session.post(
        reverse("admin:clients_client_changelist"),
        {"action": "delete_selected", "_selected_action": [client.pk], "post": "yes"},
    )

    assert response.status_code == 302
    assert_nothing_of_the_client_remains(shop_a)


# --- The daily run deletes the Manage Links of Appointments that are over or gone ----------------


def links_left(shop):
    with shop_context(shop):
        return cl.ManageLink.objects.count()


def test_purge_deletes_the_manage_links_of_appointments_that_have_ended(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client, start=at("10:00"))
    token = manage_links.create(appointment, now=NOW)
    after_the_end = appointment.ends_at + HOUR

    retention.purge(now=after_the_end)

    assert links_left(shop.shop) == 0
    assert manage_links.appointment_for(token, now=NOW) is None


def test_purge_keeps_the_manage_link_of_an_appointment_that_has_not_ended(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client, start=at("10:00"))
    token = manage_links.create(appointment, now=NOW)

    retention.purge(now=appointment.ends_at - datetime.timedelta(minutes=1))

    assert links_left(shop.shop) == 1
    assert manage_links.appointment_for(token, now=NOW) is not None


def test_purge_deletes_the_manage_link_of_an_appointment_that_ended_exactly_now(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client, start=at("10:00"))
    manage_links.create(appointment, now=NOW)

    retention.purge(now=appointment.ends_at)

    assert links_left(shop.shop) == 0


def test_purge_deletes_the_manage_link_of_an_appointment_that_no_longer_exists(shop):
    client = make_client(shop.shop)
    appointment = appointment_of(shop, client, start=at("10:00"))
    manage_links.create(appointment, now=NOW)
    appointment.delete()

    retention.purge(now=NOW)

    assert links_left(shop.shop) == 0


def test_purge_deletes_only_the_manage_links_that_are_over(shop):
    over = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    coming = make_appointment(shop.ali, shop.skin_fade, at("10:00") + 7 * DAY)
    manage_links.create(over, now=NOW)
    kept = manage_links.create(coming, now=NOW)

    retention.purge(now=over.ends_at + HOUR)

    assert links_left(shop.shop) == 1
    assert manage_links.appointment_for(kept, now=NOW) is not None


def test_the_purge_command_deletes_ended_manage_links_in_every_shop(shop, other_shop):
    """The command runs on the real clock, so the Appointments are a few days in the past."""
    started = datetime.datetime.now(datetime.UTC) - 3 * DAY
    mine = make_appointment(shop.ali, shop.skin_fade, started)
    theirs = make_appointment(other_shop.ali, other_shop.skin_fade, started)
    manage_links.create(mine, now=started - DAY)
    with shop_context(other_shop.shop):
        manage_links.create(theirs, now=started - DAY)

    with shop_context(None):
        call_command("purge_clients")

    assert links_left(shop.shop) == 0
    assert links_left(other_shop.shop) == 0
