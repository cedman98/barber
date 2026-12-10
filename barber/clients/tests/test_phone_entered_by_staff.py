"""Spec section 7: phones entered by staff (admin, Staff Entry) are normalised the same way as
phones given online (section 1: E.164, numbers without a country code are read as German), so one
person is never two Clients.
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from barber.clients.tests.support import PHONE, PHONE_LOCAL, cl, clients_of, make_client
from barber.tenancy.context import shop_context


def new_client(shop, phone, **kwargs):
    return cl.Client(
        shop=shop.shop, name="Kai Kruse", phone=phone, channel=cl.Client.Channel.SMS, **kwargs
    )


# --- full_clean ---------------------------------------------------------------------------------


def test_a_phone_written_the_german_way_is_stored_in_international_format_by_full_clean(shop):
    client = new_client(shop, PHONE_LOCAL)

    client.full_clean()
    client.save()

    assert client.phone == PHONE
    assert [c.phone for c in clients_of(shop.shop)] == [PHONE]


@pytest.mark.parametrize("written", ["0151/12345678", "+49 151 12345678", "0049 151 12345678"])
def test_every_way_of_writing_the_same_phone_gives_the_same_stored_phone(shop, written):
    client = new_client(shop, written)

    client.full_clean()

    assert client.phone == PHONE


def test_a_phone_with_another_country_code_keeps_its_country_through_full_clean(shop):
    client = new_client(shop, "+44 20 7946 0958")

    client.full_clean()

    assert client.phone == "+442079460958"


def test_something_that_is_not_a_phone_is_refused_by_full_clean(shop):
    with pytest.raises(ValidationError) as refused:
        new_client(shop, "not a phone").full_clean()

    assert "phone" in refused.value.message_dict


def test_a_staff_entered_phone_that_is_already_a_client_is_refused_not_duplicated(shop):
    make_client(shop.shop, phone=PHONE)

    with pytest.raises(ValidationError):
        new_client(shop, PHONE_LOCAL).full_clean()

    assert len(clients_of(shop.shop)) == 1


def test_the_same_phone_written_the_german_way_may_exist_at_another_shop(shop, other_shop):
    make_client(other_shop.shop, phone=PHONE)

    client = new_client(shop, PHONE_LOCAL)
    client.full_clean()
    client.save()

    assert client.phone == PHONE


def test_changing_a_clients_phone_to_the_german_way_is_normalised_too(shop):
    client = make_client(shop.shop, phone="+4915187654321")

    client.phone = PHONE_LOCAL
    client.full_clean()

    assert client.phone == PHONE


# --- The admin form -----------------------------------------------------------------------------


def add_client_form(phone):
    return {
        "name": "Kai Kruse",
        "phone": phone,
        "email": "",
        "channel": "sms",
        "language": "de",
        "notes-TOTAL_FORMS": "0",
        "notes-INITIAL_FORMS": "0",
        "notes-MIN_NUM_FORMS": "0",
        "notes-MAX_NUM_FORMS": "1000",
    }


def test_a_client_added_in_the_admin_with_a_german_phone_is_stored_in_international_format(
    admin_session, shop_a
):
    admin_session.select(shop_a)

    response = admin_session.post(reverse("admin:clients_client_add"), add_client_form(PHONE_LOCAL))

    assert response.status_code == 302
    with shop_context(shop_a):
        assert [c.phone for c in cl.Client.objects.all()] == [PHONE]


def test_a_client_added_in_the_admin_with_a_phone_that_exists_is_refused(admin_session, shop_a):
    with shop_context(shop_a):
        cl.Client.objects.create(name="Kai Kruse", phone=PHONE)
    admin_session.select(shop_a)

    response = admin_session.post(reverse("admin:clients_client_add"), add_client_form(PHONE_LOCAL))

    assert response.status_code == 200  # the form is shown again, with an error
    with shop_context(shop_a):
        assert cl.Client.objects.count() == 1


def test_a_client_added_in_the_admin_with_junk_for_a_phone_is_refused(admin_session, shop_a):
    admin_session.select(shop_a)

    response = admin_session.post(reverse("admin:clients_client_add"), add_client_form("abc"))

    assert response.status_code == 200
    with shop_context(shop_a):
        assert cl.Client.objects.count() == 0
