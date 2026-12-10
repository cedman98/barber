"""Create two demo Shops on local domains, for development only. Safe to run repeatedly.

Kiezschnitt is a fictional Booking Plan Shop with Barbers, a Rota, a Closure, an Absence, Clients,
Appointments, Walk-ins and a Counter Login. Fadenlicht stays a Site Plan Shop.
"""

import contextlib
import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone, translation

from barber.booking import availability
from barber.booking.availability import Rule
from barber.booking.models import Absence, Appointment, Closure, RotaInterval, RotaPattern
from barber.clients import retention
from barber.clients.models import Client, ClientNote, ManageLink
from barber.counter.models import CounterLogin
from barber.notifications.models import Message
from barber.queue import walk_ins
from barber.queue.models import WalkIn
from barber.shops.models import (
    Barber,
    BarberServiceOverride,
    OpeningHours,
    Service,
    Shop,
    ShopDomain,
)
from barber.tenancy.context import shop_context

T = datetime.time
MON, TUE, WED, THU, FRI, SAT, SUN = range(7)

DEMO_SHOPS = [
    {
        "name": "Kiezschnitt",
        "slug": "kiezschnitt",
        "plan": Shop.Plan.BOOKING,
        "phone": "+49 1500 000 000",
        "address": "Beispielstrasse 1, 10999 Berlin (fictional)",
        "domains": [("kiezschnitt.localhost", True), ("www.kiezschnitt.localhost", False)],
        # (name_de, name_en, price, minutes)
        "services": [
            ("Haarschnitt", "Haircut", "25.00", 30),
            ("Bartpflege", "Beard trim", "15.00", 20),
            ("Haarschnitt und Bart", "Haircut and beard", "37.50", 50),
            ("Rasur", "Hot towel shave", "22.00", 30),
            ("Färben", "Colour", "45.00", 60),
        ],
        # Services that Clients cannot book online (Staff Entry only), by German name.
        "staff_entry_only": {"Färben"},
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
        "plan": Shop.Plan.SITE,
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

# The demo Shop with the whole Booking Plan.
BOOKING_DEMO_SLUG = "kiezschnitt"
BOOKING_DEMO_HOST = "kiezschnitt.localhost"
COUNTER_PASSWORD = "kiezschnitt-demo"  # dev only: this command refuses to run without DEBUG

BARBERS = ["Ali", "Ben", "Cem"]  # Display Order 1, 2, 3
ROTA_STARTS_ON = datetime.date(2024, 1, 1)
LUNCH = (T(12), T(13))  # Ben's break, wherever the Opening Hours run through it

# (name, channel, language, Client Note). Clearly fake data: the phone is +49 1500 000 000n (n is
# the position in the list, from 1) and the email is <first name>@example.org.
CLIENTS = [
    ("Demo Anja Beispiel", "sms", "de", "Prefers the chair by the window."),
    ("Demo Bernd Muster", "email", "de", "Short on the sides, longer on top."),
    ("Demo Chiara Test", "sms", "en", "Speaks English; likes a quiet appointment."),
    ("Demo Dieter Probe", "email", "de", "Sensitive skin; ask before using aftershave."),
    ("Demo Emre Fiktiv", "sms", "de", "Regular, comes every four weeks."),
    ("Demo Fiona Platzhalter", "email", "en", "Usually brings a photo of the haircut."),
    ("Demo Gero Beispiel", "sms", "de", "Likes a hot towel at the end."),
    ("Demo Hanna Muster", "sms", "de", "Colour: keep the same shade as last time."),
]

# Appointments after today: (days ahead, how, Barber, Service, Client number, local time or Slot
# number, Appointment Note). "online" takes the n-th free Slot of the day (Barber None: any
# Barber); "staff" is a Staff Entry at the local time. What does not fit is skipped.
UPCOMING = [
    (1, "online", "Ben", "Haarschnitt", 5, 2, "Demo: first visit."),
    (1, "staff", "Ali", "Bartpflege", 6, T(11, 0), ""),
    (2, "online", None, "Rasur", 0, 3, ""),
    (2, "staff", "Cem", "Haarschnitt und Bart", 7, T(15, 0), "Demo: phoned the Shop."),
    (3, "online", "Ali", "Haarschnitt", 1, 1, ""),
    (3, "staff", "Ben", "Färben", 2, T(10, 0), ""),
    (4, "online", None, "Haarschnitt und Bart", 3, 4, ""),
    (4, "staff", "Cem", "Bartpflege", 4, T(14, 30), ""),
    (5, "online", "Cem", "Haarschnitt", 4, 2, ""),
    (5, "staff", "Ali", "Rasur", 0, T(12, 0), ""),
    (6, "online", "Ben", "Bartpflege", 6, 3, ""),
    (6, "staff", "Cem", "Haarschnitt", 1, T(11, 30), ""),
    (7, "online", None, "Haarschnitt", 2, 5, ""),
    (7, "staff", "Ben", "Haarschnitt und Bart", 3, T(16, 0), ""),
]  # fmt: skip

# The warnings that make a Staff Entry not worth showing in a demo.
UNFITTING = {
    Rule.OUTSIDE_ROTA,
    Rule.OUTSIDE_OPENING_HOURS,
    Rule.CLOSURE,
    Rule.ABSENCE,
    Rule.NOT_OFFERED,
}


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
        for url in self._urls():
            self.stdout.write(f"  {url}")
        self.stdout.write("(If you run on another port, set WEB_PORT and use it in these URLs.)")
        self.stdout.write("Operator login: demo / demo")
        self.stdout.write(f"Counter Login of Kiezschnitt: {COUNTER_PASSWORD}")

    def _urls(self):
        base = f"http://{BOOKING_DEMO_HOST}:8000"
        with translation.override("de"):
            booking = reverse("booking:services", urlconf="config.urls_shop")
            counter = reverse("counter:login", urlconf="config.urls_shop")
        return [
            f"{base}/  (Site and booking link)",
            f"{base}/en/",
            f"{base}{booking}  (booking start)",
            f"{base}{counter}  (Counter Screen login)",
            "http://fadenlicht.localhost:8000/",
            "http://admin.localhost:8000/admin/",
        ]

    def _seed_shop(self, spec):
        shop, _ = Shop.objects.update_or_create(
            slug=spec["slug"],
            defaults={
                "name": spec["name"],
                "design": spec["slug"],
                "plan": spec["plan"],
                "phone": spec.get("phone", ""),
                "address": spec.get("address", ""),
            },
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
                        "staff_entry_only": name_de in spec.get("staff_entry_only", ()),
                    },
                )
            for weekday, opens, closes in spec["hours"]:
                OpeningHours.objects.update_or_create(
                    weekday=weekday, opens=opens, defaults={"closes": closes}
                )
            if shop.slug == BOOKING_DEMO_SLUG:
                self._seed_booking(shop)

    def _seed_operator(self):
        user_model = get_user_model()
        if not user_model.objects.filter(username="demo").exists():
            user_model.objects.create_superuser(
                username="demo", email="demo@example.com", password="demo"
            )

    # --- The Booking Plan demo Shop ----------------------------------------------------------

    def _seed_booking(self, shop):
        """Barbers, Rota, Closure, Absence, Clients, Appointments, Walk-ins and a Counter Login.
        Runs inside ``shop_context(shop)``. Re-running replaces the demo Appointments, Walk-ins
        and Clients rather than duplicating them."""
        now = timezone.now()
        zone = ZoneInfo(shop.time_zone)
        today = now.astimezone(zone).date()
        barbers = self._seed_barbers()
        self._seed_rota(barbers)
        self._seed_closure_and_absence(zone, today, barbers["Cem"])
        self._clear_demo_data()
        clients = self._seed_clients()
        self._seed_appointments(now, zone, today, barbers, clients)
        self._seed_walk_ins(now, barbers)
        login, _ = CounterLogin.objects.get_or_create(shop=shop)
        login.set_password(COUNTER_PASSWORD)
        login.save()

    def _seed_barbers(self):
        barbers = {}
        for order, name in enumerate(BARBERS, start=1):
            barber, _ = Barber.objects.update_or_create(
                name=name, defaults={"display_order": order}
            )
            barbers[name] = barber
        # Ben charges more for a Haircut and takes longer; Cem does not offer Shaves.
        BarberServiceOverride.objects.update_or_create(
            barber=barbers["Ben"],
            service=Service.objects.get(name_de="Haarschnitt"),
            defaults={"offered": True, "price": Decimal("30.00"), "duration_minutes": 40},
        )
        BarberServiceOverride.objects.update_or_create(
            barber=barbers["Cem"],
            service=Service.objects.get(name_de="Rasur"),
            defaults={"offered": False, "price": None, "duration_minutes": None},
        )
        return barbers

    def _seed_rota(self, barbers):
        hours = list(OpeningHours.objects.all())
        for name, barber in barbers.items():
            pattern, _ = RotaPattern.objects.get_or_create(barber=barber, starts_on=ROTA_STARTS_ON)
            RotaInterval.objects.filter(pattern=pattern).delete()
            for opening in hours:
                if name == "Ali" and opening.weekday == MON:
                    continue  # Ali's day off
                if name == "Ben" and opening.opens < LUNCH[0] and opening.closes > LUNCH[1]:
                    spans = [(opening.opens, LUNCH[0]), (LUNCH[1], opening.closes)]
                else:
                    spans = [(opening.opens, opening.closes)]
                for start, end in spans:
                    RotaInterval.objects.create(
                        pattern=pattern, weekday=opening.weekday, start=start, end=end
                    )

    def _seed_closure_and_absence(self, zone, today, cem):
        one_day = datetime.timedelta(days=1)

        def midnight(day):
            return datetime.datetime.combine(day, T(0), tzinfo=zone)

        # A fictional public holiday: the first Tuesday to Friday at least ten days ahead.
        holiday = today + datetime.timedelta(days=10)
        while holiday.weekday() not in (TUE, WED, THU, FRI):
            holiday += one_day
        Closure.objects.all().delete()
        Closure.objects.create(starts_at=midnight(holiday), ends_at=midnight(holiday + one_day))
        # Cem is off for one day next week: the Wednesday of the next calendar week.
        next_monday = today + datetime.timedelta(days=7 - today.weekday())
        off = next_monday + datetime.timedelta(days=2)
        Absence.objects.all().delete()
        Absence.objects.create(barber=cem, starts_at=midnight(off), ends_at=midnight(off + one_day))

    def _clear_demo_data(self):
        WalkIn.objects.all().delete()
        Message.objects.all().delete()
        ManageLink.objects.all().delete()
        Appointment.objects.all().delete()
        for client in Client.objects.all():
            retention.delete_client(client)

    def _seed_clients(self):
        clients = []
        for number, (name, channel, language, note) in enumerate(CLIENTS, start=1):
            client = Client.objects.create(
                name=name,
                phone=f"+49 1500 000 {number:04d}",
                email=f"{name.split()[1].lower()}@example.org",
                channel=channel,
                language=language,
                phone_verified=True,
            )
            ClientNote.objects.create(client=client, text=note)
            clients.append(client)
        return clients

    def _seed_appointments(self, now, zone, today, barbers, clients):
        def service(name):
            return Service.objects.get(name_de=name)

        def staff(barber, service_name, start, client, note=""):
            """A Staff Entry, unless it does not fit. Returns the Appointment or None."""
            chosen = service(service_name)
            start = start.astimezone(datetime.UTC)
            try:
                if availability.staff_warnings(chosen, barber, start, now=now) & UNFITTING:
                    return None
                booking = availability.book_by_staff(
                    chosen, barber, start, now=now, note=note, client=client
                )
            except availability.DoubleBooking:
                return None
            return booking.appointment

        def online(day, barber, service_name, number, client, note=""):
            """An online booking at the n-th free Slot of the day, if there is one."""
            chosen = service(service_name)
            free = availability.slots(chosen, day, barber=barber, now=now)
            if not free:
                return None
            start = free[min(number, len(free)) - 1]
            try:
                return availability.book_online(
                    chosen, start, barber, now=now, note=note, client=client
                )
            except availability.SlotTaken:
                return None

        def on_grid(moment, up):
            step = 15 * 60
            seconds = int(moment.timestamp())
            seconds = (seconds + step - 1) // step * step if up else seconds // step * step
            return datetime.datetime.fromtimestamp(seconds, datetime.UTC)

        hour = datetime.timedelta(hours=1)
        # Earlier today: one Completed, and one still Booked (it needs an outcome).
        done = staff(barbers["Ali"], "Haarschnitt", on_grid(now - 2.5 * hour, up=False), clients[0])
        if done is not None:
            availability.record_outcome(done, Appointment.Status.COMPLETED, now=now)
        staff(
            barbers["Ben"],
            "Haarschnitt",
            on_grid(now - 2 * hour, up=False),
            clients[1],
            "Demo: waiting for an outcome.",
        )
        # Later today: one online, two Staff Entries.
        online(today, barbers["Ali"], "Haarschnitt", 2, clients[2])
        staff(
            barbers["Cem"],
            "Haarschnitt und Bart",
            on_grid(now + 1.5 * hour, up=True),
            clients[3],
            "Demo: wants the beard shorter.",
        )
        staff(barbers["Ben"], "Färben", on_grid(now + 3 * hour, up=True), clients[4])
        # The next seven days.
        for ahead, how, name, service_name, who, when, note in UPCOMING:
            day = today + datetime.timedelta(days=ahead)
            barber = barbers.get(name)
            if how == "online":
                online(day, barber, service_name, when, clients[who], note)
            else:
                start = datetime.datetime.combine(day, when, tzinfo=zone)
                staff(barber, service_name, start, clients[who], note)

    def _seed_walk_ins(self, now, barbers):
        beard = Service.objects.get(name_de="Bartpflege")
        haircut = Service.objects.get(name_de="Haarschnitt")
        in_the_chair = walk_ins.add("Demo Walk-in Jonas", barbers["Cem"], beard, now=now)
        with contextlib.suppress(walk_ins.SqueezeIn, walk_ins.BarberBusy):  # else it stays Waiting
            walk_ins.start(in_the_chair, now=now)
        walk_ins.add("Demo Walk-in Karl", barbers["Ali"], haircut, now=now)
        walk_ins.add("Demo Walk-in Lena", barbers["Ben"], haircut, now=now)
