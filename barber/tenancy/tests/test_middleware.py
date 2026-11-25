"""ShopMiddleware: which Shop a request belongs to, decided by its Host (ADR-0009)."""

import json
from urllib.parse import urlsplit

import pytest
from django.conf import settings
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from barber.shops.models import Service
from barber.shops.tests.factories import ServiceFactory, ShopDomainFactory, ShopFactory
from barber.tenancy.context import get_current_shop
from barber.tenancy.tests import urls_tripwire

SHOP_URLS = "barber.tenancy.tests.urls"
PLATFORM_URLS = "barber.tenancy.tests.urls_platform"
TRIPWIRE_URLS = "barber.tenancy.tests.urls_tripwire"


@pytest.fixture
def test_urlconfs(settings):
    settings.SHOP_URLCONF = SHOP_URLS
    settings.PLATFORM_URLCONF = PLATFORM_URLS


@pytest.fixture
def tripwire_urlconfs(settings):
    settings.SHOP_URLCONF = TRIPWIRE_URLS
    settings.PLATFORM_URLCONF = TRIPWIRE_URLS
    urls_tripwire.CALLS.clear()
    yield
    urls_tripwire.CALLS.clear()


def seen_by_view(response):
    return json.loads(response.content)


# --- Settings the middleware depends on ---------------------------------------------------------


def test_shop_middleware_runs_before_all_other_middleware():
    assert settings.MIDDLEWARE[0] == "barber.tenancy.middleware.ShopMiddleware"


def test_every_host_is_allowed_by_django_because_the_shop_middleware_checks_hosts():
    # Read from the settings module itself: under pytest, Django's test setup appends
    # "testserver" to the live setting.
    from config.settings import base

    assert base.ALLOWED_HOSTS == ["*"]
    assert "*" in settings.ALLOWED_HOSTS


def test_forwarded_host_header_is_not_trusted_by_django():
    assert settings.USE_X_FORWARDED_HOST is False


def test_url_confs_default_to_separate_shop_and_platform_modules():
    assert settings.SHOP_URLCONF == "config.urls_shop"
    assert settings.PLATFORM_URLCONF == "config.urls_platform"


# --- 15. Known primary domain -------------------------------------------------------------------


def test_request_to_a_shops_primary_domain_belongs_to_that_shop(
    client, shop_a, shop_b, test_urlconfs
):
    """Spec 15."""
    response = client.get("/whoami/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 200
    assert seen_by_view(response)["request_shop"] == "kiezschnitt"


def test_view_sees_the_domains_shop_as_current_shop(client, shop_a, shop_b, test_urlconfs):
    """Spec 15."""
    response = client.get("/whoami/", HTTP_HOST="fadenlicht.localhost")

    assert seen_by_view(response)["context_shop"] == "fadenlicht"


def test_shop_domain_is_served_with_the_shop_urlconf(client, shop_a, test_urlconfs):
    """Spec 15."""
    response = client.get("/whoami/", HTTP_HOST="kiezschnitt.localhost")

    assert seen_by_view(response)["urlconf"] == SHOP_URLS


# --- 16. Normalising the host -------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "KiezSchnitt.Localhost",
        "kiezschnitt.localhost:8000",
        "kiezschnitt.localhost.",
    ],
    ids=["upper_case", "port", "trailing_dot"],
)
def test_host_matching_ignores_case_port_and_trailing_dot(client, shop_a, test_urlconfs, host):
    """Spec 16."""
    response = client.get("/whoami/", HTTP_HOST=host)

    assert response.status_code == 200
    assert seen_by_view(response)["request_shop"] == "kiezschnitt"


def test_platform_domain_matching_ignores_case_and_port(client, test_urlconfs):
    """Spec 16."""
    host = settings.PLATFORM_DOMAIN.upper() + ":8000"

    response = client.get("/whoami/", HTTP_HOST=host)

    assert response.status_code == 200
    assert seen_by_view(response)["urlconf"] == PLATFORM_URLS


# --- 17. Non-primary domain ---------------------------------------------------------------------


def test_non_primary_domain_redirects_permanently_to_the_primary_domain(
    client, shop_a, test_urlconfs
):
    """Spec 17."""
    ShopDomainFactory(shop=shop_a, domain="old-kiezschnitt.localhost")

    response = client.get("/whoami/", HTTP_HOST="old-kiezschnitt.localhost")

    assert response.status_code == 301
    assert urlsplit(response["Location"]).netloc == "kiezschnitt.localhost"


def test_redirect_to_the_primary_domain_keeps_path_and_query_string(client, shop_a, test_urlconfs):
    """Spec 17."""
    ShopDomainFactory(shop=shop_a, domain="old-kiezschnitt.localhost")

    response = client.get("/services/7/?lang=en&x=1", HTTP_HOST="old-kiezschnitt.localhost")

    target = urlsplit(response["Location"])
    assert (target.path, target.query) == ("/services/7/", "lang=en&x=1")


