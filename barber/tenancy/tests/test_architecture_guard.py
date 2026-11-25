"""Architecture guard: nothing outside the tenancy layer may bypass it (ADR-0009)."""

from pathlib import Path

import pytest
from django.apps import apps
from django.db import models

from barber.shops.models import ShopDomain
from barber.tenancy.context import NoCurrentShop
from barber.tenancy.models import ShopOwnedModel
from barber.tenancy.tests.architecture_scanner import (
    checked_files,
    find_violations,
    is_checked,
    scan_tree,
)

# --- 24. The scanner itself ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "Service.unscoped.all()",
        "x = Service.unscoped",
        "Service.objects.filter(shop=shop)",
        "Service.objects.filter(shop_id=3)",
        "Service.objects.filter(shop__slug='a')",
        "Service.objects.filter(shop__domains__domain='a.de')",
        "Service.objects.exclude(shop=shop)",
        "Service.objects.get(shop=shop)",
        "Service.objects.get(pk=1, shop_id=2)",
        "Service.objects.filter(name='x', shop=shop)",
        "Service.objects.order_by('name').filter(shop=shop)",
        "Q(shop=shop)",
        "models.Q(shop_id=3)",
        "Service.objects.filter(Q(shop__slug='a') | Q(pk=2))",
        "Service.objects.raw('SELECT * FROM shops_service')",
        "Service.objects.extra(where=['1=1'])",
        "connection.cursor()",
        "with connection.cursor() as c:\n    pass",
        "Service.objects.filter(shop_id__in=[1, 2])",
        "Service.objects.filter(shop_id__exact=1)",
        "Service.objects.all().update(shop=other)",
        "Service._base_manager.all()",
        "Service._meta.base_manager.all()",
    ],
)
def test_scanner_flags_the_escape_hatch_and_hand_written_shop_filters(source):
    assert len(find_violations(source)) == 1


@pytest.mark.parametrize(
    "source",
    [
        "with shop_context(shop):\n    pass",
        "shop_context(shop)",
        "Service.objects.filter(name='x')",
        "Service.objects.filter(pk=1)",
        "Service.objects.get(pk=1)",
        "Service.objects.filter(workshop=1)",
        "Service.objects.filter(shopping_list=1)",
        "Service.objects.filter(shop_name='x')",
        "request.GET.get('shop')",
        "request.GET.get('shop', None)",
        "mapping.get(shop)",
        "Service.objects.create(shop=shop)",
        "Service(shop=shop)",
        "# Service.unscoped.all()",
        "'Service.unscoped.all()'",
        "'''Service.objects.filter(shop=shop)'''",
        "def unscoped_report(): pass",
        "unscoped = 1",
        "Q(name='x')",
        "Service.objects.filter(Q(name='x') | Q(pk=2))",
        "value = data.raw",
        "cursor = 1",
        "raw('x')",
        "Service.objects.filter(shop_identifier='x')",
        "Service.objects.all().update(name='x')",
    ],
)
def test_scanner_does_not_flag_legitimate_code(source):
    assert find_violations(source) == []


def test_scanner_reports_the_line_of_each_violation():
    source = "a = 1\nb = Service.unscoped.all()\n\nc = Service.objects.filter(\n    shop=shop,\n)\n"

    assert [v.line for v in find_violations(source)] == [2, 5]


def test_scanner_reports_every_violation_in_one_file():
    source = "Service.unscoped.all()\nService.objects.exclude(shop=shop)\n"

    assert len(find_violations(source)) == 2


@pytest.mark.parametrize(
    "path",
    [
        "barber/tenancy/models.py",
        "barber/tenancy/tests/test_scoped_manager.py",
        "barber/shops/migrations/0001_initial.py",
        "barber/shops/tests/test_service.py",
        "barber/conftest.py",
        "barber/shops/conftest.py",
    ],
)
def test_guard_skips_tenancy_migrations_tests_and_conftest(path):
    assert is_checked(Path(path)) is False


@pytest.mark.parametrize(
    "path",
    [
        "barber/shops/models.py",
        "barber/shops/admin.py",
        "barber/shops/views.py",
        "config/urls.py",
        "config/settings/base.py",
    ],
)
def test_guard_applies_to_application_and_config_code(path):
    assert is_checked(Path(path)) is True


# --- 24. The real tree --------------------------------------------------------------------------


def test_scanner_finds_the_real_source_files():
    """Guards against the scan silently covering nothing (wrong root or exclusion)."""
    names = {p.name for p in checked_files()}

    assert {"base.py", "models.py"} <= names


def test_no_code_outside_the_tenancy_layer_bypasses_it():
    """Spec 24."""
    assert scan_tree() == []


# --- 25. Every Shop-owned model uses the scoped manager -----------------------------------------


def shop_owned_candidates():
    """Concrete models with a ``shop`` foreign key, other than the routing table ShopDomain."""
    candidates = []
    for model in apps.get_models():
        if model is ShopDomain:
            continue
        try:
            field = model._meta.get_field("shop")
        except Exception:  # FieldDoesNotExist: no shop field, so not Shop-owned
            continue
        if isinstance(field, models.ForeignKey):
            candidates.append(model)
    return candidates


def test_the_check_covers_the_known_shop_owned_models():
    labels = {m._meta.label for m in shop_owned_candidates()}

    assert {"shops.Service", "shops.OpeningHours"} <= labels


@pytest.mark.parametrize("model", shop_owned_candidates(), ids=lambda m: m._meta.label)
def test_model_with_a_shop_foreign_key_inherits_from_shop_owned_model(model):
    """Spec 25."""
    assert issubclass(model, ShopOwnedModel)


@pytest.mark.parametrize("model", shop_owned_candidates(), ids=lambda m: m._meta.label)
def test_shop_owned_models_default_manager_is_the_scoped_one(model):
    """Spec 25. The scoped manager refuses to work with no current Shop."""
    assert model._default_manager is model.objects
    assert model._default_manager is not model.unscoped
    with pytest.raises(NoCurrentShop):
        model._default_manager.all().count()


# --- Tripwire: links between Shop-owned models (ADR-0009, Consequences) -------------------------


def test_no_shop_owned_model_links_to_another_shop_owned_model_yet():
    """Django follows such links with its unscoped base manager: with appointment.service_id set
    to Shop B's Service, ``appointment.service`` would return B's row. The first model that adds
    such a link must also add a same-Shop check with its own tests, then update this test."""
    links = [
        f"{model._meta.label}.{field.name} -> {field.related_model._meta.label}"
        for model in apps.get_models()
        if issubclass(model, ShopOwnedModel)
        for field in model._meta.get_fields()
        if field.is_relation
        and field.concrete
        and isinstance(field.related_model, type)
        and issubclass(field.related_model, ShopOwnedModel)
    ]

    assert links == []
