# Shop domains serve only the Site (ADR-0009). German has no prefix; English is under /en/.
from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path
from django.utils.translation import gettext_lazy as _

from barber.sites.views import home

urlpatterns = i18n_patterns(
    path("", home, name="home"),
    # Booking pages exist only for Booking Plan Shops; the views answer 404 for the others.
    path("book/", include("barber.booking_site.urls")),
    # The Counter Screen is the same: Booking Plan Shops only. Its path is "theke/" in German.
    path(_("counter/"), include("barber.counter.urls")),
    prefix_default_language=False,
)
