"""Spec section 6: staff can add, edit and delete Client Notes. They are internal: never shown to
the Client, so never in a Message."""

import time

import pytest

from barber.clients.tests.support import NOW, at, av, cl, make_client, messages
from barber.tenancy.context import CrossShopAccess, shop_context


def notes_of(client):
    return list(cl.ClientNote.objects.filter(client=client).order_by("pk"))


def test_staff_can_add_a_note_to_a_client(shop):
    client = make_client(shop.shop)

    note = cl.ClientNote.objects.create(client=client, text="Prefers a number 2 on the sides.")

    assert notes_of(client) == [note]
    assert note.shop == shop.shop
    assert note.created_at is not None


def test_a_client_can_have_several_notes(shop):
    client = make_client(shop.shop)
    cl.ClientNote.objects.create(client=client, text="Prefers scissors.")
    cl.ClientNote.objects.create(client=client, text="Allergic to the neck-shave foam.")

    assert len(notes_of(client)) == 2


def test_staff_can_edit_a_note(shop):
    client = make_client(shop.shop)
    note = cl.ClientNote.objects.create(client=client, text="Prefers scissors.")
    created_at = note.created_at
    time.sleep(0.01)

    note.text = "Prefers clippers."
    note.save()

    note.refresh_from_db()
    assert note.text == "Prefers clippers."
    assert note.created_at == created_at
    assert note.updated_at > created_at


def test_staff_can_delete_a_note_and_the_others_stay(shop):
    client = make_client(shop.shop)
    gone = cl.ClientNote.objects.create(client=client, text="Out of date.")
    kept = cl.ClientNote.objects.create(client=client, text="Still true.")

    gone.delete()

    assert notes_of(client) == [kept]


def test_deleting_a_client_deletes_their_notes(shop):
    client = make_client(shop.shop)
    cl.ClientNote.objects.create(client=client, text="Prefers scissors.")

    client.delete()

    assert cl.ClientNote.objects.count() == 0


def test_a_note_is_never_part_of_any_message_to_the_client(shop, committed):
    client = make_client(shop.shop)
    secret = "Very particular about the fringe"
    cl.ClientNote.objects.create(client=client, text=secret)

    with committed():
        appointment = av.book_online(shop.skin_fade, at("10:00"), shop.ali, now=NOW, client=client)
    with committed():
        av.reschedule(appointment, at("11:00"), by_staff=False, now=NOW)
    with committed():
        av.cancel(appointment, by_staff=True, now=NOW)

    sent = messages(shop.shop)
    assert len(sent) >= 3
    assert all(secret not in message.body + message.subject for message in sent)


def test_another_shops_notes_are_not_visible(shop, other_shop):
    theirs = make_client(other_shop.shop)
    with shop_context(other_shop.shop):
        cl.ClientNote.objects.create(client=theirs, text="Theirs.")
    mine = make_client(shop.shop)
    cl.ClientNote.objects.create(client=mine, text="Mine.")

    assert [n.text for n in cl.ClientNote.objects.all()] == ["Mine."]


def test_a_note_cannot_be_written_on_another_shops_client(shop, other_shop):
    theirs = make_client(other_shop.shop)

    with pytest.raises(CrossShopAccess):
        cl.ClientNote.objects.create(client=theirs, text="Sneaky.")

    with shop_context(other_shop.shop):
        assert cl.ClientNote.objects.count() == 0
