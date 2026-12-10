import contextlib

from django.db.models import Q

from barber.clients import phones
from barber.clients.models import Client

MAX_RESULTS = 50


def search_clients(query):
    """Clients of the current Shop whose name contains the text, or whose phone it is, written
    any way (``0151 12345678`` finds ``+4915112345678``)."""
    query = (query or "").strip()
    if not query:
        return Client.objects.none()
    match = Q(name__icontains=query)
    with contextlib.suppress(phones.InvalidPhone):
        match |= Q(phone=phones.normalise(query))
    return Client.objects.filter(match)[:MAX_RESULTS]
