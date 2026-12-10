"""The addresses that Messages link to, on the Shop's own domain."""

from django.conf import settings
from django.urls import reverse
from django.utils import translation


def shop_url(shop, path):
    """``https://<primary domain of the Shop>/<path>``. A Shop without a domain cannot be linked
    to, so that is an error."""
    domain = shop.domains.order_by("-is_primary", "pk").first()
    if domain is None:
        raise ValueError(f"{shop} has no domain, so a link to it cannot be made.")
    return f"https://{domain.domain}/{path}"


def _booking_url(shop, name, token, language):
    """The booking page ``name`` of the Shop Site, in the Client's language (German has no
    prefix, English is under /en/)."""
    with translation.override(language):
        path = reverse(f"booking:{name}", args=[token], urlconf=settings.SHOP_URLCONF)
    return shop_url(shop, path.lstrip("/"))


def verification_url(shop, token, language="de"):
    return _booking_url(shop, "verify_link", token, language)


def manage_url(shop, token, language="de"):
    return _booking_url(shop, "manage", token, language)
