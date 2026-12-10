"""Clients and what identifies them (docs/specs/clients.md).

A Client belongs to exactly one Shop (ADR-0005). Verification Codes, link tokens, device tokens
and Manage Link tokens are stored only as hashes.

``VerifiedDevice.client_pk`` and ``ManageLink.appointment_pk`` are plain numbers, not foreign
keys: the same-Shop link guard (barber/tenancy/tests/test_same_shop_links.py) lists every link
between Shop-owned models, and these two are not on that list. Both are only ever resolved
through the scoped managers, so they can never reach a row of another Shop.
"""

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from barber.tenancy.context import get_current_shop
from barber.tenancy.models import ShopOwnedModel

from . import phones


class Language(models.TextChoices):
    DE = "de", _("German")
    EN = "en", _("English")


class Client(ShopOwnedModel):
    class Channel(models.TextChoices):
        SMS = "sms", _("SMS")
        EMAIL = "email", _("Email")

    Language = Language

    name = models.CharField(_("name"), max_length=200)
    phone = models.CharField(_("phone"), max_length=20, help_text=_("International format."))
    email = models.EmailField(_("email"), blank=True)
    channel = models.CharField(
        _("channel"), max_length=10, choices=Channel.choices, default=Channel.SMS
    )
    language = models.CharField(
        _("language"), max_length=5, choices=Language.choices, default=Language.DE
    )
    # Set once an SMS code has proven the phone. An email link proves only the email.
    phone_verified = models.BooleanField(_("phone verified"), default=False, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Client")
        verbose_name_plural = _("Clients")
        ordering = ["name", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["shop", "phone"], name="clients_client_unique_phone")
        ]

    def __str__(self):
        return self.name

    def _normalise_phone(self):
        try:
            self.phone = phones.normalise(self.phone)
        except phones.InvalidPhone:
            raise ValidationError({"phone": _("Enter a valid phone number.")}) from None

    def clean(self):
        super().clean()
        self._normalise_phone()
        # The admin form leaves the Shop out, so the database constraint is not checked there.
        if (
            get_current_shop() is not None
            and Client.objects.filter(phone=self.phone).exclude(pk=self.pk).exists()
        ):
            raise ValidationError({"phone": _("A Client with this phone number already exists.")})
        if self.channel == self.Channel.EMAIL and not self.email:
            raise ValidationError(
                {"email": _("An email address is needed to hear from the Shop by email.")}
            )

    def save(self, *args, **kwargs):
        # Staff (admin, Staff Entry) may write a phone any way; one person is never two Clients.
        self._normalise_phone()
        super().save(*args, **kwargs)


class ClientNote(ShopOwnedModel):
    """Internal. Written as though the Client could read it (CLAUDE.md, GDPR)."""

    client = models.ForeignKey(
        Client, on_delete=models.CASCADE, related_name="notes", verbose_name=_("Client")
    )
    text = models.TextField(_("text"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Client Note")
        verbose_name_plural = _("Client Notes")
        ordering = ["created_at", "pk"]

    def __str__(self):
        return self.text[:50]


class Verification(ShopOwnedModel):
    """One Verification Code (SMS) or link token (email) that was sent. Only its hash is kept."""

    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    channel = models.CharField(max_length=10, choices=Client.Channel.choices)
    language = models.CharField(max_length=5, choices=Language.choices)
    secret_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    wrong_tries = models.PositiveSmallIntegerField(default=0)
    # Set once it worked, once a newer code replaced it, or after too many wrong tries.
    spent = models.BooleanField(default=False)

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Verification")
        verbose_name_plural = _("Verifications")
        indexes = [models.Index(fields=["shop", "phone", "created_at"])]


class VerifiedDevice(ShopOwnedModel):
    """A device that passed Verification. Only the hash of its token is kept."""

    client_pk = models.PositiveBigIntegerField(db_index=True)
    token_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Verified Device")
        verbose_name_plural = _("Verified Devices")


class ManageLink(ShopOwnedModel):
    """A private link to one Appointment. Only the hash of its token is kept."""

    appointment_pk = models.PositiveBigIntegerField(db_index=True)
    token_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField()

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Manage Link")
        verbose_name_plural = _("Manage Links")


@receiver(pre_delete, sender=Client)
def forget_devices_of_deleted_client(sender, instance, **kwargs):
    """A deleted Client leaves no Verified Device behind, however they were deleted."""
    VerifiedDevice.objects.filter(client_pk=instance.pk).delete()


@receiver(pre_delete, sender=Client)
def forget_messages_and_verifications_of_deleted_client(sender, instance, **kwargs):
    """A deleted Client leaves no Message or pending Verification behind, however they were
    deleted: their Messages, and the Verification Messages and Verifications for their phone or
    email (which were sent before they were a Client, so are not linked to them)."""
    from barber.notifications.models import Message

    emails = [instance.email] if instance.email else []
    with transaction.atomic():
        Message.objects.filter(
            Q(client=instance) | Q(kind=Message.Kind.VERIFICATION, to__in=[instance.phone, *emails])
        ).delete()
        Verification.objects.filter(Q(phone=instance.phone) | Q(email__in=emails)).delete()
