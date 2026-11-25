"""ShopMiddleware: resolves the Shop from the Host header (ADR-0009). Must be first.

Its own 404 and 301 responses are returned before SecurityMiddleware, so they carry no
security headers. That is acceptable: they have no content. A request without a Host header
gets a 404, so future health checks must send a known Host.
"""

import re

from django.conf import settings
from django.http import HttpResponseNotFound, HttpResponsePermanentRedirect

from .context import shop_context

# A syntactically valid hostname (no underscores, no odd characters). Anything else can't be a
# ShopDomain, so it is a 404 without a database lookup.
_VALID_HOSTNAME = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$")
_VALID_PORT = re.compile(r"^\d{1,5}$")


def normalise_domain(host):
    """Lower-case, no port, no trailing dot. Shared by ShopDomain and the middleware."""
    host = (host or "").strip().lower()
    if host.startswith("["):  # IPv6 literal, e.g. [::1]:8000
        end = host.find("]")
        return host[: end + 1] if end != -1 else host
    return host.split(":", 1)[0].rstrip(".")


def _split_port(host):
    host = (host or "").strip()
    if host.startswith("["):
        end = host.find("]")
        rest = host[end + 1 :] if end != -1 else ""
        return rest[1:] if rest.startswith(":") else ""
    return host.split(":", 1)[1] if ":" in host else ""


class ShopMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # The raw Host, never request.get_host() (which raises 400) or X-Forwarded-Host.
        raw_host = request.META.get("HTTP_HOST", "")
        host = normalise_domain(raw_host)

        if host == normalise_domain(settings.PLATFORM_DOMAIN):
            request.shop = None
            request.urlconf = settings.PLATFORM_URLCONF
            return self.get_response(request)

        if not _VALID_HOSTNAME.match(host):
            return HttpResponseNotFound("Not found", content_type="text/plain")
        port = _split_port(raw_host)
        if port and not _VALID_PORT.match(port):
            # E.g. "alias.de:80@evil.com": the port would end up in the redirect's netloc.
            return HttpResponseNotFound("Not found", content_type="text/plain")

        # Imported here: the models can't be imported while settings load the middleware.
        from barber.shops.models import ShopDomain

        shop_domain = ShopDomain.objects.select_related("shop").filter(domain=host).first()
        if shop_domain is None:
            return HttpResponseNotFound("Not found", content_type="text/plain")

        shop = shop_domain.shop
        if not shop_domain.is_primary:
            primary = ShopDomain.objects.filter(shop=shop, is_primary=True).first()
            if primary is not None:
                netloc = f"{primary.domain}:{port}" if port else primary.domain
                return HttpResponsePermanentRedirect(
                    f"{request.scheme}://{netloc}{request.get_full_path()}"
                )

        request.shop = shop
        request.urlconf = settings.SHOP_URLCONF
        with shop_context(shop):
            return self.get_response(request)
