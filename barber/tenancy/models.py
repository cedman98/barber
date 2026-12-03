"""ShopOwnedModel: the one base class for every Shop-owned model (ADR-0007, ADR-0009)."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from .context import CrossShopAccess, require_current_shop

SHOP_FIELDS = {"shop", "shop_id"}


def _is_shop_owned_link(field):
    return (
        field.concrete
        and field.many_to_one
        and field.name != "shop"
        and issubclass(field.related_model, ShopOwnedModel)
    )


class ScopedQuerySet(models.QuerySet):
    """The scope limits which rows are touched; these overrides stop a write from moving a row
    to another Shop (``update(shop=B)``) or overwriting another Shop's row (upserts)."""

    def update(self, **kwargs):
        if SHOP_FIELDS & set(kwargs):
            raise CrossShopAccess("A row's Shop can never be changed.")
        self._check_update_links(kwargs)
        return super().update(**kwargs)

    def _check_update_links(self, values):
        """A link set by ``update()`` must point at a row of the current Shop (object or id)."""
        for name, value in values.items():
            field = self.model._meta.get_field(name)
            if not _is_shop_owned_link(field) or value is None:
                continue
            if hasattr(value, "resolve_expression"):
                continue
            shop = require_current_shop()
            if isinstance(value, models.Model):
                same_shop = getattr(value, "shop_id", None) == shop.pk
            else:
                same_shop = field.related_model.objects.filter(pk=value).exists()
            if not same_shop:
                raise CrossShopAccess(
                    f"{self.model.__name__}.{field.name} points at a row of another Shop."
                )

    def bulk_update(self, objs, fields, *args, **kwargs):
        if SHOP_FIELDS & set(fields):
            raise CrossShopAccess("A row's Shop can never be changed.")
        objs = list(objs)
        names = set(fields)
        if objs:
            shop = require_current_shop()
            for obj in objs:
                obj._check_links_to_other_shop_owned_rows(shop, only=names)
        return super().bulk_update(objs, fields, *args, **kwargs)

    def bulk_create(self, objs, *args, **kwargs):
        if kwargs.get("update_conflicts"):
            # An upsert could overwrite another Shop's row on a conflicting unique key.
            raise CrossShopAccess("bulk_create(update_conflicts=True) is not allowed.")
        shop = require_current_shop()
        objs = list(objs)
        # Check every row before writing anything.
        for obj in objs:
            if obj.shop_id is not None and obj.shop_id != shop.pk:
                raise CrossShopAccess("Cannot create rows for another Shop.")
            obj._check_links_to_other_shop_owned_rows(shop)
        for obj in objs:
            if obj.shop_id is None:
                obj.shop = shop
        return super().bulk_create(objs, *args, **kwargs)


class ScopedManager(models.Manager.from_queryset(ScopedQuerySet)):
    """Fails closed with no current Shop, otherwise limits every query to the current Shop."""

    def get_queryset(self):
        shop = require_current_shop()
        return super().get_queryset().filter(shop=shop)


class ShopOwnedModel(models.Model):
    shop = models.ForeignKey(
        "shops.Shop",
        on_delete=models.CASCADE,
        editable=False,
        related_name="+",
        verbose_name=_("Shop"),
    )

    # Declared first and named in Meta, so it is the default manager.
    objects = ScopedManager()
    # Escape hatch: only for tenancy internals, migrations and tests (architecture-guard test).
    unscoped = models.Manager()  # noqa: DJ012

    class Meta:
        abstract = True
        default_manager_name = "objects"

    def save(self, *args, **kwargs):
        shop = self._check_shop_for_write()
        self._check_links_to_other_shop_owned_rows(shop)
        if self.shop_id is None:
            self.shop = shop
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._check_shop_for_write()
        return super().delete(*args, **kwargs)

    def _check_links_to_other_shop_owned_rows(self, shop, only=None):
        """A foreign key to another Shop-owned row must point at a row of the same Shop.

        Django follows such links with its unscoped base manager (ADR-0009), so the check is made
        when the row is written. A target that is not loaded is looked up through the scoped
        manager, which only finds rows of the current Shop. ``only`` limits the check to fields
        with those names (or attnames).
        """
        for field in self._meta.concrete_fields:
            if field.name == "shop" or not field.many_to_one:
                continue
            if not issubclass(field.related_model, ShopOwnedModel):
                continue
            if only is not None and not {field.name, field.attname} & only:
                continue
            target_id = getattr(self, field.attname)
            if target_id is None:
                continue
            target = field.get_cached_value(self, default=None)
            if target is not None:
                same_shop = target.shop_id == shop.pk
            else:
                same_shop = field.related_model.objects.filter(pk=target_id).exists()
            if not same_shop:
                raise CrossShopAccess(
                    f"{type(self).__name__}.{field.name} points at a row of another Shop."
                )

    def _check_shop_for_write(self):
        shop = require_current_shop()
        if self.shop_id is not None and self.shop_id != shop.pk:
            raise CrossShopAccess(f"{type(self).__name__} belongs to another Shop.")
        return shop
