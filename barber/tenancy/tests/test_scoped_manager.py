"""Shop-owned models only ever expose the current Shop's rows (ADR-0007, ADR-0009).

Every test here runs once for Service and once for OpeningHours (the ``owned`` fixture).
Isolation tests use two Shops with their own rows, and check that B's rows are untouched.
"""

import pytest
from django.http import Http404
from django.shortcuts import get_object_or_404

from barber.shops.models import OpeningHours, Service, Shop
from barber.shops.tests.factories import ServiceFactory
from barber.tenancy.context import CrossShopAccess, NoCurrentShop, shop_context

# --- 1. No current Shop means an error ----------------------------------------------------------

READS_WITHOUT_A_SHOP = {
    "all": lambda m, kw: list(m.objects.all()),
    "filter": lambda m, kw: list(m.objects.filter(pk__gt=0)),
    "get": lambda m, kw: m.objects.get(pk=1),
    "count": lambda m, kw: m.objects.count(),
    "exists": lambda m, kw: m.objects.exists(),
    "create": lambda m, kw: m.objects.create(**kw),
    "get_object_or_404": lambda m, kw: get_object_or_404(m, pk=1),
}


@pytest.mark.parametrize("access", READS_WITHOUT_A_SHOP.values(), ids=READS_WITHOUT_A_SHOP.keys())
def test_access_with_no_current_shop_raises_instead_of_returning_rows(owned, shop_a, access):
    """Spec 1. Even when rows exist, nothing is returned (and not an empty result either)."""
    owned.factory(shop=shop_a)

    with pytest.raises(NoCurrentShop):
        access(owned.model, owned.valid_kwargs)


# --- 2. Reads only see the current Shop ---------------------------------------------------------


@pytest.fixture
def two_shops_with_rows(owned, shop_a, shop_b):
    """Two rows for Shop A and three for Shop B."""
    rows_a = [owned.factory(shop=shop_a) for _ in range(2)]
    rows_b = [owned.factory(shop=shop_b) for _ in range(3)]
    return rows_a, rows_b


READ_RETURNING_PKS = {
    "all": lambda m: {o.pk for o in m.objects.all()},
    "filter": lambda m: {o.pk for o in m.objects.filter(pk__gt=0)},
    "values": lambda m: {d["pk"] for d in m.objects.values("pk")},
    "values_list": lambda m: set(m.objects.values_list("pk", flat=True)),
    "in_bulk": lambda m: set(m.objects.in_bulk()),
    "iterator": lambda m: {o.pk for o in m.objects.iterator()},
}


@pytest.mark.parametrize("read", READ_RETURNING_PKS.values(), ids=READ_RETURNING_PKS.keys())
def test_reads_only_return_the_current_shops_rows(owned, shop_a, two_shops_with_rows, read):
    """Spec 2."""
    rows_a, _rows_b = two_shops_with_rows

    with shop_context(shop_a):
        assert read(owned.model) == {row.pk for row in rows_a}


def test_count_only_counts_the_current_shops_rows(owned, shop_a, two_shops_with_rows):
    """Spec 2."""
    with shop_context(shop_a):
        assert owned.model.objects.count() == 2


def test_aggregate_only_covers_the_current_shops_rows(owned, shop_a, two_shops_with_rows):
    """Spec 2."""
    from django.db.models import Count

    with shop_context(shop_a):
        assert owned.model.objects.aggregate(n=Count("pk"))["n"] == 2


def test_first_and_last_come_from_the_current_shops_rows(owned, shop_a, two_shops_with_rows):
    """Spec 2."""
    rows_a, _rows_b = two_shops_with_rows

    with shop_context(shop_a):
        assert owned.model.objects.order_by("pk").first() == rows_a[0]
        assert owned.model.objects.order_by("pk").last() == rows_a[-1]


