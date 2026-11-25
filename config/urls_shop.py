# Shop domains serve only the Site (ADR-0009). German has no prefix; English is under /en/.
from django.conf.urls.i18n import i18n_patterns
from django.urls import path

from barber.sites.views import home

urlpatterns = i18n_patterns(
    path("", home, name="home"),
    prefix_default_language=False,
)
