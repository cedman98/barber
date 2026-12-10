"""Spec section 3, last point: after Verification the device is a Verified Device for 90 days, and
a returning Client on it skips Verification. The device token is stored only as a hash."""

import datetime

from barber.clients.tests.support import DAY, MINUTE, NOW, PHONE, cl, make_client, verification
from barber.clients.tests.support import retention as retention_module

NINETY_DAYS = 90 * DAY


def test_a_device_token_gives_back_the_client_who_was_verified_on_it(shop):
    client = make_client(shop.shop)

    token = verification.remember_device(client, now=NOW)

    assert verification.client_for_device(token, now=NOW + MINUTE) == client


def test_a_device_token_is_a_long_unguessable_string_and_each_one_is_new(shop):
    client = make_client(shop.shop)

    first = verification.remember_device(client, now=NOW)
    second = verification.remember_device(client, now=NOW)

    assert isinstance(first, str)
    assert len(first) >= 20
    assert first != second


def test_a_device_is_still_verified_one_minute_before_90_days(shop):
    client = make_client(shop.shop)
    token = verification.remember_device(client, now=NOW)

    assert verification.client_for_device(token, now=NOW + NINETY_DAYS - MINUTE) == client


def test_a_device_is_still_verified_one_second_before_90_days(shop):
    client = make_client(shop.shop)
    token = verification.remember_device(client, now=NOW)

    soon = NOW + NINETY_DAYS - datetime.timedelta(seconds=1)
    assert verification.client_for_device(token, now=soon) == client


def test_a_device_is_no_longer_verified_at_exactly_90_days(shop):
    client = make_client(shop.shop)
    token = verification.remember_device(client, now=NOW)

    assert verification.client_for_device(token, now=NOW + NINETY_DAYS) is None


def test_a_device_is_no_longer_verified_after_a_year(shop):
    client = make_client(shop.shop)
    token = verification.remember_device(client, now=NOW)

    assert verification.client_for_device(token, now=NOW + 365 * DAY) is None


def test_using_a_device_does_not_extend_its_90_days(shop):
    client = make_client(shop.shop)
    token = verification.remember_device(client, now=NOW)
    verification.client_for_device(token, now=NOW + 60 * DAY)

    assert verification.client_for_device(token, now=NOW + NINETY_DAYS + MINUTE) is None


def test_a_token_nobody_issued_is_not_a_verified_device(shop):
    assert verification.client_for_device("made-up-token-value", now=NOW) is None
    assert verification.client_for_device("", now=NOW) is None


def test_two_devices_of_one_client_are_independent(shop):
    client = make_client(shop.shop)
    phone = verification.remember_device(client, now=NOW)
    tablet = verification.remember_device(client, now=NOW + 30 * DAY)

    later = NOW + 100 * DAY
    assert verification.client_for_device(phone, now=later) is None
    assert verification.client_for_device(tablet, now=later) == client


def test_each_device_belongs_to_its_own_client(shop):
    kai = make_client(shop.shop, name="Kai", phone=PHONE)
    mo = make_client(shop.shop, name="Mo", phone="+4915187654321")
    kais_device = verification.remember_device(kai, now=NOW)
    mos_device = verification.remember_device(mo, now=NOW)

    assert verification.client_for_device(kais_device, now=NOW) == kai
    assert verification.client_for_device(mos_device, now=NOW) == mo


def test_passing_verification_and_remembering_the_device_lets_the_client_back_in(shop):
    from barber.clients.tests.support import code_in, messages, start_verification

    started = start_verification()
    client = verification.check_code(
        started, code_in(messages(shop.shop, "VERIFICATION")[-1]), now=NOW + MINUTE
    )

    token = verification.remember_device(client, now=NOW + MINUTE)

    assert verification.client_for_device(token, now=NOW + 89 * DAY) == client
    assert isinstance(client, cl.Client)


def test_a_deleted_client_leaves_no_verified_device(shop):
    client = make_client(shop.shop)
    token = verification.remember_device(client, now=NOW)

    retention_module.delete_client(client)

    assert verification.client_for_device(token, now=NOW + MINUTE) is None