def test_exists_is_false_for_a_shop_with_no_rows_even_if_others_have_some(owned, shop_a, shop_b):
    """Spec 2."""
    owned.factory(shop=shop_b)

    with shop_context(shop_a):
        assert owned.model.objects.exists() is False


def test_in_bulk_with_ids_of_both_shops_only_returns_the_current_shops_rows(
    owned, shop_a, two_shops_with_rows
):
    """Spec 2."""
    rows_a, rows_b = two_shops_with_rows
    wanted = [rows_a[0].pk, rows_b[0].pk]

    with shop_context(shop_a):
        assert set(owned.model.objects.in_bulk(wanted)) == {rows_a[0].pk}


# --- 3. Guessed IDs -----------------------------------------------------------------------------


def test_guessed_id_from_another_shop_does_not_exist(owned, shop_a, shop_b):
    """Spec 3."""
    row_b = owned.factory(shop=shop_b)

    with shop_context(shop_a), pytest.raises(owned.model.DoesNotExist):
        owned.model.objects.get(pk=row_b.pk)


def test_guessed_id_from_another_shop_is_not_found(owned, shop_a, shop_b):
    """Spec 3."""
    row_b = owned.factory(shop=shop_b)

    with shop_context(shop_a), pytest.raises(Http404):
        get_object_or_404(owned.model, pk=row_b.pk)


def test_own_id_is_found(owned, shop_a, shop_b):
    """Spec 3 (control: the same lookup works for the Shop's own row)."""
    row_a = owned.factory(shop=shop_a)
    owned.factory(shop=shop_b)

    with shop_context(shop_a):
        assert owned.model.objects.get(pk=row_a.pk) == row_a
        assert get_object_or_404(owned.model, pk=row_a.pk) == row_a


# --- 4. Filtering on another Shop ---------------------------------------------------------------


def test_filtering_on_another_shop_returns_nothing(owned, shop_a, shop_b):
    """Spec 4."""
    owned.factory(shop=shop_a)
    owned.factory(shop=shop_b)

    with shop_context(shop_a):
        assert list(owned.model.objects.filter(shop=shop_b)) == []


def test_filtering_on_another_shops_id_returns_nothing(owned, shop_a, shop_b):
    """Spec 4."""
    owned.factory(shop=shop_b)

    with shop_context(shop_a):
        assert owned.model.objects.filter(shop_id=shop_b.pk).count() == 0


def test_filtering_on_another_shops_slug_returns_nothing(owned, shop_a, shop_b):
    """Spec 4."""
    owned.factory(shop=shop_b)

    with shop_context(shop_a):
        assert owned.model.objects.filter(shop__slug=shop_b.slug).count() == 0


def test_filtering_on_the_own_shop_still_returns_its_rows(owned, shop_a, shop_b):
    """Spec 4 (control: the scope intersects the filter, so the Shop's own rows still match)."""
    row_a = owned.factory(shop=shop_a)
    owned.factory(shop=shop_b)

    with shop_context(shop_a):
        assert list(owned.model.objects.filter(shop=shop_a)) == [row_a]


# --- 5. Queryset writes stay inside the Shop ----------------------------------------------------


def test_update_of_another_shops_row_changes_nothing(owned, shop_a, shop_b):
    """Spec 5."""
    row_b = owned.factory(shop=shop_b)
    before = getattr(row_b, owned.changed_field)

    with shop_context(shop_a):
        changed = owned.model.objects.filter(pk=row_b.pk).update(**owned.change)

    assert changed == 0
    row_b_after = owned.model.unscoped.get(pk=row_b.pk)
    assert getattr(row_b_after, owned.changed_field) == before


def test_delete_of_another_shops_row_deletes_nothing(owned, shop_a, shop_b):
    """Spec 5."""
    row_b = owned.factory(shop=shop_b)

    with shop_context(shop_a):
        deleted, _per_model = owned.model.objects.filter(pk=row_b.pk).delete()

    assert deleted == 0
    assert owned.model.unscoped.filter(pk=row_b.pk).exists()


