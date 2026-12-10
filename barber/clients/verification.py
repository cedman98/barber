"""Verification and Verified Devices (docs/specs/clients.md, section 3).

A Client confirms who they are with a 6-digit code by SMS or a link by email. A code or link is
valid for 10 minutes, a code allows 5 wrong tries, a new one replaces the previous one, and at
most 3 are sent per phone per Shop per hour. Everything here runs inside ``shop_context(shop)``
and takes ``now`` as an aware datetime (a naive one raises ValueError).
"""

import datetime
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction

from barber import notifications
from barber.notifications.models import Message
from barber.shops.models import Shop
from barber.tenancy.context import CrossShopAccess, require_current_shop

from . import links, phones
from .models import Client, Verification, VerifiedDevice
from .secrets_support import aware_utc, hash_secret, new_code, new_token, same

CODE_VALID_FOR = datetime.timedelta(minutes=10)
MAX_WRONG_TRIES = 5
MAX_PER_HOUR = 3
ONE_HOUR = datetime.timedelta(hours=1)
DEVICE_VALID_FOR = datetime.timedelta(days=90)

CODE = "verification-code"
LINK = "verification-link"
DEVICE = "verified-device"


class TooManyAttempts(Exception):
    """More than 3 codes or links were asked for by one phone in one hour."""


class SmsRequired(Exception):
    """An email link proves only the email. An existing Client who gives an email other than the
    one on file, or whose choice would change, must verify with the SMS code."""


class WrongCode(Exception):
    """The code or link is not the right one."""


class CodeExpired(Exception):
    """The code or link is older than 10 minutes."""


class CodeUsedUp(Exception):
    """The code or link was already used, was replaced by a newer one, or had 5 wrong tries."""


def _same_email(first, second):
    return bool(first) and first.strip().casefold() == (second or "").strip().casefold()


