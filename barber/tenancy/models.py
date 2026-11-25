"""ShopOwnedModel: the one base class for every Shop-owned model (ADR-0007, ADR-0009)."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from .context import CrossShopAccess, require_current_shop

SHOP_FIELDS = {"shop", "shop_id"}


class ScopedQuerySet(models.QuerySet):
    """The scope limits which rows are touched; these overrides stop a write from moving a row
    to another Shop (``update(shop=B)``) or overwriting another Shop's row (upserts)."""

    def update(self, **kwargs):
        if SHOP_FIELDS & set(kwargs):
            raise CrossShopAccess("A row's Shop can never be changed.")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, *args, **kwargs):
        if SHOP_FIELDS & set(fields):
            raise CrossShopAccess("A row's Shop can never be changed.")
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
        if self.shop_id is None:
            self.shop = shop
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._check_shop_for_write()
        return super().delete(*args, **kwargs)

    def _check_shop_for_write(self):
        shop = require_current_shop()
        if self.shop_id is not None and self.shop_id != shop.pk:
            raise CrossShopAccess(f"{type(self).__name__} belongs to another Shop.")
        return shop
