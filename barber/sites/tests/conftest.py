import datetime
from decimal import Decimal

import pytest

from barber.shops.tests.factories import OpeningHoursFactory, ServiceFactory


@pytest.fixture
def site_a(shop_a):
    """Kiezschnitt with its own design, Services (one without an English name) and hours."""
    shop_a.design = "kiezschnitt"
    shop_a.save()
    ServiceFactory(
        shop=shop_a, name_de="Kiezschnitt Haarschnitt", name_en="Kiez Haircut",
        default_price=Decimal("25.00"),
    )  # fmt: skip
    ServiceFactory(shop=shop_a, name_de="Nur Deutsch", name_en="", default_price=Decimal("12.50"))
    OpeningHoursFactory(shop=shop_a, weekday=2, opens=datetime.time(9), closes=datetime.time(13))
    OpeningHoursFactory(shop=shop_a, weekday=2, opens=datetime.time(14), closes=datetime.time(18))
    OpeningHoursFactory(shop=shop_a, weekday=0, opens=datetime.time(9), closes=datetime.time(17))
    OpeningHoursFactory(shop=shop_a, weekday=6, opens=datetime.time(10), closes=datetime.time(12))
    return shop_a


@pytest.fixture
def site_b(shop_b):
    shop_b.design = "fadenlicht"
    shop_b.save()
    ServiceFactory(
        shop=shop_b, name_de="Fadenlicht Rasur", name_en="Thread Shave",
        default_price=Decimal("30.00"),
    )  # fmt: skip
    OpeningHoursFactory(shop=shop_b, weekday=1, opens=datetime.time(10), closes=datetime.time(19))
    return shop_b


def get(client, host, path="/"):
    return client.get(path, HTTP_HOST=host)
