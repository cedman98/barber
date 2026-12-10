# Shop domains serve only the Site (ADR-0009). German has no prefix; English is under /en/.
from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path

from barber.sites.views import home

urlpatterns = i18n_patterns(
    path("", home, name="home"),
    # Booking pages exist only for Booking Plan Shops; the views answer 404 for the others.
    path("book/", include("barber.booking_site.urls")),
    prefix_default_language=False,
)
