"""Factories for Shops and Shop-owned data.

Shop-owned objects can only be created inside ``shop_context(shop)`` (the default manager fails
closed), so the factories below enter the context themselves. Pass ``shop=...`` explicitly.
"""

import datetime
from decimal import Decimal

import factory

from barber.shops.models import OpeningHours, Service, Shop, ShopDomain
from barber.tenancy.context import shop_context


class ShopFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Shop

    name = factory.Sequence(lambda n: f"Testshop {n}")
    slug = factory.Sequence(lambda n: f"testshop-{n}")


class ShopDomainFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ShopDomain

    shop = factory.SubFactory(ShopFactory)
    domain = factory.Sequence(lambda n: f"testshop-{n}.localhost")
    is_primary = False


class ShopOwnedFactory(factory.django.DjangoModelFactory):
    """Creates the row inside the given Shop's context; the Shop is assigned by the context."""

    class Meta:
        abstract = True

    shop = factory.SubFactory(ShopFactory)

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        shop = kwargs.pop("shop")
        with shop_context(shop):
            return super()._create(model_class, *args, **kwargs)


class ServiceFactory(ShopOwnedFactory):
    class Meta:
        model = Service

    name_de = factory.Sequence(lambda n: f"Haarschnitt {n}")
    name_en = factory.Sequence(lambda n: f"Haircut {n}")
    description_de = ""
    description_en = ""
    default_price = Decimal("25.00")
    default_duration_minutes = 30


class OpeningHoursFactory(ShopOwnedFactory):
    class Meta:
        model = OpeningHours

    weekday = factory.Sequence(lambda n: n % 7)
    opens = datetime.time(9, 0)
    closes = datetime.time(18, 0)


def service_kwargs(**overrides):
    """Valid field values for a new Service, without a Shop."""
    values = {
        "name_de": "Bartpflege",
        "name_en": "Beard trim",
        "default_price": Decimal("15.00"),
        "default_duration_minutes": 20,
    }
    return values | overrides


def opening_hours_kwargs(**overrides):
    """Valid field values for new OpeningHours, without a Shop."""
    values = {"weekday": 2, "opens": datetime.time(10, 0), "closes": datetime.time(19, 0)}
    return values | overrides
