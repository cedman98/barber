from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from barber.tenancy.context import get_current_shop, shop_context
from barber.tenancy.middleware import normalise_domain
from barber.tenancy.models import ShopOwnedModel


class Shop(models.Model):
    """A barbershop that is a tenant of the platform. Platform data, not Shop-owned."""

    name = models.CharField(_("name"), max_length=200)
    slug = models.SlugField(_("slug"), unique=True)
    design = models.SlugField(
        _("design"),
        default="placeholder",
        help_text=_("Which Site template folder renders this Shop."),
    )

    class Meta:
        verbose_name = _("Shop")
        verbose_name_plural = _("Shops")

    def __str__(self):
        return self.name


class ShopDomain(models.Model):
    """A domain that routes to a Shop. Read by the middleware before any current Shop exists."""

    shop = models.ForeignKey(
        Shop, on_delete=models.CASCADE, related_name="domains", verbose_name=_("Shop")
    )
    domain = models.CharField(_("domain"), max_length=253, unique=True)
    is_primary = models.BooleanField(_("primary domain"), default=False)

    class Meta:
        verbose_name = _("Shop domain")
        verbose_name_plural = _("Shop domains")
        constraints = [
            models.UniqueConstraint(
                fields=["shop"],
                condition=Q(is_primary=True),
                name="shops_one_primary_domain_per_shop",
            )
        ]

    def __str__(self):
        return self.domain

    def save(self, *args, **kwargs):
        self.domain = normalise_domain(self.domain)
        if self.domain == normalise_domain(settings.PLATFORM_DOMAIN):
            # The middleware would serve the platform (admin) on it, not the Shop.
            raise ValueError("A ShopDomain cannot be the platform domain.")
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        self.domain = normalise_domain(self.domain)
        if self.domain == normalise_domain(settings.PLATFORM_DOMAIN):
            raise ValidationError(
                {"domain": _("This is the platform's own domain and cannot belong to a Shop.")}
            )


class OpeningHours(ShopOwnedModel):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, _("Monday")
        TUESDAY = 1, _("Tuesday")
        WEDNESDAY = 2, _("Wednesday")
        THURSDAY = 3, _("Thursday")
        FRIDAY = 4, _("Friday")
        SATURDAY = 5, _("Saturday")
        SUNDAY = 6, _("Sunday")

    weekday = models.IntegerField(_("weekday"), choices=Weekday.choices)
    opens = models.TimeField(_("opens"))
    closes = models.TimeField(_("closes"))

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Opening Hours")
        verbose_name_plural = _("Opening Hours")
        ordering = ["weekday", "opens"]
        constraints = [
            models.CheckConstraint(
                condition=Q(closes__gt=F("opens")), name="shops_openinghours_closes_after_opens"
            )
        ]

    def clean(self):
        super().clean()
        if self.weekday is None or self.opens is None or self.closes is None:
            return
        shop = self.shop if self.shop_id is not None else get_current_shop()
        if shop is None:
            return
        # Touching intervals are allowed, so the comparisons are strict.
        with shop_context(shop):
            overlapping = OpeningHours.objects.filter(
                weekday=self.weekday, opens__lt=self.closes, closes__gt=self.opens
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    _("These Opening Hours overlap other Opening Hours on the same weekday.")
                )

    def __str__(self):
        return f"{self.get_weekday_display()} {self.opens:%H:%M}-{self.closes:%H:%M}"


class Service(ShopOwnedModel):
    name = models.CharField(_("name"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    default_price = models.DecimalField(
        _("default price (EUR)"),
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    default_duration_minutes = models.PositiveSmallIntegerField(
        _("default duration (minutes)"), validators=[MinValueValidator(1)]
    )

    class Meta(ShopOwnedModel.Meta):
        verbose_name = _("Service")
        verbose_name_plural = _("Services")
        constraints = [
            models.CheckConstraint(
                condition=Q(default_price__gte=0), name="shops_service_price_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(default_duration_minutes__gte=1),
                name="shops_service_duration_positive",
            ),
        ]

    def __str__(self):
        return self.name
