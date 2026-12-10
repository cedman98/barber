"""Phone numbers in international format (E.164). Numbers without a country code are German."""

import phonenumbers

DEFAULT_REGION = "DE"


class InvalidPhone(ValueError):
    """The text is not a usable phone number."""


def normalise(raw):
    """``"0151 12345678"`` -> ``"+4915112345678"``. Raises InvalidPhone."""
    text = (raw or "").strip()
    if not text:
        raise InvalidPhone("A phone number is required.")
    try:
        number = phonenumbers.parse(text, DEFAULT_REGION)
    except phonenumbers.NumberParseException as error:
        raise InvalidPhone(f"Not a phone number: {text!r}") from error
    if not phonenumbers.is_valid_number(number):
        raise InvalidPhone(f"Not a phone number: {text!r}")
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
