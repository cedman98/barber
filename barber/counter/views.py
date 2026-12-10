"""The Counter Screen: login, the day, Staff Entries and Appointments (docs/specs/counter.md).

Thin views over ``barber.booking.availability``. Time always comes from ``clock.now()`` so tests
can move it.
"""

import datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from barber.booking import availability, clock
from barber.booking.models import Appointment
from barber.booking_site.common import booking_plan_only
from barber.booking_site.limits import client_ip
from barber.clients.models import Client

from . import access
from .common import ISO_DATE, local_date, parse_day, render_page, start_of, zone_of
from .forms import EntryForm, WhenForm
from .models import CounterLogin
from .search import search_clients

ONE_DAY = datetime.timedelta(days=1)
Status = Appointment.Status
OUTCOMES = (Status.COMPLETED, Status.NO_SHOW)
CORRECTIONS = (Status.COMPLETED, Status.NO_SHOW, Status.BOOKED)

TAKEN = gettext_lazy("The Barber already has an Appointment at that time.")
NO_SUCH_TIME = gettext_lazy("That time does not exist that day (the clocks go forward).")


# --- Login --------------------------------------------------------------------------------------


@booking_plan_only
@never_cache
def login(request):
    shop, now, ip = request.shop, clock.now(), client_ip(request)
    context = {}
    if request.method == "POST":
        if access.is_locked(shop, ip, now):
            return render_page(request, "counter/login.html", {"locked": True}, status=429)
        login_row = CounterLogin.objects.first()
        if login_row is not None and login_row.check_password(request.POST.get("password", "")):
            access.forget_wrong_passwords(shop, ip)
            access.log_in(request)
            return redirect("counter:today")
        access.count_wrong_password(shop, ip, now)
        context["wrong"] = True
    elif access.is_logged_in(request):
        return redirect("counter:today")
    return render_page(request, "counter/login.html", context)


@access.counter_only
@require_POST
def logout(request):
    access.log_out(request)
    return redirect("counter:login")


# --- Helpers ------------------------------------------------------------------------------------


def day_url(day):
    return f"{reverse('counter:today')}?date={day.strftime(ISO_DATE)}"


def safe_next(request, default):
    """Where to go after an action: the page it was sent from if that is one of ours."""
    target = request.POST.get("next", "")
    if target.startswith("/") and url_has_allowed_host_and_scheme(target, allowed_hosts=None):
        return target
    return default


def appointment_or_404(pk):
    return get_object_or_404(
        Appointment.objects.select_related("barber", "service", "client"), pk=pk
    )


# --- The day ------------------------------------------------------------------------------------


def _columns_context(request, day, now):
    today = local_date(now, request.shop)
    return {
        "day": day,
        "is_past": day < today,
        "previous_day": day - ONE_DAY,
        "next_day": day + ONE_DAY,
        "columns": availability.day_view(day, now=now),
    }


@access.counter_only
def today(request):
    now, shop = clock.now(), request.shop
    today_ = local_date(now, shop)
    day = parse_day(request.GET.get("date"), today_)
    context = _columns_context(request, day, now)
    context.update(
        is_today=day == today_,
        affected_count=len(availability.affected_appointments(now=now)),
        needs_outcome_count=len(availability.needs_outcome(now=now)),
    )
    return render_page(request, "counter/today.html", context)


@access.counter_only
def today_columns(request):
    now = clock.now()
    day = parse_day(request.GET.get("date"), local_date(now, request.shop))
    return render_page(request, "counter/_columns.html", _columns_context(request, day, now))


# --- Staff Entry --------------------------------------------------------------------------------


def _warning_labels(warnings):
    return [rule.label for rule in availability.Rule if rule in warnings]


def _hidden(form, names):
    return [(name, form[name].value() or "") for name in names]


ENTRY_FIELDS = ["service", "barber", "date", "time", "client", "name", "phone", "note"]


def _entry_page(request, form, now, *, warnings=None, searched=False, existing=None):
    selected = form["client"].value()
    query = (request.POST.get("q") or request.GET.get("q") or "").strip()
    context = {
        "form": form,
        "warnings": _warning_labels(warnings) if warnings else [],
        "hidden": _hidden(form, ENTRY_FIELDS),
        "query": query,
        "searched": searched,
        "existing_client": existing,
        "client_options": _client_options(query, selected),
    }
    return render_page(request, "counter/entry.html", context)


def _client_options(query, selected_pk):
    """The Clients staff can pick: those matching the search, and the one already chosen."""
    clients = list(search_clients(query)) if query else []
    if selected_pk and not any(str(client.pk) == str(selected_pk) for client in clients):
        clients = [*Client.objects.filter(pk=selected_pk), *clients]
    return clients


def _client_of(data):
    """The Client of a valid entry: the chosen one, one found by phone, a new one, or None."""
    if data["client"]:
        return data["client"]
    if not data.get("phone"):
        return None
    return _existing_client(data) or Client.objects.create(name=data["name"], phone=data["phone"])


def _existing_client(data):
    """The Client that a new name and phone typed into an entry turn out to be, if the phone is
    known."""
    if data["client"] or not data.get("phone"):
        return None
    return Client.objects.filter(phone=data["phone"]).first()


