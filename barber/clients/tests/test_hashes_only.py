"""Spec sections 3 and 4: Verification Codes, link tokens, device tokens and Manage Link tokens
are stored only as hashes. The raw value is in the Message that delivers it (it has to be), and
nowhere else in the database.
"""

from barber.clients.tests.support import (
    MINUTE,
    NOW,
    all_database_text,
    appointment_of,
    code_in,
    link_tokens,
    make_client,
    manage_links,
    only_message,
    start_verification,
    verification,
)


def test_a_verification_code_is_not_stored_in_the_clear(shop):
    start_verification()
    code = code_in(only_message(shop.shop, "VERIFICATION"))

    assert f'"{code}"' not in all_database_text()


def test_a_verification_code_is_not_stored_in_the_clear_after_it_was_used_either(shop):
    started = start_verification()
    code = code_in(only_message(shop.shop, "VERIFICATION"))
    verification.check_code(started, code, now=NOW + MINUTE)

    assert f'"{code}"' not in all_database_text()


def test_an_emailed_verification_link_token_is_not_stored_in_the_clear(shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    tokens = link_tokens(only_message(shop.shop, "VERIFICATION"))

    stored = all_database_text()
    assert tokens
    assert not [token for token in tokens if len(token) >= 20 and token in stored]


def test_a_device_token_is_not_stored_in_the_clear(shop):
    client = make_client(shop.shop)

    token = verification.remember_device(client, now=NOW)

    assert token not in all_database_text()


def test_a_manage_link_token_is_not_stored_in_the_clear(shop):
    appointment = appointment_of(shop, make_client(shop.shop))

    token = manage_links.create(appointment, now=NOW)

    assert token not in all_database_text()


def test_the_database_scan_does_see_ordinary_data(shop):
    """A guard for the scan itself: it must find a value that really is stored."""
    make_client(shop.shop, name="Findable Name")

    assert "Findable Name" in all_database_text()
