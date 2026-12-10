from django.contrib.auth import hashers
from django.db import models
from django.utils.translation import gettext_lazy as _

from barber.tenancy.models import ShopOwnedModel


class CounterLogin(ShopOwnedModel):
    """The one shared password of a Shop's Counter Screen (docs/specs/counter.md, section 1).

    Operators set it in the admin. Only a hash is stored, and it is never shown.
    """

    password = models.CharField(_("password"), max_length=128, editable=False)

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Counter Login")
        verbose_name_plural = _("Counter Logins")
        constraints = [
            models.UniqueConstraint(fields=["shop"], name="counter_one_counter_login_per_shop")
        ]

    def __str__(self):
        return str(_("Counter Login"))

    def set_password(self, raw):
        self.password = hashers.make_password(raw)

    def check_password(self, raw):
        return bool(raw) and hashers.check_password(raw, self.password)