def test_non_primary_domain_redirects_to_its_own_shops_primary_not_another(
    client, shop_a, shop_b, test_urlconfs
):
    """Spec 17."""
    ShopDomainFactory(shop=shop_b, domain="old-fadenlicht.localhost")

    response = client.get("/whoami/", HTTP_HOST="old-fadenlicht.localhost")

    assert urlsplit(response["Location"]).netloc == "fadenlicht.localhost"


def test_shop_without_a_primary_domain_is_served_normally_on_its_only_domain(
    db, client, test_urlconfs
):
    """Spec 17."""
    shop = ShopFactory(slug="no-primary")
    ShopDomainFactory(shop=shop, domain="no-primary.localhost", is_primary=False)

    response = client.get("/whoami/", HTTP_HOST="no-primary.localhost")

    assert response.status_code == 200
    assert seen_by_view(response)["request_shop"] == "no-primary"


# --- 18. Platform domain ------------------------------------------------------------------------


def test_platform_domain_has_no_shop(client, shop_a, test_urlconfs):
    """Spec 18."""
    response = client.get("/whoami/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 200
    assert seen_by_view(response)["request_shop"] is None


def test_platform_domain_uses_the_platform_urlconf(client, shop_a, test_urlconfs):
    """Spec 18."""
    response = client.get("/whoami/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert seen_by_view(response)["urlconf"] == PLATFORM_URLS


def test_platform_domain_views_have_no_current_shop(client, shop_a, test_urlconfs):
    """Spec 18."""
    response = client.get("/whoami/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert seen_by_view(response)["context_shop"] is None


# --- 19. Unknown host ---------------------------------------------------------------------------

UNKNOWN_HOST = "nobody-knows-this.example"


def test_unknown_host_gets_a_404(client, shop_a, shop_b, tripwire_urlconfs):
    """Spec 19."""
    response = client.get("/", HTTP_HOST=UNKNOWN_HOST)

    assert response.status_code == 404


def test_unknown_host_404_reveals_no_shop_names_domains_or_platform_name(
    client, shop_a, shop_b, tripwire_urlconfs
):
    """Spec 19."""
    body = client.get("/", HTTP_HOST=UNKNOWN_HOST).content.decode().lower()

    for secret in ("kiezschnitt", "fadenlicht", "localhost", "barber", settings.PLATFORM_DOMAIN):
        assert secret.lower() not in body


def test_unknown_host_is_decided_by_the_middleware_before_any_view_runs(
    client, shop_a, tripwire_urlconfs
):
    """Spec 19. The tripwire URLconf records any view call; none may happen."""
    client.get("/", HTTP_HOST=UNKNOWN_HOST)
    client.get("/whoami/?x=1", HTTP_HOST=UNKNOWN_HOST)

    assert urls_tripwire.CALLS == []


def test_unknown_host_never_reaches_a_urlconf(client, shop_a, tripwire_urlconfs):
    """Spec 19."""
    from django.urls import get_urlconf

    client.get("/", HTTP_HOST=UNKNOWN_HOST)

    assert get_urlconf() is None


def test_unknown_host_writes_nothing_to_the_database(client, shop_a, tripwire_urlconfs):
    """Spec 19."""
    with CaptureQueriesContext(connection) as queries:
        client.get("/", HTTP_HOST=UNKNOWN_HOST)

    writes = [
        q["sql"]
        for q in queries
        if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
    ]
    assert writes == []


def test_unknown_host_is_not_a_400_even_for_odd_looking_hosts(client, tripwire_urlconfs):
    """Spec 19."""
    response = client.get("/", HTTP_HOST="exa_mple.invalid:8000")

    assert response.status_code == 404


def test_known_shop_domain_does_reach_the_view(client, shop_a, tripwire_urlconfs):
    """Spec 19 (control: the tripwire does fire when a request is routed)."""
    client.get("/", HTTP_HOST="kiezschnitt.localhost")

    assert urls_tripwire.CALLS == ["/"]


# --- 20. No Shop bleeds into the next request ---------------------------------------------------


def test_no_current_shop_after_a_successful_request(client, shop_a, test_urlconfs):
    """Spec 20."""
    client.get("/whoami/", HTTP_HOST="kiezschnitt.localhost")

    assert get_current_shop() is None


def test_no_current_shop_after_a_redirect(client, shop_a, test_urlconfs):
    """Spec 20."""
    ShopDomainFactory(shop=shop_a, domain="old-kiezschnitt.localhost")

    client.get("/whoami/", HTTP_HOST="old-kiezschnitt.localhost")

    assert get_current_shop() is None


def test_no_current_shop_after_a_404_from_a_view(client, shop_a, test_urlconfs):
    """Spec 20."""
    client.get("/services/99999/", HTTP_HOST="kiezschnitt.localhost")

    assert get_current_shop() is None


def test_no_current_shop_after_an_unknown_host(client, shop_a, test_urlconfs):
    """Spec 20."""
    client.get("/whoami/", HTTP_HOST=UNKNOWN_HOST)

    assert get_current_shop() is None


def test_no_current_shop_after_a_view_that_raised(shop_a, test_urlconfs):
    """Spec 20."""
    client = Client(raise_request_exception=False)

    response = client.get("/boom/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 500
    assert get_current_shop() is None


def test_no_current_shop_when_the_exception_propagates_to_the_caller(shop_a, test_urlconfs):
    """Spec 20."""
    with pytest.raises(RuntimeError):
        Client().get("/boom/", HTTP_HOST="kiezschnitt.localhost")

    assert get_current_shop() is None


def test_requests_to_two_shops_in_a_row_each_see_only_their_own_shop(
    client, shop_a, shop_b, test_urlconfs
):
    """Spec 20."""
    first = seen_by_view(client.get("/whoami/", HTTP_HOST="kiezschnitt.localhost"))
    second = seen_by_view(client.get("/whoami/", HTTP_HOST="fadenlicht.localhost"))
    third = seen_by_view(client.get("/whoami/", HTTP_HOST="kiezschnitt.localhost"))

    assert [r["context_shop"] for r in (first, second, third)] == [
        "kiezschnitt",
        "fadenlicht",
        "kiezschnitt",
    ]


def test_platform_request_after_a_shop_request_has_no_current_shop(client, shop_a, test_urlconfs):
    """Spec 20."""
    client.get("/whoami/", HTTP_HOST="kiezschnitt.localhost")

    response = client.get("/whoami/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert seen_by_view(response)["context_shop"] is None


# --- 22. X-Forwarded-Host is ignored ------------------------------------------------------------


def test_forwarded_host_header_cannot_switch_to_another_shop(client, shop_a, shop_b, test_urlconfs):
    """Spec 22."""
    response = client.get(
        "/whoami/",
        HTTP_HOST="kiezschnitt.localhost",
        HTTP_X_FORWARDED_HOST="fadenlicht.localhost",
    )

    assert seen_by_view(response)["context_shop"] == "kiezschnitt"


def test_forwarded_host_header_cannot_reach_the_platform_domain(client, shop_a, test_urlconfs):
    """Spec 22."""
    response = client.get(
        "/whoami/",
        HTTP_HOST="kiezschnitt.localhost",
        HTTP_X_FORWARDED_HOST=settings.PLATFORM_DOMAIN,
    )

    assert seen_by_view(response)["request_shop"] == "kiezschnitt"


def test_forwarded_host_cannot_rescue_an_unknown_host(client, shop_a, tripwire_urlconfs):
    """Spec 22."""
    response = client.get(
        "/", HTTP_HOST=UNKNOWN_HOST, HTTP_X_FORWARDED_HOST="kiezschnitt.localhost"
    )

    assert response.status_code == 404


# --- 23. Guessed ID through a URL ---------------------------------------------------------------


def test_guessed_service_id_from_another_shop_is_not_found_through_a_url(
    client, shop_a, shop_b, test_urlconfs
):
    """Spec 23."""
    service_b = ServiceFactory(shop=shop_b)

    response = client.get(f"/services/{service_b.pk}/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 404
    assert Service.unscoped.filter(pk=service_b.pk).exists()


def test_own_service_id_is_served_through_a_url(client, shop_a, shop_b, test_urlconfs):
    """Spec 23."""
    service_a = ServiceFactory(shop=shop_a)

    response = client.get(f"/services/{service_a.pk}/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 200


def test_each_shop_gets_only_its_own_service_through_the_same_url_pattern(
    client, shop_a, shop_b, test_urlconfs
):
    """Spec 23."""
    service_a = ServiceFactory(shop=shop_a)
    service_b = ServiceFactory(shop=shop_b)

    statuses = {
        (host, name): client.get(f"/services/{pk}/", HTTP_HOST=host).status_code
        for host in ("kiezschnitt.localhost", "fadenlicht.localhost")
        for name, pk in (("a", service_a.pk), ("b", service_b.pk))
    }

    assert statuses == {
        ("kiezschnitt.localhost", "a"): 200,
        ("kiezschnitt.localhost", "b"): 404,
        ("fadenlicht.localhost", "a"): 404,
        ("fadenlicht.localhost", "b"): 200,
    }


# --- Review fix: the port from the Host header can't inject a redirect target -------------------


@pytest.mark.parametrize(
    "host",
    [
        "old-kiezschnitt.localhost:80@evil.example",
        "old-kiezschnitt.localhost:x",
        "kiezschnitt.localhost:1@evil.example",
    ],
)
def test_host_with_a_non_numeric_port_is_not_found_and_never_redirected(
    client, shop_a, tripwire_urlconfs, host
):
    ShopDomainFactory(shop=shop_a, domain="old-kiezschnitt.localhost")

    response = client.get("/", HTTP_HOST=host)

    assert response.status_code == 404
    assert "Location" not in response
    assert urls_tripwire.CALLS == []


def test_redirect_keeps_a_numeric_port(client, shop_a, test_urlconfs):
    ShopDomainFactory(shop=shop_a, domain="old-kiezschnitt.localhost")

    response = client.get("/whoami/", HTTP_HOST="old-kiezschnitt.localhost:8000")

    assert response.status_code == 301
    assert urlsplit(response["Location"]).netloc == "kiezschnitt.localhost:8000"