def test_update_of_all_rows_only_changes_the_current_shops_rows(owned, shop_a, shop_b):
    """Spec 5."""
    row_a = owned.factory(shop=shop_a)
    row_b = owned.factory(shop=shop_b)
    before_b = getattr(row_b, owned.changed_field)

    with shop_context(shop_a):
        assert owned.model.objects.all().update(**owned.change) == 1

    assert getattr(owned.model.unscoped.get(pk=row_a.pk), owned.changed_field) != getattr(
        row_a, owned.changed_field
    )
    assert getattr(owned.model.unscoped.get(pk=row_b.pk), owned.changed_field) == before_b


def test_delete_of_all_rows_only_deletes_the_current_shops_rows(owned, shop_a, shop_b):
    """Spec 5."""
    row_a = owned.factory(shop=shop_a)
    row_b = owned.factory(shop=shop_b)

    with shop_context(shop_a):
        owned.model.objects.all().delete()

    assert not owned.model.unscoped.filter(pk=row_a.pk).exists()
    assert owned.model.unscoped.filter(pk=row_b.pk).exists()


# --- 6. Creating --------------------------------------------------------------------------------


def test_create_assigns_the_current_shop(owned, shop_a):
    """Spec 6."""
    with shop_context(shop_a):
        row = owned.model.objects.create(**owned.valid_kwargs)

    assert row.shop == shop_a
    assert owned.model.unscoped.get(pk=row.pk).shop_id == shop_a.pk


def test_save_of_a_new_instance_assigns_the_current_shop(owned, shop_a):
    """Spec 6."""
    row = owned.model(**owned.valid_kwargs)

    with shop_context(shop_a):
        row.save()

    assert owned.model.unscoped.get(pk=row.pk).shop_id == shop_a.pk


def test_bulk_create_assigns_the_current_shop(owned, shop_a):
    """Spec 6."""
    rows = [owned.model(**owned.valid_kwargs), owned.model(**owned.valid_kwargs)]

    with shop_context(shop_a):
        owned.model.objects.bulk_create(rows)

    assert owned.model.unscoped.filter(shop=shop_a).count() == 2


def test_creating_with_the_current_shop_given_explicitly_is_allowed(owned, shop_a):
    """Spec 6 (control for spec 7: naming one's own Shop is not cross-Shop access)."""
    with shop_context(shop_a):
        row = owned.model.objects.create(shop=shop_a, **owned.valid_kwargs)

    assert row.shop == shop_a


# --- 7. Creating for another Shop ---------------------------------------------------------------


def test_create_for_another_shop_is_refused_and_writes_nothing(owned, shop_a, shop_b):
    """Spec 7."""
    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        owned.model.objects.create(shop=shop_b, **owned.valid_kwargs)

    assert owned.model.unscoped.count() == 0


def test_save_for_another_shop_is_refused_and_writes_nothing(owned, shop_a, shop_b):
    """Spec 7."""
    row = owned.model(shop=shop_b, **owned.valid_kwargs)

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        row.save()

    assert owned.model.unscoped.count() == 0


def test_bulk_create_for_another_shop_is_refused_and_writes_nothing(owned, shop_a, shop_b):
    """Spec 7."""
    rows = [owned.model(**owned.valid_kwargs), owned.model(shop=shop_b, **owned.valid_kwargs)]

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        owned.model.objects.bulk_create(rows)

    assert owned.model.unscoped.count() == 0


# --- 8. Changing another Shop's object ----------------------------------------------------------


def test_saving_another_shops_instance_is_refused_and_leaves_it_unchanged(owned, shop_a, shop_b):
    """Spec 8."""
    row_b = owned.factory(shop=shop_b)
    before = getattr(row_b, owned.changed_field)
    loaded = owned.model.unscoped.get(pk=row_b.pk)
    setattr(loaded, owned.changed_field, owned.change[owned.changed_field])

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        loaded.save()

    assert getattr(owned.model.unscoped.get(pk=row_b.pk), owned.changed_field) == before


