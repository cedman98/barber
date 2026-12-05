from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from barber.shops.models import Barber, Service
from barber.tenancy.models import ShopOwnedModel


class WalkIn(ShopOwnedModel):
    """A person who came in without an Appointment and is in the Shop's Queue (docs/specs/queue.md).

    Entered by staff with a name only: no phone and no Client record. The name is blanked after
    30 days; the rest stays as an anonymous visit.
    """

    class Status(models.TextChoices):
        WAITING = "waiting", _("Waiting")
        IN_THE_CHAIR = "in_the_chair", _("In the Chair")
        COMPLETED = "completed", _("Completed")
        LEFT = "left", _("Left")

    name = models.CharField(_("name"), max_length=100, blank=True)
    barber = models.ForeignKey(
        Barber, on_delete=models.PROTECT, related_name="walk_ins", verbose_name=_("Barber")
    )
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="walk_ins", verbose_name=_("Service")
    )
    # The Barber's duration at the time of adding, so later changes leave it alone.
    duration_minutes = models.PositiveSmallIntegerField(_("duration (minutes)"))
    added_at = models.DateTimeField(_("added at"))
    # The place in the Shop's Queue (one Queue per Shop). It stays when a Walk-in is undone.
    position = models.PositiveIntegerField(_("position"))
    status = models.CharField(
        _("status"), max_length=20, choices=Status.choices, default=Status.WAITING
    )
    started_at = models.DateTimeField(_("started at"), null=True, blank=True)
    finished_at = models.DateTimeField(_("finished at"), null=True, blank=True)
    squeeze_in = models.BooleanField(_("Squeeze-in"), default=False)

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Walk-in")
        verbose_name_plural = _("Walk-ins")
        ordering = ["position"]
        constraints = [
            # A Barber has at most one Walk-in In the Chair. Postgres enforces it, so it holds
            # even if two counter devices start a Walk-in at the same moment.
            models.UniqueConstraint(
                fields=["barber"],
                condition=Q(status="in_the_chair"),
                name="queue_one_walk_in_in_the_chair_per_barber",
            ),
        ]

    def __str__(self):
        return f"{self.name or _('Walk-in')} ({self.get_status_display()})"
