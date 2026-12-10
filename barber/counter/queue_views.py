"""The Queue panel and its actions (docs/specs/counter.md, section 5; docs/specs/queue.md)."""

from django.contrib import messages
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from barber.booking import clock
from barber.queue import walk_ins
from barber.queue.models import WalkIn

from . import access
from .common import local_date, render_page
from .forms import WalkInBarberForm, WalkInForm, barbers_working_on

SIMPLE_ACTIONS = {
    "complete": walk_ins.complete,
    "leave": walk_ins.leave,
    "undo": walk_ins.undo,
    "up": walk_ins.move_up,
    "down": walk_ins.move_down,
}

PROBLEMS = {
    walk_ins.NotWaiting: gettext_lazy("Only a Waiting Walk-in can do that."),
    walk_ins.NotInTheChair: gettext_lazy("Only a Walk-in In the Chair can do that."),
    walk_ins.BarberBusy: gettext_lazy("The Barber already has a Walk-in In the Chair."),
    walk_ins.CannotUndo: gettext_lazy("That cannot be undone any more."),
    walk_ins.NotOffered: gettext_lazy("The Barber does not offer this Service."),
}


def queue_context(request, now):
    """What the Queue panel shows, and what the form to add a Walk-in offers."""
    today = local_date(now, request.shop)
    return {
        "waiting": walk_ins.waiting(now=now),
        "in_the_chair": walk_ins.in_the_chair(now=now),
        "queue_barbers": list(barbers_working_on(today)),
        "walk_in_form": WalkInForm(today=today),
    }


def _problem(request, error):
    messages.error(request, PROBLEMS[type(error)])


@access.counter_only
def queue(request):
    return render_page(request, "counter/_queue.html", queue_context(request, clock.now()))


@access.counter_only
@require_POST
def walk_in_add(request):
    now = clock.now()
    form = WalkInForm(request.POST, today=local_date(now, request.shop))
    if not form.is_valid():
        messages.error(request, _("Choose a Barber and a Service."))
        return redirect("counter:today")
    data = form.cleaned_data
    try:
        walk_ins.add(data["name"], data["barber"], data["service"], now=now)
    except walk_ins.NotOffered as error:
        _problem(request, error)
    return redirect("counter:today")


@access.counter_only
@require_POST
def walk_in_action(request, pk):
    walk_in = get_object_or_404(WalkIn.objects.select_related("barber", "service"), pk=pk)
    action, now = request.POST.get("action"), clock.now()
    try:
        if action in ("start", "start_squeeze_in"):
            walk_ins.start(walk_in, now=now, accept_squeeze_in=action == "start_squeeze_in")
        elif action in SIMPLE_ACTIONS:
            SIMPLE_ACTIONS[action](walk_in, now=now)
        else:
            return HttpResponseBadRequest(_("Unknown action."))
    except walk_ins.SqueezeIn as squeeze_in:
        context = {"walk_in": walk_in, "squeeze_in": squeeze_in}
        return render_page(request, "counter/squeeze_in.html", context)
    except (
        walk_ins.NotWaiting,
        walk_ins.NotInTheChair,
        walk_ins.BarberBusy,
        walk_ins.CannotUndo,
    ) as error:
        _problem(request, error)
    return redirect("counter:today")


@access.counter_only
@require_POST
def walk_in_barber(request, pk):
    walk_in = get_object_or_404(WalkIn, pk=pk)
    now = clock.now()
    form = WalkInBarberForm(request.POST, today=local_date(now, request.shop))
    if not form.is_valid():
        messages.error(request, _("Choose a Barber."))
        return redirect("counter:today")
    try:
        walk_ins.change_barber(walk_in, form.cleaned_data["barber"], now=now)
    except (walk_ins.NotWaiting, walk_ins.NotOffered) as error:
        _problem(request, error)
    return redirect("counter:today")
