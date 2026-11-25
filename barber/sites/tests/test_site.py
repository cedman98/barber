"""M4 spec behaviours 1-12 and 14: the placeholder Site per Shop."""

import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest

from barber.shops.models import OpeningHours, Service
from barber.shops.tests.factories import ServiceFactory, ShopDomainFactory, ShopFactory
from barber.sites.tests.conftest import get
from barber.tenancy.context import shop_context

A = "kiezschnitt.localhost"
B = "fadenlicht.localhost"


def text(response):
    return response.content.decode()


def test_german_site(client, site_a):
    """Spec 1: German Site at / with German names, decimal comma, weekdays and Closed."""
    response = get(client, A)
    html = text(response)
    assert response.status_code == 200
    assert '<html lang="de">' in html
    assert "Kiezschnitt" in html
    assert "Kiezschnitt Haarschnitt" in html
    assert "25,00" in html
    assert "Montag" in html
    assert "Geschlossen" in html


def test_english_site(client, site_a):
    """Spec 2: English Site at /en/, with fallback to German for a blank English name."""
    response = get(client, A, "/en/")
    html = text(response)
    assert response.status_code == 200
    assert '<html lang="en">' in html
    assert "Kiez Haircut" in html
    assert "25.00" in html
    assert "Monday" in html
    assert "Closed" in html
    assert "Nur Deutsch" in html


def test_price_currency_position(client, site_a):
    """Spec 1 and 2: the symbol goes where the language puts it."""
    assert "25,00 €" in text(get(client, A))
    assert "€25.00" in text(get(client, A, "/en/"))


@pytest.mark.parametrize("path", ["/", "/en/"])
def test_each_site_shows_only_its_own_shop(client, site_a, site_b, path):
    """Spec 3: no data leaks between Sites, in either direction."""
    a, b = text(get(client, A, path)), text(get(client, B, path))
    assert "Fadenlicht" in b and "Kiezschnitt" not in b
    assert "Kiezschnitt" in a and "Fadenlicht" not in a
    for name in ("Fadenlicht Rasur", "Thread Shave"):
        assert name not in a
    for name in ("Kiezschnitt Haarschnitt", "Kiez Haircut", "Nur Deutsch"):
        assert name not in b


def test_per_shop_design(client, site_a, site_b):
    """Spec 4: each Shop uses its own design's home.html, extending the base."""
    for host, design in ((A, "kiezschnitt"), (B, "fadenlicht")):
        response = get(client, host)
        names = [t.name for t in response.templates]
        assert f"sites/{design}/home.html" in names
        assert "sites/_base/base.html" in names
        assert "sites/placeholder/home.html" not in names


def test_missing_design_falls_back(client, shop_a):
    """Spec 5: an unknown design renders the placeholder with 200."""
    shop_a.design = "does-not-exist"
    shop_a.save()
    response = get(client, A)
    assert response.status_code == 200
    assert "sites/placeholder/home.html" in [t.name for t in response.templates]


@pytest.mark.parametrize(
    "design", ["../accounts", "../../etc", "..", "a/b", "placeholder/../kiezschnitt", "x\n"]
)
def test_design_cannot_traverse(client, shop_a, design):
    """Spec 6: a hostile design value gives the placeholder, never a 500 or another template."""
    from barber.shops.models import Shop

    # Bypass field validation: the database value is what the view must distrust.
    Shop.objects.filter(pk=shop_a.pk).update(design=design)
    response = get(client, A)
    assert response.status_code == 200
    names = [t.name for t in response.templates]
    assert "sites/placeholder/home.html" in names
    assert not any(n.startswith("sites/") and "placeholder" not in n and "_base" not in n
                   for n in names)  # fmt: skip


def test_content_is_data(client, site_a):
    """Spec 7: changing rows changes the page, with no template change."""
    with shop_context(site_a):
        service = Service.objects.get(name_de="Kiezschnitt Haarschnitt")
        service.default_price = "31.00"
        service.name_de = "Neuer Name"
        service.save()
        OpeningHours.objects.filter(weekday=0).update(closes="19:30")
    html = text(get(client, A))
    assert "31,00" in html and "Neuer Name" in html
    assert "09:00–19:30" in html
    assert "Kiezschnitt Haarschnitt" not in html


