"""The steps of booking online (docs/specs/online-booking.md, section 2).

Service, Barber, day, Slot and details are plain GET pages that carry the choice in the query
string. Nothing is reserved until the Appointment is made (``availability.book_online``), either
straight away for a Verified Device or after the code or link of a Verification.
"""

from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _

from barber.booking import availability, clock
from barber.booking.models import Appointment
from barber.clients import verification
from barber.clients.models import Client, Verification
from barber.shops.models import Service

from . import limits
from .common import (
    ANY,
    JUST_TAKEN,
    booking_plan_only,
    iso,
    list_days,
    list_slots,
    parse_date,
    parse_start,
    private_page,
    render_page,
    resolve_choice,
    slot_items,
    zone_of,
)
from .forms import CodeForm, DetailsForm

DEVICE_COOKIE = "kamm_device"
DEVICE_MAX_AGE = 90 * 24 * 3600
# What travels with the Client between steps, in the session (never in a URL).
PENDING = "booking_pending"
SAVED_DETAILS = "booking_details"
DONE = "booking_done"
SESSION_SECONDS = 3600
DETAIL_FIELDS = ("name", "phone", "email", "channel", "note")


def _choice(request, now):
    return resolve_choice(request.GET.get("service"), request.GET.get("barber"), now)


def _language(request):
    code = getattr(request, "LANGUAGE_CODE", "de")
    return code if code in Client.Language.values else Client.Language.DE


# --- Steps 1 to 4 -------------------------------------------------------------------------------


@booking_plan_only
def services(request):
    now = clock.now()
    items = []
    for service in Service.objects.filter(staff_entry_only=False).order_by("name"):
        offers = availability.offers(service, now=now)
        if not offers:
            continue
        prices = [terms.price for _barber, terms in offers]
        minutes = [terms.duration_minutes for _barber, terms in offers]
        low, high = min(minutes), max(minutes)
        items.append(
            {
                "service": service,
                "price_low": min(prices),
                "price_high": max(prices),
                "minutes": str(low) if low == high else f"{low}–{high}",
            }
        )
    return render_page(request, "booking/services.html", {"items": items})


@booking_plan_only
def barbers(request):
    choice = resolve_choice(request.GET.get("service"), ANY, clock.now())
    return render_page(request, "booking/barbers.html", {"choice": choice})


@booking_plan_only
def days(request):
    now = clock.now()
    choice = _choice(request, now)
    context = {"choice": choice, "days": list_days(choice, request.shop, now)}
    return render_page(request, "booking/days.html", context)


@booking_plan_only
def slots(request):
    now = clock.now()
    choice = _choice(request, now)
    day = parse_date(request.GET.get("date"))
    context = {"choice": choice, "day": day, "slots": list_slots(choice, request.shop, day, now)}
    return render_page(request, "booking/slots.html", context)


def _just_taken(request, choice, start, starts):
    """Back to the Slots of that day, with a notice and the nearest free times."""
    day = start.astimezone(zone_of(request.shop)).date()
    context = {
        "choice": choice,
        "day": day,
        "slots": slot_items(starts, request.shop),
        "notice": JUST_TAKEN,
    }
    return render_page(request, "booking/slots.html", context)


# --- Step 5: details ----------------------------------------------------------------------------


def _device_client(request, now):
    return verification.client_for_device(request.COOKIES.get(DEVICE_COOKIE), now=now)


def _prefill(request, client):
    saved = request.session.get(SAVED_DETAILS)
    if saved:
        return saved
    if client is None:
        return {}
    return {
        "name": client.name,
        "phone": client.phone,
        "email": client.email,
        "channel": client.channel,
    }


def _same_person(client, data):
    """Whether the form asks for nothing the Verified Device cannot vouch for: the same phone,
    email and way of being contacted. A change of any of them needs the SMS code."""
    same_email = (client.email or "").strip().casefold() == data["email"].strip().casefold()
    return client.phone == data["phone"] and client.channel == data["channel"] and same_email


@booking_plan_only
def details(request):
    now = clock.now()
    choice = _choice(request, now)
    start = parse_start(request.GET.get("start"))
    device_client = _device_client(request, now)
    if request.method == "POST":
        form = DetailsForm(request.POST)
        if form.is_valid():
            response = _submit_details(request, choice, start, form, device_client, now)
            if response is not None:
                return response
    else:
        form = DetailsForm(initial=_prefill(request, device_client))
    context = {
        "choice": choice,
        "form": form,
        "start": start.astimezone(zone_of(request.shop)),
    }
    return render_page(request, "booking/details.html", context)


