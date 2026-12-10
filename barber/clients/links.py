"""The addresses that Messages link to, on the Shop's own domain."""

from urllib.parse import quote


def shop_url(shop, path):
    """``https://<primary domain of the Shop>/<path>``. A Shop without a domain cannot be linked
    to, so that is an error."""
    domain = shop.domains.order_by("-is_primary", "pk").first()
    if domain is None:
        raise ValueError(f"{shop} has no domain, so a link to it cannot be made.")
    return f"https://{domain.domain}/{path}"


def verification_url(shop, token):
    return shop_url(shop, f"clients/verify/{quote(token)}/")


def manage_url(shop, token):
    return shop_url(shop, f"appointments/manage/{quote(token)}/")
