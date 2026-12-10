"""Send the Reminders that are due, in every Shop (clients spec, section 5).

Meant to run hourly (cron or similar). Safe to run repeatedly: an Appointment is reminded once.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from barber.notifications import appointments
from barber.shops.models import Shop
from barber.tenancy.context import shop_context


class Command(BaseCommand):
    help = "Send Reminders for Appointments starting in about 24 hours, in every Shop."

    def handle(self, *args, **options):
        now = timezone.now()
        total = 0
        for shop in Shop.objects.all():
            with shop_context(shop):
                total += appointments.send_reminders(now=now)
        self.stdout.write(f"Sent {total} Reminders.")
