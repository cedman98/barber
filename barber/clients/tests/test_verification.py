"""Spec section 3: Verification. A 6-digit code by SMS or a link by email, valid for 10 minutes,
5 wrong tries, a new one replaces the old, at most 3 per phone per Shop per hour.

Now is Monday 2027-03-01 08:00 in Berlin. The codes and links are read from the Messages the
test backend recorded, as the Client would read them on their phone.
"""

import datetime

import pytest
from django.core.exceptions import ValidationError

from barber.clients.tests.support import (
    HOUR,
    MINUTE,
    NOW,
    PHONE,
    PHONE_LOCAL,
    cl,
    clients_of,
    code_in,
    make_client,
    messages,
    only_message,
    other_code,
    phones,
    raw_of,
    redeem_link,
    refusals,
    start_verification,
    verification,
)

TEN_MINUTES = datetime.timedelta(minutes=10)


def sms_code(shop):
    return code_in(messages(shop.shop, "VERIFICATION")[-1])


# --- Starting: the code or link goes out --------------------------------------------------------


def test_a_client_who_chose_sms_is_sent_a_six_digit_code_to_their_phone(shop):
    start_verification(channel="SMS")

    message = only_message(shop.shop, "VERIFICATION")
    assert message.channel == cl.Client.Channel.SMS
    assert message.to == PHONE
    assert len(code_in(message)) == 6


def test_a_client_who_chose_email_is_sent_a_link_to_their_email_address(shop):
    start_verification(channel="EMAIL", email="kai@example.org")

    message = only_message(shop.shop, "VERIFICATION")
    assert message.channel == cl.Client.Channel.EMAIL
    assert message.to == "kai@example.org"
    assert "http" in raw_of(message)["body"]  # what the backend sends; the stored one is blanked
    assert message.subject


def test_the_verification_message_is_in_the_language_the_client_used(shop):
    start_verification(language="en")

    assert only_message(shop.shop, "VERIFICATION").language == "en"


def test_starting_a_verification_does_not_yet_create_a_client(shop):
    start_verification()

    assert clients_of(shop.shop) == []


def test_choosing_email_without_giving_an_address_is_refused_and_sends_nothing(shop):
    with pytest.raises((ValueError, ValidationError)):
        start_verification(channel="EMAIL", email="")

    assert messages(shop.shop) == []


def test_a_phone_that_is_not_a_phone_number_is_refused_and_sends_nothing(shop):
    with pytest.raises(phones.InvalidPhone):
        start_verification(phone="not a phone")

    assert messages(shop.shop) == []


# --- Checking a code ----------------------------------------------------------------------------


def test_the_right_link_creates_the_client_with_the_data_they_gave(shop):
    start_verification(
        name="Kai Kruse", phone=PHONE_LOCAL, email="kai@example.org", channel="EMAIL", language="en"
    )

    client = redeem_link(only_message(shop.shop, "VERIFICATION"), now=NOW + MINUTE)

    assert (client.name, client.phone, client.email) == ("Kai Kruse", PHONE, "kai@example.org")
    assert (client.channel, client.language) == (cl.Client.Channel.EMAIL, "en")
    assert client.shop == shop.shop
    assert [c.pk for c in clients_of(shop.shop)] == [client.pk]


def test_the_right_sms_code_creates_the_client_with_a_normalised_phone(shop):
    started = start_verification(phone=PHONE_LOCAL, name="Kai Kruse")

    client = verification.check_code(started, sms_code(shop), now=NOW + MINUTE)

    assert (client.name, client.phone) == ("Kai Kruse", PHONE)
    assert client.channel == cl.Client.Channel.SMS
    assert [c.pk for c in clients_of(shop.shop)] == [client.pk]


