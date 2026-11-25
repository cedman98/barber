"""Create two demo Shops on local domains, for development only. Safe to run repeatedly."""

import datetime
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from barber.shops.models import OpeningHours, Service, Shop, ShopDomain
from barber.tenancy.context import shop_context

T = datetime.time
MON, TUE, WED, THU, FRI, SAT, SUN = range(7)

DEMO_SHOPS = [
    {
        "name": "Kiezschnitt",
        "slug": "kiezschnitt",
        "domains": [("kiezschnitt.localhost", True), ("www.kiezschnitt.localhost", False)],
        # (name_de, name_en, price, minutes)
        "services": [
            ("Haarschnitt", "Haircut", "25.00", 30),
            ("Bartpflege", "Beard trim", "15.00", 20),
            ("Haarschnitt und Bart", "Haircut and beard", "37.50", 50),
            ("Rasur", "Hot towel shave", "22.00", 30),
        ],
        "hours": [
            (MON, T(9), T(18)),
            (TUE, T(9), T(18)),
            (WED, T(9), T(13)),  # lunch break on Wednesday
            (WED, T(14), T(18)),
            (THU, T(9), T(20)),
            (FRI, T(9), T(20)),
            (SAT, T(10), T(16)),
        ],
    },
    {
        "name": "Fadenlicht",
        "slug": "fadenlicht",
        "domains": [("fadenlicht.localhost", True)],
        "services": [
            ("Herrenschnitt", "Men's cut", "32.00", 40),
            ("Kinderschnitt", "Child's cut", "18.00", 25),
            ("Bart formen", "Beard shaping", "19.50", 20),
        ],
        "hours": [
            (TUE, T(10), T(19)),
            (WED, T(10), T(19)),
            (THU, T(10), T(19)),
            (FRI, T(10), T(19)),
            (SAT, T(9), T(15)),
        ],
    },
]

URLS = [
    "http://kiezschnitt.localhost:8000/",
    "http://kiezschnitt.localhost:8000/en/",
    "http://fadenlicht.localhost:8000/",
    "http://admin.localhost:8000/admin/",
]


class Command(BaseCommand):
    help = "Create or update two demo Shops (development only)."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG enabled (development only).")

        for spec in DEMO_SHOPS:
            self._seed_shop(spec)
        self._seed_operator()

        self.stdout.write("Demo Shops are ready:")
        for url in URLS:
            self.stdout.write(f"  {url}")
        self.stdout.write("(If you run on another port, set WEB_PORT and use it in these URLs.)")
        self.stdout.write("Operator login: demo / demo")

    def _seed_shop(self, spec):
        shop, _ = Shop.objects.update_or_create(
            slug=spec["slug"], defaults={"name": spec["name"], "design": spec["slug"]}
        )
        for domain, is_primary in spec["domains"]:
            ShopDomain.objects.update_or_create(
                domain=domain, defaults={"shop": shop, "is_primary": is_primary}
            )
        with shop_context(shop):
            for name_de, name_en, price, minutes in spec["services"]:
                Service.objects.update_or_create(
                    name_de=name_de,
                    defaults={
                        "name_en": name_en,
                        "default_price": Decimal(price),
                        "default_duration_minutes": minutes,
                    },
                )
            for weekday, opens, closes in spec["hours"]:
                OpeningHours.objects.update_or_create(
                    weekday=weekday, opens=opens, defaults={"closes": closes}
                )

    def _seed_operator(self):
        user_model = get_user_model()
        if not user_model.objects.filter(username="demo").exists():
            user_model.objects.create_superuser(
                username="demo", email="demo@example.com", password="demo"
            )
