"""Spec section 1: a Client belongs to one Shop, has a name, a phone in international format and
an optional email, and chooses SMS or email. Nothing else is collected (GDPR)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from barber.clients.tests.support import PHONE, cl, clients_of, make_client, phones
from barber.tenancy.context import shop_context

# --- Phone numbers: international format, German by default -------------------------------------


@pytest.mark.parametrize(
    "written",
    [
        "+4915112345678",
        "+49 151 12345678",
        "0151 12345678",
        "0151/12345678",
        "(0151) 123-456-78",
        "0049 151 12345678",
        "  0151 12345678  ",
    ],
)
def test_a_german_mobile_number_is_stored_in_international_format_however_it_is_written(written):
    assert phones.normalise(written) == "+4915112345678"


def test_a_number_with_another_country_code_keeps_its_country():
    assert phones.normalise("+44 20 7946 0958") == "+442079460958"


@pytest.mark.parametrize("junk", ["", "   ", "abc", "12", "+49", "0151", "++49151", "not a phone"])
def test_something_that_is_not_a_phone_number_is_refused(junk):
    with pytest.raises(phones.InvalidPhone):
        phones.normalise(junk)


# --- The Client ---------------------------------------------------------------------------------


def test_a_client_has_exactly_the_data_the_spec_allows_and_nothing_else(shop):
    fields = {f.name for f in cl.Client._meta.get_fields() if f.concrete}

    assert fields == {
        "id",
        "shop",
        "name",
        "phone",
        "email",
        "channel",
        "language",
        "created_at",
        "phone_verified",  # whether an SMS code ever proved the phone (spec section 3)
    }


def test_a_client_belongs_to_the_current_shop(shop):
    client = make_client(shop.shop)

    assert client.shop == shop.shop


def test_the_same_phone_at_the_same_shop_cannot_be_two_clients(shop):
    make_client(shop.shop, name="Kai")

    with pytest.raises(IntegrityError), transaction.atomic():
        make_client(shop.shop, name="Kai again")

    assert len(clients_of(shop.shop)) == 1


def test_the_same_phone_at_two_shops_is_two_unrelated_clients(shop, other_shop):
    mine = make_client(shop.shop, name="Kai")
    theirs = make_client(other_shop.shop, name="Kai")

    assert mine.pk != theirs.pk
    assert (mine.shop, theirs.shop) == (shop.shop, other_shop.shop)
    assert [c.pk for c in clients_of(shop.shop)] == [mine.pk]
    assert [c.pk for c in clients_of(other_shop.shop)] == [theirs.pk]


def test_two_different_phones_at_one_shop_are_two_clients(shop):
    make_client(shop.shop, phone=PHONE)
    make_client(shop.shop, phone="+4915187654321")

    assert len(clients_of(shop.shop)) == 2


def test_a_client_who_chooses_email_must_give_an_email_address(shop):
    client = cl.Client(
        shop=shop.shop,
        name="Kai",
        phone=PHONE,
        email="",
        channel=cl.Client.Channel.EMAIL,
        language="de",
    )

    with pytest.raises(ValidationError) as refusal:
        client.full_clean()

    assert refusal.value.message_dict or refusal.value.error_list


def test_a_client_who_chooses_email_and_gives_one_is_valid(shop):
    client = cl.Client(
        shop=shop.shop,
        name="Kai",
        phone=PHONE,
        email="kai@example.org",
        channel=cl.Client.Channel.EMAIL,
        language="en",
    )

    client.full_clean()


def test_a_client_who_chooses_sms_needs_no_email_address(shop):
    client = cl.Client(
        shop=shop.shop,
        name="Kai",
        phone=PHONE,
        email="",
        channel=cl.Client.Channel.SMS,
        language="de",
    )

    client.full_clean()


def test_a_client_must_have_a_name_and_a_phone(shop):
    with shop_context(shop.shop):
        nameless = cl.Client(shop=shop.shop, name="", phone=PHONE, language="de")
        phoneless = cl.Client(shop=shop.shop, name="Kai", phone="", language="de")

        with pytest.raises(ValidationError):
            nameless.full_clean()
        with pytest.raises(ValidationError):
            phoneless.full_clean()


def test_a_client_speaks_german_or_english(shop):
    with shop_context(shop.shop):
        client = cl.Client(shop=shop.shop, name="Kai", phone=PHONE, language="fr")

        with pytest.raises(ValidationError):
            client.full_clean()