def test_a_returning_client_is_found_by_phone_and_their_details_are_updated(shop):
    existing = make_client(
        shop.shop,
        name="Kai",
        phone=PHONE,
        channel="EMAIL",
        email="kai@example.org",
        language="de",
    )
    start_verification(
        name="Kai K.", phone=PHONE_LOCAL, email="kai@example.org", channel="EMAIL", language="en"
    )

    client = redeem_link(only_message(shop.shop, "VERIFICATION"), now=NOW + MINUTE)

    assert client.pk == existing.pk
    existing.refresh_from_db()
    assert (existing.name, existing.email, existing.language) == ("Kai K.", "kai@example.org", "en")
    assert existing.channel == cl.Client.Channel.EMAIL
    assert len(clients_of(shop.shop)) == 1


def test_a_returning_client_can_change_their_email_and_name_with_the_sms_code(shop):
    existing = make_client(
        shop.shop, name="Kai", phone=PHONE, channel="SMS", email="old@example.org"
    )
    started = start_verification(name="Kai K.", email="new@example.org", channel="SMS")

    client = verification.check_code(started, sms_code(shop), now=NOW + MINUTE)

    assert client.pk == existing.pk
    existing.refresh_from_db()
    assert (existing.name, existing.email) == ("Kai K.", "new@example.org")
    assert existing.channel == cl.Client.Channel.SMS


# --- A code is valid for 10 minutes -------------------------------------------------------------


def test_a_code_is_still_valid_at_nine_minutes_fifty_nine(shop):
    started = start_verification()

    client = verification.check_code(
        started, sms_code(shop), now=NOW + TEN_MINUTES - datetime.timedelta(seconds=1)
    )

    assert client is not None


def test_a_code_is_no_longer_valid_at_exactly_ten_minutes(shop):
    started = start_verification()

    with pytest.raises(verification.CodeExpired):
        verification.check_code(started, sms_code(shop), now=NOW + TEN_MINUTES)

    assert clients_of(shop.shop) == []


def test_a_code_checked_an_hour_later_has_expired(shop):
    started = start_verification()

    with pytest.raises(verification.CodeExpired):
        verification.check_code(started, sms_code(shop), now=NOW + HOUR)


