import re

from django.http import HttpResponse
from django.template.loader import select_template

from barber.shops.models import OpeningHours, Service

FALLBACK_DESIGN = "placeholder"
# The loaders only stop paths escaping templates/, not ones escaping templates/sites/.
_SAFE_DESIGN = re.compile(r"^[-a-zA-Z0-9_]+$")


def design_templates(design):
    names = []
    if _SAFE_DESIGN.fullmatch(design or ""):
        names.append(f"sites/{design}/home.html")
    names.append(f"sites/{FALLBACK_DESIGN}/home.html")
    return names


def _opening_hours_by_weekday():
    """All seven weekdays, Monday first, each with its intervals (empty when closed)."""
    intervals = {weekday: [] for weekday in OpeningHours.Weekday.values}
    for row in OpeningHours.objects.order_by("weekday", "opens"):
        intervals[row.weekday].append(row)
    return [
        {"weekday": weekday, "label": label, "intervals": intervals[weekday]}
        for weekday, label in OpeningHours.Weekday.choices
    ]


def home(request):
    template = select_template(design_templates(request.shop.design))
    context = {
        "shop": request.shop,
        "services": Service.objects.order_by("name"),
        "opening_hours": _opening_hours_by_weekday(),
    }
    return HttpResponse(template.render(context, request))
