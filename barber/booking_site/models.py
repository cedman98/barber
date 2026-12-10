from django.db import models
from django.utils.translation import gettext_lazy as _

from barber.tenancy.models import ShopOwnedModel


class LimitHit(ShopOwnedModel):
    """One countable event for a per-address limit: a wrong Counter Login password, or an attempt
    to start a Verification.

    The counts are kept in the database, not in a cache, so a restart does not give a fresh
    allowance and all server processes share them (docs/specs/counter.md, section 1). Only the
    address and the time are stored, and old rows are removed as new ones are counted.
    """

    class Kind(models.TextChoices):
        COUNTER_LOGIN_FAILURE = "counter_login_failure", _("Wrong Counter Login password")
        VERIFICATION_START = "verification_start", _("Verification start")

    kind = models.CharField(_("kind"), max_length=30, choices=Kind.choices)
    ip = models.CharField(_("IP address"), max_length=64)
    at = models.DateTimeField(_("at"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("limit hit")
        verbose_name_plural = _("limit hits")
        indexes = [models.Index(fields=["shop", "kind", "ip", "at"], name="limithit_lookup")]

    def __str__(self):
        return f"{self.kind} {self.ip} {self.at:%Y-%m-%d %H:%M:%S}"