def test_an_emailed_link_is_valid_at_nine_minutes_fifty_nine_and_expired_at_ten(shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    message = only_message(shop.shop, "VERIFICATION")

    with pytest.raises(verification.CodeExpired):
        redeem_link(message, now=NOW + TEN_MINUTES)
    assert redeem_link(message, now=NOW + TEN_MINUTES - datetime.timedelta(seconds=1)) is not None


# --- 5 wrong tries ------------------------------------------------------------------------------


def test_a_wrong_code_is_refused_and_creates_no_client(shop):
    started = start_verification()

    with pytest.raises(verification.WrongCode):
        verification.check_code(started, other_code(sms_code(shop)), now=NOW + MINUTE)

    assert clients_of(shop.shop) == []


def test_the_right_code_still_works_after_four_wrong_tries(shop):
    started = start_verification()
    code = sms_code(shop)
    for _ in range(4):
        with pytest.raises(verification.WrongCode):
            verification.check_code(started, other_code(code), now=NOW + MINUTE)

    assert verification.check_code(started, code, now=NOW + MINUTE) is not None


def test_the_fifth_wrong_try_is_still_just_a_wrong_code(shop):
    started = start_verification()
    code = sms_code(shop)
    for _ in range(4):
        with pytest.raises(verification.WrongCode):
            verification.check_code(started, other_code(code), now=NOW + MINUTE)

    with pytest.raises(verification.WrongCode):
        verification.check_code(started, other_code(code), now=NOW + MINUTE)


def test_after_five_wrong_tries_even_the_right_code_is_refused(shop):
    started = start_verification()
    code = sms_code(shop)
    for _ in range(5):
        with pytest.raises(verification.WrongCode):
            verification.check_code(started, other_code(code), now=NOW + MINUTE)

    with pytest.raises(verification.CodeUsedUp):
        verification.check_code(started, code, now=NOW + MINUTE)

    assert clients_of(shop.shop) == []


def test_after_five_wrong_tries_a_new_code_works(shop):
    started = start_verification()
    for _ in range(5):
        with pytest.raises(verification.WrongCode):
            verification.check_code(started, other_code(sms_code(shop)), now=NOW + MINUTE)

    fresh = start_verification(now=NOW + 2 * MINUTE)

    assert verification.check_code(fresh, sms_code(shop), now=NOW + 3 * MINUTE) is not None


def test_a_code_works_only_once(shop):
    started = start_verification()
    code = sms_code(shop)
    verification.check_code(started, code, now=NOW + MINUTE)

    with pytest.raises(verification.CodeUsedUp):
        verification.check_code(started, code, now=NOW + 2 * MINUTE)

    assert len(clients_of(shop.shop)) == 1


def test_an_emailed_link_works_only_once(shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    message = only_message(shop.shop, "VERIFICATION")
    redeem_link(message, now=NOW + MINUTE)

    with pytest.raises(verification.CodeUsedUp):
        redeem_link(message, now=NOW + 2 * MINUTE)


def test_a_link_that_does_not_exist_is_refused(shop):
    with pytest.raises(verification.WrongCode):
        verification.check_link("no-such-token", now=NOW)


# --- A new code replaces the old one ------------------------------------------------------------


def test_a_new_code_makes_the_previous_code_invalid(shop):
    first = start_verification()
    first_code = sms_code(shop)
    second = start_verification(now=NOW + MINUTE)
    second_code = sms_code(shop)

    with pytest.raises((verification.CodeUsedUp, verification.CodeExpired)):
        verification.check_code(first, first_code, now=NOW + 2 * MINUTE)

    assert verification.check_code(second, second_code, now=NOW + 2 * MINUTE) is not None


def test_a_new_link_makes_the_previous_link_invalid(shop):
    start_verification(channel="EMAIL", email="kai@example.org")
    start_verification(channel="EMAIL", email="kai@example.org", now=NOW + MINUTE)
    first, second = messages(shop.shop, "VERIFICATION")

    with pytest.raises((verification.CodeUsedUp, verification.CodeExpired)):
        redeem_link(first, now=NOW + 2 * MINUTE)

    assert redeem_link(second, now=NOW + 2 * MINUTE) is not None


def test_wrong_tries_on_an_old_code_do_not_count_against_the_new_one(shop):
    first = start_verification()
    for _ in range(3):
        with pytest.raises(verification.WrongCode):
            verification.check_code(first, other_code(sms_code(shop)), now=NOW + MINUTE)
    second = start_verification(now=NOW + 2 * MINUTE)
    code = sms_code(shop)
    for _ in range(4):
        with pytest.raises(verification.WrongCode):
            verification.check_code(second, other_code(code), now=NOW + 3 * MINUTE)

    assert verification.check_code(second, code, now=NOW + 3 * MINUTE) is not None


# --- At most 3 codes or links per phone per Shop per hour ---------------------------------------


def test_three_codes_in_an_hour_are_sent(shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    assert len(messages(shop.shop, "VERIFICATION")) == 3


def test_the_fourth_code_in_an_hour_is_refused_and_nothing_is_sent(shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    with pytest.raises(verification.TooManyAttempts):
        start_verification(now=NOW + 3 * MINUTE)

    assert len(messages(shop.shop, "VERIFICATION")) == 3


def test_the_fourth_code_is_still_refused_at_fifty_nine_minutes(shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    with pytest.raises(verification.TooManyAttempts):
        start_verification(now=NOW + 59 * MINUTE)


def test_a_new_code_is_allowed_once_an_hour_has_passed_since_the_first_three(shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    start_verification(now=NOW + HOUR + 3 * MINUTE)

    assert len(messages(shop.shop, "VERIFICATION")) == 4


def test_links_and_codes_count_together_towards_the_limit(shop):
    start_verification(channel="SMS", now=NOW)
    start_verification(channel="EMAIL", email="kai@example.org", now=NOW + MINUTE)
    start_verification(channel="SMS", now=NOW + 2 * MINUTE)

    with pytest.raises(verification.TooManyAttempts):
        start_verification(channel="EMAIL", email="kai@example.org", now=NOW + 3 * MINUTE)


def test_the_same_phone_written_differently_counts_as_one_phone(shop):
    start_verification(phone="0151 12345678", now=NOW)
    start_verification(phone="+49 151 12345678", now=NOW + MINUTE)
    start_verification(phone="0049 151 12345678", now=NOW + 2 * MINUTE)

    with pytest.raises(verification.TooManyAttempts):
        start_verification(phone="+4915112345678", now=NOW + 3 * MINUTE)


def test_another_phone_is_not_held_back_by_the_limit(shop):
    for minute in range(3):
        start_verification(now=NOW + minute * MINUTE)

    start_verification(phone="0151 87654321", now=NOW + 3 * MINUTE)

    assert len(messages(shop.shop, "VERIFICATION")) == 4


def test_a_successful_verification_does_not_reset_the_limit(shop):
    start_verification(now=NOW)
    start_verification(now=NOW + MINUTE)
    third = start_verification(now=NOW + 2 * MINUTE)
    verification.check_code(third, sms_code(shop), now=NOW + 3 * MINUTE)

    with pytest.raises(verification.TooManyAttempts):
        start_verification(now=NOW + 4 * MINUTE)


# --- A link proves the email, not the phone -----------------------------------------------------
# (Decided 9 Dec 2026.) The error raised when an email link is not enough is
# ``verification.SmsRequired``; the brief names it, the spec only says "they need the SMS code".

ATTACKER_EMAIL = "attacker@example.org"


def snapshot(client):
    client.refresh_from_db()
    return (client.name, client.phone, client.email, client.channel, client.language)


def test_someone_with_a_known_phone_and_their_own_email_cannot_verify_by_email(shop):
    victim = make_client(shop.shop, name="Kai Kruse", phone=PHONE, email="kai@example.org")

    with pytest.raises(verification.SmsRequired):
        start_verification(
            name="Mallory", phone=PHONE, email=ATTACKER_EMAIL, channel="EMAIL", language="en"
        )

    assert [c.pk for c in clients_of(shop.shop)] == [victim.pk]


def test_the_refused_email_verification_sends_no_link_to_the_attacker(shop):
    make_client(shop.shop, phone=PHONE, email="kai@example.org")

    with pytest.raises(verification.SmsRequired):
        start_verification(phone=PHONE, email=ATTACKER_EMAIL, channel="EMAIL")

    assert messages(shop.shop) == []


def test_the_victims_record_is_unchanged_after_a_refused_email_verification(shop):
    victim = make_client(
        shop.shop, name="Kai Kruse", phone=PHONE, email="kai@example.org", language="de"
    )
    before = snapshot(victim)

    with pytest.raises(verification.SmsRequired):
        start_verification(
            name="Mallory", phone=PHONE, email=ATTACKER_EMAIL, channel="EMAIL", language="en"
        )

    assert snapshot(victim) == before


def test_a_victim_without_an_email_on_file_is_protected_too(shop):
    victim = make_client(shop.shop, name="Kai Kruse", phone=PHONE, email="", channel="SMS")
    before = snapshot(victim)

    with pytest.raises(verification.SmsRequired):
        start_verification(name="Mallory", phone=PHONE, email=ATTACKER_EMAIL, channel="EMAIL")

    assert snapshot(victim) == before


def test_the_phone_is_recognised_however_the_attacker_writes_it(shop):
    make_client(shop.shop, phone=PHONE, email="kai@example.org")

    with pytest.raises(verification.SmsRequired):
        start_verification(phone=PHONE_LOCAL, email=ATTACKER_EMAIL, channel="EMAIL")


def test_an_existing_client_can_verify_by_email_with_the_email_on_file(shop):
    existing = make_client(shop.shop, phone=PHONE, channel="EMAIL", email="kai@example.org")
    start_verification(phone=PHONE, email="kai@example.org", channel="EMAIL")

    client = redeem_link(only_message(shop.shop, "VERIFICATION"), now=NOW + MINUTE)

    assert client.pk == existing.pk
    assert len(clients_of(shop.shop)) == 1


def test_a_client_with_an_email_on_file_who_chose_sms_may_use_that_email_for_a_link(shop):
    """The email on file proves nothing new about the phone owner, so a link to it is allowed."""
    make_client(shop.shop, phone=PHONE, channel="SMS", email="kai@example.org")

    start_verification(phone=PHONE, email="kai@example.org", channel="EMAIL")

    assert only_message(shop.shop, "VERIFICATION").to == "kai@example.org"


def test_a_phone_that_is_new_at_the_shop_can_verify_by_email(shop):
    start_verification(phone="0151 87654321", email=ATTACKER_EMAIL, channel="EMAIL")

    client = redeem_link(only_message(shop.shop, "VERIFICATION"), now=NOW + MINUTE)

    assert client.phone == "+4915187654321"
    assert client.email == ATTACKER_EMAIL
    assert client.channel == cl.Client.Channel.EMAIL


def test_a_new_phone_may_use_an_email_that_another_client_has_on_file(shop):
    make_client(shop.shop, phone=PHONE, email="shared@example.org")

    start_verification(phone="0151 87654321", email="shared@example.org", channel="EMAIL")

    assert len(messages(shop.shop, "VERIFICATION")) == 1


def test_a_phone_known_only_at_another_shop_is_new_here_and_can_verify_by_email(shop, other_shop):
    make_client(other_shop.shop, phone=PHONE, email="kai@example.org")

    start_verification(phone=PHONE, email=ATTACKER_EMAIL, channel="EMAIL")

    client = redeem_link(only_message(shop.shop, "VERIFICATION"), now=NOW + MINUTE)
    assert client.shop == shop.shop
    assert client.email == ATTACKER_EMAIL


def test_changing_the_email_of_an_existing_client_by_email_link_is_refused(shop):
    existing = make_client(shop.shop, phone=PHONE, channel="EMAIL", email="kai@example.org")

    with pytest.raises(verification.SmsRequired):
        start_verification(phone=PHONE, email="new@example.org", channel="EMAIL")

    assert existing.email == "kai@example.org"
    assert messages(shop.shop) == []


def test_choosing_email_for_the_first_time_as_an_existing_client_needs_the_sms_code(shop):
    """The Client chose SMS and has no email on file: giving one and choosing email is a change."""
    existing = make_client(shop.shop, phone=PHONE, channel="SMS", email="")
    before = snapshot(existing)

    with pytest.raises(verification.SmsRequired):
        start_verification(phone=PHONE, email="kai@example.org", channel="EMAIL")

    assert snapshot(existing) == before


def test_changing_the_email_of_an_existing_client_with_the_sms_code_works(shop):
    existing = make_client(shop.shop, phone=PHONE, channel="EMAIL", email="old@example.org")
    started = start_verification(phone=PHONE, email="new@example.org", channel="SMS")

    verification.check_code(started, sms_code(shop), now=NOW + MINUTE)

    existing.refresh_from_db()
    assert existing.email == "new@example.org"


def test_changing_the_channel_of_an_existing_client_with_the_sms_code_works(shop):
    existing = make_client(shop.shop, phone=PHONE, channel="EMAIL", email="kai@example.org")
    started = start_verification(phone=PHONE, email="kai@example.org", channel="SMS")

    verification.check_code(started, sms_code(shop), now=NOW + MINUTE)

    existing.refresh_from_db()
    assert existing.channel == cl.Client.Channel.SMS


def test_a_link_asked_for_before_the_phone_became_a_client_cannot_take_over_that_client(shop):
    """The attacker asks for a link while the phone is new; the owner then becomes a Client; the
    attacker's link must not rewrite the owner's record."""
    start_verification(name="Mallory", phone=PHONE, email=ATTACKER_EMAIL, channel="EMAIL")
    attacker_link = only_message(shop.shop, "VERIFICATION")
    owner = make_client(shop.shop, name="Kai Kruse", phone=PHONE, email="kai@example.org")
    before = snapshot(owner)

    with pytest.raises((verification.SmsRequired, *refusals())):
        redeem_link(attacker_link, now=NOW + 3 * MINUTE)

    assert snapshot(owner) == before
    assert len(clients_of(shop.shop)) == 1