def start(*, name, phone, email, channel, language, now):
    """Send a code (SMS) or link (email) and remember its hash. No Client exists yet."""
    now = aware_utc(now)
    shop = require_current_shop()
    channel = Client.Channel(channel)
    if channel == Client.Channel.EMAIL and not email:
        raise ValueError("An email address is needed to send a link by email.")
    phone = phones.normalise(phone)
    if language not in Client.Language.values:
        raise ValueError(f"Unknown language: {language!r}")

    is_sms = channel == Client.Channel.SMS
    if not is_sms:
        existing = Client.objects.filter(phone=phone).first()
        if existing is not None and not _same_email(existing.email, email):
            raise SmsRequired("An existing Client needs the SMS code to use another email.")
    secret = new_code() if is_sms else new_token()
    with transaction.atomic():
        # Take turns per Shop, so two requests cannot both slip under the limit.
        Shop.objects.select_for_update().get(pk=shop.pk)
        recent = Verification.objects.filter(phone=phone, created_at__gt=now - ONE_HOUR)
        if recent.count() >= MAX_PER_HOUR:
            raise TooManyAttempts("Too many codes were asked for in the last hour.")
        Verification.objects.filter(phone=phone, spent=False).update(spent=True)
        verification = Verification.objects.create(
            name=name,
            phone=phone,
            email=email,
            channel=channel,
            language=language,
            secret_hash=hash_secret(CODE if is_sms else LINK, secret),
            created_at=now,
            expires_at=now + CODE_VALID_FOR,
        )
    if is_sms:
        context = {"code": secret}
        to = phone
    else:
        context = {"link": links.verification_url(shop, secret, language)}
        to = email
    notifications.send(
        Message.Kind.VERIFICATION,
        to=to,
        channel=channel,
        language=language,
        context=context | {"minutes": int(CODE_VALID_FOR.total_seconds() // 60)},
        verification=verification,
        now=now,
    )
    return verification


def reissue(verification_pk, *, now):
    """A fresh code or link for a Verification whose Message failed to send, as the context for
    the Message. The one that was never delivered is replaced; the expiry stays as it was.
    None if the Verification is no longer usable (gone, used, replaced, or expired)."""
    now = aware_utc(now)
    shop = require_current_shop()
    with transaction.atomic():
        current = Verification.objects.select_for_update().filter(pk=verification_pk).first()
        if (
            current is None
            or current.spent
            or current.wrong_tries >= MAX_WRONG_TRIES
            or now >= current.expires_at
        ):
            return None
        is_sms = current.channel == Client.Channel.SMS
        secret = new_code() if is_sms else new_token()
        current.secret_hash = hash_secret(CODE if is_sms else LINK, secret)
        current.save(update_fields=["secret_hash"])
    left = max(1, -int(-(current.expires_at - now).total_seconds() // 60))
    link = None if is_sms else links.verification_url(shop, secret, current.language)
    shown = {"code": secret} if is_sms else {"link": link}
    return shown | {"minutes": left}


def check_code(verification, code, *, now):
    """The Client the code proves, found by phone (and updated) or created."""
    now = aware_utc(now)
    shop = require_current_shop()
    if verification.shop_id != shop.pk:
        raise CrossShopAccess("The Verification belongs to another Shop.")
    return _redeem(verification.pk, hash_secret(CODE, str(code).strip()), now, count_tries=True)


def check_link(token, *, now):
    """The Client the emailed link proves. Same refusals as ``check_code``."""
    now = aware_utc(now)
    require_current_shop()
    given = hash_secret(LINK, token or "")
    found = Verification.objects.filter(secret_hash=given, channel=Client.Channel.EMAIL).first()
    if found is None:
        raise WrongCode("No such link.")
    return _redeem(found.pk, given, now, count_tries=False)


def _redeem(pk, given_hash, now, *, count_tries):
    failure = None
    with transaction.atomic():
        current = Verification.objects.select_for_update().get(pk=pk)
        if current.spent or current.wrong_tries >= MAX_WRONG_TRIES:
            failure = CodeUsedUp("The code was already used or replaced.")
        elif now >= current.expires_at:
            failure = CodeExpired("The code has expired.")
        elif not same(current.secret_hash, given_hash):
            failure = WrongCode("That is not the right code.")
            if count_tries:
                current.wrong_tries += 1
                current.save(update_fields=["wrong_tries"])
        else:
            current.spent = True
            current.save(update_fields=["spent"])
            try:
                return _client_for(current)
            except SmsRequired as refused:
                failure = refused
    # Raised outside the transaction, so the count of wrong tries is kept.
    raise failure


def _client_for(verification):
    values = {
        "name": verification.name,
        "email": verification.email,
        "channel": verification.channel,
        "language": verification.language,
    }
    client = Client.objects.select_for_update().filter(phone=verification.phone).first()
    if client is None:
        try:
            with transaction.atomic():
                return Client.objects.create(
                    phone=verification.phone,
                    phone_verified=verification.channel == Client.Channel.SMS,
                    **values,
                )
        except IntegrityError:
            client = Client.objects.select_for_update().get(phone=verification.phone)
    if verification.channel == Client.Channel.EMAIL:
        # A link proves the email, not the phone: it may not change the email or the choice of an
        # existing Client (they need the SMS code for that), nor take over a Client who became one
        # after the link was asked for.
        if not _same_email(client.email, verification.email):
            raise SmsRequired("An existing Client needs the SMS code to use another email.")
        values.pop("email")
        values.pop("channel")
    for field, value in values.items():
        setattr(client, field, value)
    if verification.channel == Client.Channel.SMS:
        client.phone_verified = True
    client.save()
    return client


def remember_device(client, *, now):
    """Make the device a Verified Device for 90 days. Returns the raw device token."""
    now = aware_utc(now)
    shop = require_current_shop()
    if client.shop_id != shop.pk:
        raise CrossShopAccess("The Client belongs to another Shop.")
    token = new_token()
    # 90 calendar days on the Shop's clock, so across a change of daylight-saving time the
    # device stops at the same wall-clock time of day it was verified.
    expires_at = (now.astimezone(ZoneInfo(shop.time_zone)) + DEVICE_VALID_FOR).astimezone(
        datetime.UTC
    )
    VerifiedDevice.objects.create(
        client_pk=client.pk,
        token_hash=hash_secret(DEVICE, token),
        created_at=now,
        expires_at=expires_at,
    )
    return token


def client_for_device(raw_token, *, now):
    """The Client a Verified Device belongs to, or None (unknown, expired or another Shop)."""
    now = aware_utc(now)
    require_current_shop()
    if not raw_token:
        return None
    device = VerifiedDevice.objects.filter(
        token_hash=hash_secret(DEVICE, raw_token), expires_at__gt=now
    ).first()
    if device is None:
        return None
    return Client.objects.filter(pk=device.client_pk).first()