def _submit_details(request, choice, start, form, device_client, now):
    """The response for a valid form, or None to show the form again (an error was added)."""
    shop = request.shop
    data = form.cleaned_data
    request.session[SAVED_DETAILS] = {name: data[name] for name in DETAIL_FIELDS}
    request.session.set_expiry(SESSION_SECONDS)

    day = start.astimezone(zone_of(shop)).date()
    free = availability.slots(choice.service, day, barber=choice.barber, now=now)
    if start not in free:
        return _just_taken(request, choice, start, free)

    if device_client is not None and _same_person(device_client, data):
        _update_returning_client(request, device_client, data)
        return _book(request, choice, start, device_client, data["note"], now)

    # Every attempt counts, before anything is looked up about the phone.
    if not limits.count_start(shop, limits.client_ip(request), now):
        return _too_many(request)
    try:
        started = verification.start(
            name=data["name"],
            phone=data["phone"],
            email=data["email"],
            channel=data["channel"],
            language=_language(request),
            now=now,
        )
    except verification.SmsRequired:
        form.add_error(
            None, _("To use this email address, please choose SMS and confirm with the code.")
        )
        return None
    except verification.TooManyAttempts:
        return _too_many(request)
    request.session[PENDING] = {
        "service": choice.service.pk,
        "barber": choice.barber_param,
        "start": iso(start),
        "note": data["note"],
        "verification": started.pk,
    }
    return redirect("booking:verify")


def _update_returning_client(request, client, data):
    language = _language(request)
    if client.name != data["name"] or client.language != language:
        client.name = data["name"]
        client.language = language
        client.save(update_fields=["name", "language"])


def _too_many(request):
    return render_page(request, "booking/too_many.html", status=429)


# --- Steps 6 and 7: Verification and Done -------------------------------------------------------


def _pending(request):
    """The booking waiting for its Verification, and that Verification; (None, None) if none."""
    pending = request.session.get(PENDING)
    if not pending:
        return None, None
    started = Verification.objects.filter(pk=pending.get("verification")).first()
    return (pending, started) if started is not None else (None, None)


def _details_path(pending):
    query = f"service={pending['service']}&barber={pending['barber']}&start={pending['start']}"
    return f"{reverse('booking:details')}?{query}"


@booking_plan_only
@private_page
def verify(request):
    now = clock.now()
    pending, started = _pending(request)
    if started is None:
        return redirect("booking:services")
    by_sms = started.channel == Client.Channel.SMS
    form = CodeForm(request.POST if request.method == "POST" and by_sms else None)
    if form.is_bound and form.is_valid():
        try:
            client = verification.check_code(started, form.cleaned_data["code"], now=now)
        except verification.WrongCode:
            form.add_error("code", _("That code is not right. Please check it and try again."))
        except verification.CodeExpired:
            form.add_error(
                "code",
                _("This code has expired. Go back and send your details again for a new one."),
            )
        except (verification.CodeUsedUp, verification.SmsRequired):
            form.add_error(
                "code",
                _(
                    "This code can no longer be used. "
                    "Go back and send your details again for a new one."
                ),
            )
        else:
            return _complete(request, pending, client, now)
    context = {"form": form, "by_sms": by_sms, "details_path": _details_path(pending)}
    return render_page(request, "booking/verify.html", context)


@booking_plan_only
@private_page
def verify_link(request, token):
    """The link in the email. Opening it (GET) only shows a confirm button, so a link prefetcher
    cannot use it up. The POST of that button books the Appointment this browser is waiting to
    make."""
    now = clock.now()
    pending, started = _pending(request)
    if started is None:
        return render_page(request, "booking/verify_link_other_browser.html")
    if request.method != "POST":
        return render_page(request, "booking/verify_link_confirm.html")
    try:
        client = verification.check_link(token, now=now)
    except (
        verification.WrongCode,
        verification.CodeExpired,
        verification.CodeUsedUp,
        verification.SmsRequired,
    ):
        client = None
    if client is None or client.phone != started.phone:
        return render_page(
            request, "booking/verify_link_failed.html", {"details_path": _details_path(pending)}
        )
    return _complete(request, pending, client, now)


def _complete(request, pending, client, now):
    """The Client is proven: remember the device and make the Appointment."""
    try:
        choice = resolve_choice(str(pending["service"]), str(pending["barber"]), now)
        start = parse_start(pending["start"])
    except Http404:
        request.session.pop(PENDING, None)
        return redirect("booking:services")
    token = verification.remember_device(client, now=now)
    return _book(request, choice, start, client, pending["note"], now, device_token=token)


def _book(request, choice, start, client, note, now, device_token=None):
    try:
        appointment = availability.book_online(
            choice.service, start, choice.barber, now=now, note=note, client=client
        )
    except availability.SlotTaken as taken:
        response = _just_taken(request, choice, start, taken.nearest_slots)
    else:
        request.session.pop(PENDING, None)
        request.session.pop(SAVED_DETAILS, None)
        request.session[DONE] = appointment.pk
        request.session.set_expiry(SESSION_SECONDS)
        response = redirect("booking:done")
    if device_token is not None:
        response.set_cookie(
            DEVICE_COOKIE,
            device_token,
            max_age=DEVICE_MAX_AGE,
            httponly=True,
            secure=request.is_secure(),
            samesite="Lax",
        )
    return response


@booking_plan_only
@private_page
def done(request):
    appointment = None
    if request.session.get(DONE):
        appointment = (
            Appointment.objects.filter(pk=request.session[DONE])
            .select_related("barber", "service")
            .first()
        )
    if appointment is None:
        return redirect("booking:services")
    context = {
        "appointment": appointment,
        "start": appointment.starts_at.astimezone(zone_of(request.shop)),
    }
    return render_page(request, "booking/done.html", context)
