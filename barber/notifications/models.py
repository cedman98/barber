"""Messages to Clients (docs/specs/clients.md, section 5)."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from barber.booking.models import Appointment
from barber.clients.models import Client, Language
from barber.tenancy.models import ShopOwnedModel


class Message(ShopOwnedModel):
    class Kind(models.TextChoices):
        VERIFICATION = "verification", _("Verification")
        CONFIRMATION = "confirmation", _("Confirmation")
        CHANGE = "change", _("Change")
        CANCELLATION = "cancellation", _("Cancellation")
        REMINDER = "reminder", _("Reminder")

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        SENT = "sent", _("Sent")
        FAILED = "failed", _("Failed")

    # SET_NULL: a deleted Client's Messages stay (without the link to them).
    client = models.ForeignKey(
        Client,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="messages",
        verbose_name=_("Client"),
    )
    appointment = models.ForeignKey(
        Appointment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="messages",
        verbose_name=_("Appointment"),
    )
    # The Verification a code or link was sent for (a plain number, like the other links by number
    # in barber.clients.models), so a failed one can be sent again while it is still valid.
    verification_pk = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    channel = models.CharField(_("channel"), max_length=10, choices=Client.Channel.choices)
    to = models.CharField(_("to"), max_length=254)
    kind = models.CharField(_("kind"), max_length=20, choices=Kind.choices)
    language = models.CharField(_("language"), max_length=5, choices=Language.choices)
    subject = models.CharField(_("subject"), max_length=200, blank=True)
    body = models.TextField(_("body"))
    status = models.CharField(
        _("status"), max_length=10, choices=Status.choices, default=Status.QUEUED
    )
    attempts = models.PositiveSmallIntegerField(_("attempts"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    sent_at = models.DateTimeField(_("sent at"), null=True, blank=True)

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Message")
        verbose_name_plural = _("Messages")
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.get_kind_display()} → {self.to}"
