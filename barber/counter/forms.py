"""The Counter Screen's forms.

Choices are read through the scoped managers when a form is built (never when the module is
imported, when there is no current Shop), so an id of another Shop is "not a valid choice".
"""

from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from barber.clients import phones
from barber.clients.models import Client
from barber.shops.models import Barber, Service


def barbers_working_on(day):
    """The Barbers who have not left by that local date, in Display Order."""
    return Barber.objects.filter(Q(leaving_date__isnull=True) | Q(leaving_date__gt=day))


class WhenForm(forms.Form):
    date = forms.DateField(
        label=_("Date"), widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    time = forms.TimeField(
        label=_("Time"),
        input_formats=["%H:%M", "%H:%M:%S"],
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
    )


class EntryForm(WhenForm):
    """A Staff Entry. The Client is an existing one (``client``), a new one (``name`` and
    ``phone``) or none."""

    service = forms.ModelChoiceField(None, label=_("Service"))
    barber = forms.ModelChoiceField(None, label=_("Barber"))
    client = forms.ModelChoiceField(None, required=False, label=_("Client"))
    name = forms.CharField(max_length=200, required=False, label=_("Name of a new Client"))
    phone = forms.CharField(max_length=40, required=False, label=_("Phone of a new Client"))
    note = forms.CharField(
        required=False, label=_("Appointment Note"), widget=forms.Textarea(attrs={"rows": 2})
    )
    field_order = ["service", "barber", "date", "time", "client", "name", "phone", "note"]

    def __init__(self, *args, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.order_by("name")
        self.fields["barber"].queryset = barbers_working_on(today)
        self.fields["client"].queryset = Client.objects.all()

    def clean(self):
        data = super().clean()
        if data.get("client"):
            return data
        name, phone = (data.get("name") or "").strip(), (data.get("phone") or "").strip()
        data["name"] = name
        if not (name or phone):
            return data
        if not name:
            self.add_error("name", _("Enter the name of the new Client."))
        if not phone:
            self.add_error("phone", _("Enter the phone number of the new Client."))
        else:
            try:
                data["phone"] = phones.normalise(phone)
            except phones.InvalidPhone:
                self.add_error("phone", _("Enter a valid phone number."))
        return data


class WalkInForm(forms.Form):
    # The placeholder lets the page tell whether something was typed (:placeholder-shown) and so
    # hold back its automatic refresh.
    name = forms.CharField(
        max_length=100,
        required=False,
        label=_("Name"),
        widget=forms.TextInput(attrs={"placeholder": _("Name")}),
    )
    barber = forms.ModelChoiceField(None, label=_("Barber"))
    service = forms.ModelChoiceField(None, label=_("Service"))

    def __init__(self, *args, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["barber"].queryset = barbers_working_on(today)
        self.fields["service"].queryset = Service.objects.order_by("name")


class WalkInBarberForm(forms.Form):
    barber = forms.ModelChoiceField(None)

    def __init__(self, *args, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["barber"].queryset = barbers_working_on(today)


class ClientEditForm(forms.Form):
    """Name and email only: the phone is the Client's identity and is not changed here."""

    name = forms.CharField(max_length=200, label=_("Name"))
    email = forms.EmailField(required=False, label=_("Email"))

    def __init__(self, *args, client, **kwargs):
        super().__init__(*args, **kwargs)
        self.client = client

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean(self):
        data = super().clean()
        wants_email = self.client.channel == Client.Channel.EMAIL
        if wants_email and "email" in data and not data["email"]:
            self.add_error(
                "email", _("This Client hears from the Shop by email: keep the address.")
            )
        return data


class NoteForm(forms.Form):
    text = forms.CharField(label=_("Note"), widget=forms.Textarea(attrs={"rows": 3}))
