"""The Manage Link pages: see, cancel or reschedule one's own Appointment
(docs/specs/online-booking.md, section 4).

The token is the only credential. A token that is unknown, of another Shop, ended or of an
Appointment that is no longer Booked all give the same plain page, so nothing reveals whether an
Appointment exists.
"""

from django.shortcuts import redirect
from django.urls import reverse

from barber.booking import availability, clock
from barber.clients import manage_links

from .common import (
    JUST_TAKEN,
    Choice,
    booking_plan_only,
    list_days,
    list_slots,
    parse_date,
    parse_start,
    private_page,
    render_page,
    slot_items,
    zone_of,
)

RESCHEDULED = "rescheduled"


def _gone(request):
    # No language links that repeat the token: the page must be the same whatever the reason.
    return render_page(request, "booking/manage_gone.html", {"language_links": []}, status=404)


def _context(request, appointment, now, token, **extra):
    return {
        "appointment": appointment,
        "token": token,
        "start": appointment.starts_at.astimezone(zone_of(request.shop)),
        "may_change": availability.client_may_change(appointment, now),
        **extra,
    }


def _choice_of(appointment, now):
    """The Appointment's own Service and Barber, as the choice for rescheduling."""
    offers = [
        (barber, terms)
        for barber, terms in availability.offers(appointment.service, now=now)
        if barber.pk == appointment.barber_id
    ]
    return Choice(appointment.service, appointment.barber, offers)


@booking_plan_only
@private_page
def manage(request, token):
    now = clock.now()
    appointment = manage_links.appointment_for(token, now=now)
    if appointment is None:
        return _gone(request)
    context = _context(
        request, appointment, now, token, rescheduled=request.GET.get(RESCHEDULED) == "1"
    )
    return render_page(request, "booking/manage.html", context)


@booking_plan_only
@private_page
def cancel(request, token):
    now = clock.now()
    appointment = manage_links.appointment_for(token, now=now)
    if appointment is None:
        return _gone(request)
    context = _context(request, appointment, now, token)
    if request.method == "POST" and context["may_change"]:
        try:
            availability.cancel(appointment, by_staff=False, now=now)
        except availability.CutoffPassed:
            context["may_change"] = False
        except availability.NotBooked:
            return _gone(request)
        else:
            return render_page(request, "booking/manage_cancelled.html", context)
    return render_page(request, "booking/manage_cancel.html", context)


@booking_plan_only
@private_page
def reschedule(request, token):
    """Without ``date``: the days. With ``date``: that day's Slots. POST: move to ``start``."""
    now = clock.now()
    appointment = manage_links.appointment_for(token, now=now)
    if appointment is None:
        return _gone(request)
    shop = request.shop
    context = _context(request, appointment, now, token)
    if context["may_change"]:
        choice = _choice_of(appointment, now)
        if request.method == "POST":
            return _move(request, appointment, shop, context, now)
        if request.GET.get("date"):
            day = parse_date(request.GET["date"])
            context.update(day=day, slots=list_slots(choice, shop, day, now, ignoring=appointment))
        else:
            context["days"] = list_days(choice, shop, now, ignoring=appointment)
    return render_page(request, "booking/manage_reschedule.html", context)


def _move(request, appointment, shop, context, now):
    start = parse_start(request.POST.get("start"))
    try:
        availability.reschedule(appointment, start, by_staff=False, now=now)
    except availability.CutoffPassed:
        context["may_change"] = False
    except availability.NotBooked:
        return _gone(request)
    except availability.SlotTaken as taken:
        context.update(
            day=start.astimezone(zone_of(shop)).date(),
            slots=slot_items(taken.nearest_slots, shop),
            notice=JUST_TAKEN,
        )
    else:
        return redirect(f"{reverse('booking:manage', args=[context['token']])}?{RESCHEDULED}=1")
    return render_page(request, "booking/manage_reschedule.html", context)
