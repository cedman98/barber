"""ShopDomain: stored in normal form, unique, and at most one primary per Shop."""

import pytest
from django.db import IntegrityError, transaction

from barber.shops.models import ShopDomain
from barber.shops.tests.factories import ShopDomainFactory, ShopFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("Kiezschnitt.Localhost", "kiezschnitt.localhost"),
        ("kiezschnitt.localhost:8000", "kiezschnitt.localhost"),
        ("kiezschnitt.localhost.", "kiezschnitt.localhost"),
        ("  kiezschnitt.localhost  ", "kiezschnitt.localhost"),
    ],
    ids=["upper_case", "port", "trailing_dot", "surrounding_spaces"],
)
def test_domain_is_stored_lower_case_without_port_or_trailing_dot(typed, stored):
    shop_domain = ShopDomainFactory(domain=typed)

    shop_domain.refresh_from_db()
    assert shop_domain.domain == stored


def test_domain_is_normalised_when_an_existing_domain_is_edited():
    shop_domain = ShopDomainFactory(domain="first.localhost")

    shop_domain.domain = "Second.Localhost:8000"
    shop_domain.save()

    shop_domain.refresh_from_db()
    assert shop_domain.domain == "second.localhost"


def test_same_domain_cannot_belong_to_two_shops():
    ShopDomainFactory(domain="shared.localhost")

    with pytest.raises(IntegrityError), transaction.atomic():
        ShopDomainFactory(domain="shared.localhost")


def test_domains_differing_only_in_case_count_as_the_same_domain():
    ShopDomainFactory(domain="shared.localhost")

    with pytest.raises(IntegrityError), transaction.atomic():
        ShopDomainFactory(domain="SHARED.localhost")


def test_a_shop_cannot_have_two_primary_domains():
    shop = ShopFactory()
    ShopDomainFactory(shop=shop, domain="one.localhost", is_primary=True)

    with pytest.raises(IntegrityError), transaction.atomic():
        ShopDomainFactory(shop=shop, domain="two.localhost", is_primary=True)


def test_a_shop_can_have_one_primary_and_several_other_domains():
    shop = ShopFactory()
    ShopDomainFactory(shop=shop, domain="one.localhost", is_primary=True)
    ShopDomainFactory(shop=shop, domain="two.localhost")
    ShopDomainFactory(shop=shop, domain="three.localhost")

    assert ShopDomain.objects.filter(shop=shop).count() == 3


def test_every_shop_can_have_its_own_primary_domain():
    ShopDomainFactory(domain="one.localhost", is_primary=True)
    ShopDomainFactory(domain="two.localhost", is_primary=True)

    assert ShopDomain.objects.filter(is_primary=True).count() == 2


def test_a_shop_can_be_without_a_primary_domain():
    shop = ShopFactory()
    ShopDomainFactory(shop=shop, domain="one.localhost")

    assert not ShopDomain.objects.filter(shop=shop, is_primary=True).exists()


def test_deleting_a_shop_deletes_its_domains():
    shop = ShopFactory()
    ShopDomainFactory(shop=shop, domain="one.localhost", is_primary=True)
    other = ShopDomainFactory(domain="other.localhost")

    shop.delete()

    assert list(ShopDomain.objects.all()) == [other]


def test_shop_design_defaults_to_placeholder():
    assert ShopFactory().design == "placeholder"


def test_shop_slug_is_unique():
    ShopFactory(slug="same")

    with pytest.raises(IntegrityError), transaction.atomic():
        ShopFactory(slug="same")


# --- Review fix: the platform's own domain can't belong to a Shop -------------------------------


def test_platform_domain_cannot_be_a_shop_domain_in_validation(db, settings):
    from django.core.exceptions import ValidationError

    from barber.shops.models import ShopDomain
    from barber.shops.tests.factories import ShopFactory

    domain = ShopDomain(shop=ShopFactory(), domain=settings.PLATFORM_DOMAIN.upper())

    with pytest.raises(ValidationError):
        domain.full_clean()


def test_platform_domain_cannot_be_saved_as_a_shop_domain(db, settings):
    from barber.shops.models import ShopDomain
    from barber.shops.tests.factories import ShopFactory

    with pytest.raises(ValueError):
        ShopDomain.objects.create(shop=ShopFactory(), domain=settings.PLATFORM_DOMAIN + ":8000")

    assert not ShopDomain.objects.filter(domain=settings.PLATFORM_DOMAIN).exists()
