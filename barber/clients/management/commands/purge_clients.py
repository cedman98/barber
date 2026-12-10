"""Delete Clients nobody has booked for 24 months, in every Shop (clients spec, section 7).

Meant to run daily (cron or similar). Safe to run repeatedly.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from barber.clients import retention
from barber.shops.models import Shop
from barber.tenancy.context import shop_context


class Command(BaseCommand):
    help = "Delete Clients with no Appointment in 24 months (and their Notes), in every Shop."

    def handle(self, *args, **options):
        now = timezone.now()
        total = 0
        for shop in Shop.objects.all():
            with shop_context(shop):
                total += retention.purge(now=now)
        self.stdout.write(f"Deleted {total} Clients.")