def test_deleting_another_shops_instance_is_refused_and_leaves_it_in_place(owned, shop_a, shop_b):
    """Spec 8."""
    row_b = owned.factory(shop=shop_b)
    loaded = owned.model.unscoped.get(pk=row_b.pk)

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        loaded.delete()

    assert owned.model.unscoped.filter(pk=row_b.pk).exists()


# --- 9. Saving with no context ------------------------------------------------------------------


def test_saving_a_new_instance_with_no_current_shop_raises(owned, shop_a):
    """Spec 9."""
    row = owned.model(shop=shop_a, **owned.valid_kwargs)

    with pytest.raises(NoCurrentShop):
        row.save()

    assert owned.model.unscoped.count() == 0


def test_saving_an_existing_instance_with_no_current_shop_raises(owned, shop_a):
    """Spec 9."""
    row = owned.factory(shop=shop_a)

    with pytest.raises(NoCurrentShop):
        row.save()


# --- 13. Deleting a Shop ------------------------------------------------------------------------


def test_deleting_a_shop_removes_all_its_data_and_leaves_other_shops_alone(shop_a, shop_b, owned):
    """Spec 13 (offboarding, ADR-0008). No current Shop is set while deleting."""
    for _ in range(2):
        owned.factory(shop=shop_a)
    rows_b = [owned.factory(shop=shop_b) for _ in range(2)]

    shop_a.delete()

    assert owned.model.unscoped.filter(shop_id=shop_a.pk).count() == 0
    assert {r.pk for r in owned.model.unscoped.all()} == {r.pk for r in rows_b}
    assert Shop.objects.filter(pk=shop_b.pk).exists()


def test_deleting_a_shop_removes_both_services_and_opening_hours(shop_a, shop_b):
    """Spec 13."""
    from barber.shops.tests.factories import OpeningHoursFactory

    ServiceFactory(shop=shop_a)
    OpeningHoursFactory(shop=shop_a)
    ServiceFactory(shop=shop_b)
    OpeningHoursFactory(shop=shop_b)

    shop_a.delete()

    assert Service.unscoped.count() == 1
    assert OpeningHours.unscoped.count() == 1


# --- Model structure (interfaces in the spec) ---------------------------------------------------


def test_shop_foreign_key_is_not_editable_and_has_no_reverse_accessor(owned, shop_a):
    field = owned.model._meta.get_field("shop")

    assert field.editable is False
    assert field.remote_field.related_name == "+"
    assert not hasattr(shop_a, f"{owned.model._meta.model_name}_set")


# --- Review fix: a row's Shop can never be changed ----------------------------------------------


@pytest.mark.parametrize("field", ["shop", "shop_id"])
def test_queryset_update_cannot_move_rows_to_another_shop(owned, shop_a, shop_b, field):
    row_a = owned.factory(shop=shop_a)
    value = shop_b if field == "shop" else shop_b.pk

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        owned.model.objects.all().update(**{field: value})

    assert owned.model.unscoped.get(pk=row_a.pk).shop_id == shop_a.pk


def test_bulk_update_cannot_move_rows_to_another_shop(owned, shop_a, shop_b):
    row_a = owned.factory(shop=shop_a)
    row_a.shop = shop_b

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        owned.model.objects.bulk_update([row_a], ["shop"])

    assert owned.model.unscoped.get(pk=row_a.pk).shop_id == shop_a.pk


def test_bulk_create_upsert_is_refused(owned, shop_a):
    """An upsert could overwrite another Shop's row on a conflicting unique key."""
    rows = [owned.model(**owned.valid_kwargs)]

    with shop_context(shop_a), pytest.raises(CrossShopAccess):
        owned.model.objects.bulk_create(
            rows, update_conflicts=True, unique_fields=["id"], update_fields=["shop"]
        )

    assert owned.model.unscoped.count() == 0