def test_empty_shop_renders(client, shop_a):
    """Spec 7: no Services and no Opening Hours still renders."""
    response = get(client, A)
    html = text(response)
    assert response.status_code == 200
    assert "Noch keine Leistungen" in html
    assert html.count("Geschlossen") == 7
    assert "No services yet" in text(get(client, A, "/en/"))


def test_opening_hours_display(client, site_a):
    """Spec 8: Monday first, Sunday last, lunch break shows both intervals, closed labelled."""
    html = text(get(client, A))
    days = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    positions = [html.index(f">{d}<") for d in days]
    assert positions == sorted(positions)
    assert "09:00–13:00, 14:00–18:00" in html
    wednesday = html[positions[2] : positions[3]]
    assert wednesday.index("09:00–13:00") < wednesday.index("14:00–18:00")
    tuesday = html[positions[1] : positions[2]]
    assert "Geschlossen" in tuesday


@pytest.mark.parametrize("path", ["/de/", "/fr/", "/de/foo/"])
def test_unsupported_language_prefixes_are_404(client, site_a, path):
    """Spec 9: German has no prefix and French doesn't exist."""
    assert get(client, A, path).status_code == 404


def test_hreflang_and_language_switch(client, site_a):
    """Spec 9: alternates and a switch with links to both languages."""
    for path in ("/", "/en/"):
        html = text(get(client, A, path))
        assert re.search(r'<link rel="alternate" hreflang="de" href="[^"]*/">', html)
        assert re.search(r'<link rel="alternate" hreflang="en" href="[^"]*/en/">', html)
        nav = html[html.index('class="language-switch"') :]
        assert 'href="/"' in nav and 'href="/en/"' in nav


@pytest.mark.parametrize("design", ["placeholder", "kiezschnitt", "fadenlicht"])
def test_css_per_design(client, shop_a, design):
    """Spec 10: each design links its own stylesheet, and the file exists."""
    from django.conf import settings

    shop_a.design = design
    shop_a.save()
    html = text(get(client, A))
    assert f'href="/static/sites/{design}/site.css"' in html
    assert (settings.BASE_DIR / "static" / "sites" / design / "site.css").is_file()


class _Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        self.refs += [v for k, v in attrs if k in ("src", "href") and v]


@pytest.mark.parametrize("path", ["/", "/en/"])
@pytest.mark.parametrize("design", ["placeholder", "kiezschnitt", "fadenlicht"])
def test_no_external_resources(client, site_a, design, path):
    """Spec 11 (ADR-0006): only relative URLs or the Shop's own domain."""
    site_a.design = design
    site_a.save()
    parser = _Refs()
    parser.feed(text(get(client, A, path)))
    assert parser.refs
    for ref in parser.refs:
        host = urlsplit(ref).hostname
        assert host in (None, A), ref


def test_routing_unchanged(client, shop_a):
    """Spec 12: platform domain and unknown hosts don't serve the Site; www redirects."""
    from django.conf import settings

    ShopDomainFactory(shop=shop_a, domain="www.kiezschnitt.localhost")
    assert get(client, settings.PLATFORM_DOMAIN).status_code == 404
    assert get(client, settings.PLATFORM_DOMAIN, "/en/").status_code == 404
    assert get(client, "unknown.localhost").status_code == 404
    response = get(client, "www.kiezschnitt.localhost")
    assert response.status_code == 301
    assert urlsplit(response["Location"]).hostname == A


def test_no_mixed_languages(client, site_a):
    """Spec 14: UI labels are all in the page's language."""
    de, en = text(get(client, A)), text(get(client, A, "/en/"))
    for label in ("Opening Hours", "Services<", "Closed", "No services"):
        assert label not in de
    for label in ("Öffnungszeiten", "Leistungen", "Geschlossen", "Montag"):
        assert label not in en


def test_other_shop_without_services_has_none_of_a(client, site_a):
    """Spec 3: a Shop with no Services doesn't borrow another Shop's."""
    other = ShopFactory(name="Leer", slug="leer")
    ShopDomainFactory(shop=other, domain="leer.localhost", is_primary=True)
    ServiceFactory(shop=site_a)
    html = text(get(client, "leer.localhost"))
    assert "Kiezschnitt" not in html
    assert "Noch keine Leistungen" in html