@access.counter_only
def entry_new(request):
    now, shop = clock.now(), request.shop
    today_ = local_date(now, shop)
    if request.method != "POST":
        initial = {"date": today_, **request.GET.dict()}
        return _entry_page(request, EntryForm(initial=initial, today=today_), now)
    if "find" in request.POST:  # only look for a Client: nothing is checked or saved
        form = EntryForm(initial=request.POST.dict(), today=today_)
        return _entry_page(request, form, now, searched=True)

    form = EntryForm(request.POST, today=today_)
    if not form.is_valid():
        return _entry_page(request, form, now)
    data = form.cleaned_data
    start = start_of(data["date"], data["time"], shop)
    if start is None:
        form.add_error("time", NO_SUCH_TIME)
        return _entry_page(request, form, now)
    try:
        warnings = availability.staff_warnings(data["service"], data["barber"], start, now=now)
        if warnings and request.POST.get("confirm") != "1":
            existing = _existing_client(data)
            return _entry_page(request, form, now, warnings=warnings, existing=existing)
        with transaction.atomic():  # a refused entry leaves no new Client behind
            availability.book_by_staff(
                data["service"],
                data["barber"],
                start,
                now=now,
                note=data["note"],
                client=_client_of(data),
            )
    except availability.DoubleBooking:
        form.add_error(None, TAKEN)
        return _entry_page(request, form, now)
    messages.success(request, _("The Appointment was saved."))
    return redirect(day_url(data["date"]))


# --- One Appointment ----------------------------------------------------------------------------


@access.counter_only
def appointment(request, pk):
    now = clock.now()
    appointment = appointment_or_404(pk)
    context = {
        "appointment": appointment,
        "booked": appointment.status == Status.BOOKED,
        "started": appointment.starts_at <= now,
        "can_correct": availability.may_correct_outcome(appointment, now),
        "day": local_date(appointment.starts_at, request.shop),
    }
    return render_page(request, "counter/appointment.html", context)


@access.counter_only
def reschedule(request, pk):
    now, shop = clock.now(), request.shop
    appointment = appointment_or_404(pk)
    context = {"appointment": appointment, "booked": appointment.status == Status.BOOKED}
    if not context["booked"]:
        return render_page(request, "counter/reschedule.html", context)

    if request.method != "POST":
        local = appointment.starts_at.astimezone(zone_of(shop))
        form = WhenForm(initial={"date": local.date(), "time": local.time()})
        return render_page(request, "counter/reschedule.html", {**context, "form": form})

    form = WhenForm(request.POST)
    if form.is_valid():
        start = start_of(form.cleaned_data["date"], form.cleaned_data["time"], shop)
        if start is None:
            form.add_error("time", NO_SUCH_TIME)
            return render_page(request, "counter/reschedule.html", {**context, "form": form})
        try:
            warnings = availability.staff_warnings(
                appointment.service, appointment.barber, start, now=now, ignoring=appointment
            )
            if warnings and request.POST.get("confirm") != "1":
                context.update(
                    warnings=_warning_labels(warnings), hidden=_hidden(form, ["date", "time"])
                )
            else:
                availability.reschedule(appointment, start, by_staff=True, now=now)
                messages.success(request, _("The Appointment was moved."))
                return redirect("counter:appointment", pk=appointment.pk)
        except availability.DoubleBooking:
            form.add_error(None, TAKEN)
        except availability.NotBooked:
            messages.error(request, _("Only a Booked Appointment can be changed."))
            return redirect("counter:appointment", pk=appointment.pk)
    return render_page(request, "counter/reschedule.html", {**context, "form": form})


@access.counter_only
@require_POST
def cancel(request, pk):
    appointment = appointment_or_404(pk)
    try:
        availability.cancel(appointment, by_staff=True, now=clock.now())
    except availability.NotBooked:
        messages.error(request, _("Only a Booked Appointment can be cancelled."))
        return redirect("counter:appointment", pk=appointment.pk)
    messages.success(request, _("The Appointment was cancelled."))
    return redirect(safe_next(request, day_url(local_date(appointment.starts_at, request.shop))))


def _outcome_from(request, allowed):
    try:
        outcome = Status(request.POST.get("outcome"))
    except ValueError:
        return None
    return outcome if outcome in allowed else None


@access.counter_only
@require_POST
def outcome(request, pk):
    appointment = appointment_or_404(pk)
    chosen = _outcome_from(request, OUTCOMES)
    if chosen is None:
        messages.error(request, _("Choose Completed or No-show."))
    else:
        try:
            availability.record_outcome(appointment, chosen, now=clock.now())
        except availability.NotStarted:
            messages.error(request, _("The Appointment has not started yet."))
        except availability.NotBooked:
            messages.error(request, _("Only a Booked Appointment can get an outcome."))
    return redirect(safe_next(request, reverse("counter:appointment", args=[appointment.pk])))


@access.counter_only
@require_POST
def correct(request, pk):
    appointment = appointment_or_404(pk)
    chosen = _outcome_from(request, CORRECTIONS)
    if chosen is None:
        messages.error(request, _("Choose Completed, No-show or Booked."))
    else:
        try:
            availability.correct_outcome(appointment, chosen, now=clock.now())
        except availability.CannotCorrect:
            messages.error(request, _("An outcome can only be corrected on the day it was set."))
    return redirect(safe_next(request, reverse("counter:appointment", args=[appointment.pk])))


# --- Lists --------------------------------------------------------------------------------------


@access.counter_only
def needs_outcome(request):
    appointments = availability.needs_outcome(now=clock.now())
    return render_page(request, "counter/needs_outcome.html", {"appointments": appointments})


@access.counter_only
def affected(request):
    found = availability.affected_appointments(now=clock.now())
    rows = [
        {
            "appointment": appointment,
            "reasons": [reason.label for reason in availability.Reason if reason in reasons],
        }
        for appointment, reasons in sorted(found.items(), key=lambda item: item[0].starts_at)
    ]
    return render_page(request, "counter/affected.html", {"rows": rows})
