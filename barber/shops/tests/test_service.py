"""Service: field rules, translation with German fallback, and scoping under modeltranslation."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import translation

from barber.shops.models import Service
from barber.shops.tests.factories import ServiceFactory
from barber.tenancy.context import NoCurrentShop, shop_context


def valid_service(shop, **overrides):
    """An unsaved, otherwise valid Service for the Shop."""
    values = {
        "name_de": "Haarschnitt",
        "name_en": "Haircut",
        "default_price": Decimal("25.00"),
        "default_duration_minutes": 30,
    }
    return Service(shop=shop, **(values | overrides))


# --- Field rules --------------------------------------------------------------------------------


def test_valid_service_passes_validation(shop_a):
    valid_service(shop_a).full_clean()  # no error


def test_service_without_a_name_is_rejected(shop_a):
    with pytest.raises(ValidationError):
        valid_service(shop_a, name_de="", name_en="").full_clean()


def test_service_description_may_be_blank(shop_a):
    valid_service(shop_a, description_de="", description_en="").full_clean()  # no error


def test_free_service_is_allowed(shop_a):
    valid_service(shop_a, default_price=Decimal("0.00")).full_clean()  # no error


def test_negative_price_is_rejected(shop_a):
    with pytest.raises(ValidationError):
        valid_service(shop_a, default_price=Decimal("-0.01")).full_clean()


def test_price_keeps_two_decimal_places(shop_a):
    with shop_context(shop_a):
        service = Service.objects.create(
            name_de="Bart",
            name_en="Beard",
            default_price=Decimal("12.50"),
            default_duration_minutes=15,
        )

    assert Service.unscoped.get(pk=service.pk).default_price == Decimal("12.50")


@pytest.mark.parametrize("minutes", [0, -15], ids=["zero", "negative"])
def test_duration_must_be_longer_than_zero_minutes(shop_a, minutes):
    with pytest.raises(ValidationError):
        valid_service(shop_a, default_duration_minutes=minutes).full_clean()


def test_one_minute_is_a_valid_duration(shop_a):
    valid_service(shop_a, default_duration_minutes=1).full_clean()  # no error


# --- Translation --------------------------------------------------------------------------------


def test_name_and_description_have_a_german_and_an_english_field():
    for field in ("name_de", "name_en", "description_de", "description_en"):
        assert Service._meta.get_field(field)


def test_service_name_is_english_when_the_language_is_english(shop_a):
    service = ServiceFactory(shop=shop_a, name_de="Haarschnitt", name_en="Haircut")

    with shop_context(shop_a), translation.override("en"):
        assert Service.objects.get(pk=service.pk).name == "Haircut"


def test_service_name_is_german_when_the_language_is_german(shop_a):
    service = ServiceFactory(shop=shop_a, name_de="Haarschnitt", name_en="Haircut")

    with shop_context(shop_a), translation.override("de"):
        assert Service.objects.get(pk=service.pk).name == "Haarschnitt"


def test_english_name_falls_back_to_german_when_english_is_blank(shop_a):
    """Spec 14."""
    service = ServiceFactory(shop=shop_a, name_de="Haarschnitt", name_en="")

    with shop_context(shop_a), translation.override("en"):
        assert Service.objects.get(pk=service.pk).name == "Haarschnitt"


def test_english_description_falls_back_to_german_when_english_is_blank(shop_a):
    """Spec 14."""
    service = ServiceFactory(
        shop=shop_a, description_de="Mit Waschen und Föhnen", description_en=""
    )

    with shop_context(shop_a), translation.override("en"):
        assert Service.objects.get(pk=service.pk).description == "Mit Waschen und Föhnen"


# --- Scope still holds with modeltranslation registered (spec 14, rules 1-3) --------------------


def test_service_with_no_current_shop_fails_closed_in_english(shop_a):
    """Spec 14 (rule 1)."""
    ServiceFactory(shop=shop_a)

    with translation.override("en"), pytest.raises(NoCurrentShop):
        list(Service.objects.all())


def test_english_reads_only_see_the_current_shops_services(shop_a, shop_b):
    """Spec 14 (rule 2). Both Shops use the same names, so a leak would show up as extra rows."""
    ServiceFactory(shop=shop_a, name_de="Haarschnitt", name_en="Haircut")
    ServiceFactory(shop=shop_b, name_de="Haarschnitt", name_en="Haircut")

    with shop_context(shop_a), translation.override("en"):
        assert Service.objects.filter(name="Haircut").count() == 1
        assert list(Service.objects.values_list("name", flat=True)) == ["Haircut"]


def test_guessed_service_id_from_another_shop_is_not_found_in_english(shop_a, shop_b):
    """Spec 14 (rule 3)."""
    service_b = ServiceFactory(shop=shop_b)

    with shop_context(shop_a), translation.override("en"):
        with pytest.raises(Service.DoesNotExist):
            Service.objects.get(pk=service_b.pk)
        with pytest.raises(Http404):
            get_object_or_404(Service, pk=service_b.pk)


def test_translated_update_cannot_reach_another_shops_service(shop_a, shop_b):
    """Spec 14."""
    service_b = ServiceFactory(shop=shop_b, name_de="Haarschnitt", name_en="Haircut")

    with shop_context(shop_a), translation.override("en"):
        changed = Service.objects.filter(pk=service_b.pk).update(name="Hacked")

    assert changed == 0
    assert Service.unscoped.get(pk=service_b.pk).name_en == "Haircut"
