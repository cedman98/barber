from django import forms
from django.utils.translation import gettext_lazy as _

from barber.clients import phones
from barber.clients.models import Client


class DetailsForm(forms.Form):
    """Step 5: what the Shop needs to know about the Client, and nothing else (GDPR)."""

    name = forms.CharField(label=_("Name"), max_length=200)
    phone = forms.CharField(label=_("Phone"), max_length=40)
    email = forms.EmailField(label=_("Email (optional)"), required=False, max_length=254)
    channel = forms.ChoiceField(
        label=_("How should we contact you?"),
        choices=Client.Channel.choices,
        widget=forms.RadioSelect,
        initial=Client.Channel.SMS,
    )
    note = forms.CharField(
        label=_("Note for your Barber (optional)"),
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean_phone(self):
        try:
            return phones.normalise(self.cleaned_data["phone"])
        except phones.InvalidPhone:
            raise forms.ValidationError(
                _("Please enter a valid phone number, for example 0151 12345678.")
            ) from None

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("channel") == Client.Channel.EMAIL and not cleaned.get("email"):
            self.add_error("email", _("Please enter your email address to be contacted by email."))
        return cleaned


class CodeForm(forms.Form):
    code = forms.CharField(
        label=_("Code"),
        max_length=6,
        widget=forms.TextInput(
            attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "maxlength": 6}
        ),
    )
