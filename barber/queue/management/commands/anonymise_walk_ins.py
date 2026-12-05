"""Blank the names of Walk-ins added more than 30 days ago, for every Shop (queue spec, section 7).

Meant to run daily (cron or similar). Safe to run repeatedly.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from barber.queue import walk_ins
from barber.shops.models import Shop
from barber.tenancy.context import shop_context


class Command(BaseCommand):
    help = "Blank the names of Walk-ins older than 30 days, in every Shop."

    def handle(self, *args, **options):
        now = timezone.now()
        total = 0
        for shop in Shop.objects.all():
            with shop_context(shop):
                total += walk_ins.anonymise(now=now)
        self.stdout.write(f"Anonymised {total} Walk-in names.")
