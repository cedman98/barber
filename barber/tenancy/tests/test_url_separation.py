"""Each domain only routes its own URLs (ADR-0009: separate URL confs)."""

import pytest
from django.conf import settings

pytestmark = pytest.mark.django_db


def test_admin_is_not_routed_on_a_shop_domain(client, shop_a):
    """Spec 21. Uses the real SHOP_URLCONF."""
    response = client.get("/admin/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 404


def test_admin_login_is_not_routed_on_a_shop_domain(client, shop_a):
    """Spec 21. Uses the real SHOP_URLCONF."""
    response = client.get("/admin/login/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 404


def test_admin_is_routed_on_the_platform_domain(client):
    """Spec 21 (control). Uses the real PLATFORM_URLCONF."""
    response = client.get("/admin/login/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 200


@pytest.fixture
def test_urlconfs(settings):
    settings.SHOP_URLCONF = "barber.tenancy.tests.urls"
    settings.PLATFORM_URLCONF = "barber.tenancy.tests.urls_platform"


def test_site_urls_are_not_routed_on_the_platform_domain(client, shop_a, test_urlconfs):
    """Spec 21."""
    response = client.get("/site-page/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 404


def test_platform_urls_are_not_routed_on_a_shop_domain(client, shop_a, test_urlconfs):
    """Spec 21."""
    response = client.get("/platform-page/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 404


def test_site_urls_are_routed_on_a_shop_domain(client, shop_a, test_urlconfs):
    """Spec 21 (control)."""
    response = client.get("/site-page/", HTTP_HOST="kiezschnitt.localhost")

    assert response.status_code == 200


def test_platform_urls_are_routed_on_the_platform_domain(client, test_urlconfs):
    """Spec 21 (control)."""
    response = client.get("/platform-page/", HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 200
