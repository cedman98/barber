"""Clients and Client Notes on the Counter Screen (docs/specs/counter.md, section 6).

Staff correct a Client's name and email and keep Client Notes. The phone is the Client's identity
and is never changed here, and a Client is never deleted here (that is an Operator's job).
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from barber.booking import clock
from barber.booking.models import Appointment
from barber.clients.models import Client, ClientNote

from . import access
from .common import render_page
from .forms import ClientEditForm, NoteForm
from .search import search_clients


@access.counter_only
def clients(request):
    query = request.GET.get("q", "").strip()
    return render_page(
        request, "counter/clients.html", {"query": query, "clients": search_clients(query)}
    )


def _client_page(request, client, edit_form=None):
    now = clock.now()
    appointments = Appointment.objects.filter(client=client).select_related("barber", "service")
    context = {
        "client": client,
        "edit_form": edit_form or ClientEditForm(initial=_initial(client), client=client),
        "note_form": NoteForm(),
        "notes": ClientNote.objects.filter(client=client),
        "upcoming": appointments.filter(starts_at__gte=now).order_by("starts_at"),
        "past": appointments.filter(starts_at__lt=now).order_by("-starts_at"),
    }
    return render_page(request, "counter/client.html", context)


def _initial(client):
    return {"name": client.name, "email": client.email}


@access.counter_only
def client(request, pk):
    return _client_page(request, get_object_or_404(Client, pk=pk))


@access.counter_only
@require_POST
def client_edit(request, pk):
    client = get_object_or_404(Client, pk=pk)
    form = ClientEditForm(request.POST, client=client)
    if not form.is_valid():
        return _client_page(request, client, edit_form=form)
    email = form.cleaned_data["email"]
    if email != client.email:  # the new address is unproven: the Client hears from the Shop by SMS
        client.channel = Client.Channel.SMS
    client.name, client.email = form.cleaned_data["name"], email
    client.save(update_fields=["name", "email", "channel"])
    messages.success(request, _("The Client was saved."))
    return redirect("counter:client", pk=client.pk)


def _note_text(request):
    form = NoteForm(request.POST)
    if form.is_valid():
        return form.cleaned_data["text"]
    messages.error(request, _("A note cannot be empty."))
    return None


@access.counter_only
@require_POST
def note_add(request, pk):
    client = get_object_or_404(Client, pk=pk)
    text = _note_text(request)
    if text is not None:
        ClientNote.objects.create(client=client, text=text)
    return redirect("counter:client", pk=client.pk)


@access.counter_only
@require_POST
def note_edit(request, pk):
    note = get_object_or_404(ClientNote, pk=pk)
    text = _note_text(request)
    if text is not None:
        note.text = text
        note.save(update_fields=["text", "updated_at"])
    return redirect("counter:client", pk=note.client_id)


@access.counter_only
@require_POST
def note_delete(request, pk):
    note = get_object_or_404(ClientNote, pk=pk)
    note.delete()
    return redirect("counter:client", pk=note.client_id)
