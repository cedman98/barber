"""Retry Messages that failed to send, in every Shop (clients spec, section 5).

Meant to run every few minutes (cron or similar). A Message is tried at most 5 times.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from barber import notifications
from barber.shops.models import Shop
from barber.tenancy.context import shop_context


class Command(BaseCommand):
    help = "Retry Messages that failed to send, in every Shop."

    def handle(self, *args, **options):
        now = timezone.now()
        total = 0
        for shop in Shop.objects.all():
            with shop_context(shop):
                total += notifications.retry_failed(now=now)
        self.stdout.write(f"Retried {total} Messages.")
