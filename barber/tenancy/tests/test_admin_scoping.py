"""The internal admin respects tenant boundaries (M3; ADR-0004, ADR-0007, ADR-0009).

Operators work across Shops by design. While an Operator is editing Shop A, nothing in the admin
may show, change, create or delete Shop B's data, even with guessed IDs, hand-edited URLs, POSTs,
bulk actions or query-string filters. Every admin request goes to the platform domain.

The "spec N" numbers refer to the M3 behaviour list.
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from django.contrib import admin
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse

from barber.booking.models import Absence, Appointment, Closure, RotaPattern
from barber.booking.tests.admin_support import barber_form, period_form, rota_pattern_form
from barber.booking.tests.factories import make_absence, make_appointment, make_barber, make_rota
from barber.booking.tests.helpers import local
from barber.shops.models import Barber, OpeningHours, Service
from barber.shops.tests.factories import OpeningHoursFactory, ServiceFactory
from barber.tenancy.context import get_current_shop, shop_context
from barber.tenancy.models import ShopOwnedModel

pytestmark = pytest.mark.django_db

SELECTOR = "/admin/select-shop/"


# --- One description per Shop-owned model, so each isolation test runs for both ------------------


@dataclass(frozen=True)
class Kind:
    model: type
    make_ordinary: Callable  # (shop, index) -> an unremarkable row of that Shop
    make_marked: Callable  # (shop) -> a row whose values are recognisable in a response body
    markers: Callable  # (obj) -> strings that must never appear in another Shop's pages
    add_payload: Callable  # (shop) -> valid add-form POST data for a new row of that Shop
    hacked_payload: Callable  # (obj) -> valid change-form POST data that alters the row
    # What the Operator may do with this model. Tests that need a permission the admin withholds
    # are skipped here; the withholding itself is tested in barber/booking/tests/test_admin.py.
    can_add: bool = True
    can_change: bool = True
    can_delete: bool = True

    def url(self, action, *args):
        meta = self.model._meta
        return reverse(f"admin:{meta.app_label}_{meta.model_name}_{action}", args=args)

    def snapshot(self, obj):
        return dict(self.model.unscoped.filter(pk=obj.pk).values().get())

    def allows_page(self, page):
        return {"add": self.can_add, "delete": self.can_delete}.get(page, True)


SERVICE = Kind(
    model=Service,
    make_ordinary=lambda shop, i: ServiceFactory(shop=shop, name_de=f"Schnitt {i}"),
    make_marked=lambda shop: ServiceFactory(
        shop=shop,
        name_de="Fadenlicht Spezial",
        name_en="Fadenlicht Special",
        description_de="Geheimer Fadenlicht-Hinweis",
        description_en="Secret Fadenlicht hint",
        default_price=Decimal("77.77"),
        default_duration_minutes=47,
    ),
    markers=lambda o: [o.name_de, o.name_en, o.description_de, o.description_en],
    add_payload=lambda shop: {
        "name_de": "Bartpflege",
        "name_en": "Beard trim",
        "description_de": "",
        "description_en": "",
        "default_price": "15.00",
        "default_duration_minutes": "20",
    },
    hacked_payload=lambda o: {
        "name_de": "Gehackt",
        "name_en": "Hacked",
        "description_de": "",
        "description_en": "",
        "default_price": "1.00",
        "default_duration_minutes": "5",
    },
)

OPENING_HOURS = Kind(
    model=OpeningHours,
    make_ordinary=lambda shop, i: OpeningHoursFactory(shop=shop, weekday=i),
    make_marked=lambda shop: OpeningHoursFactory(
        shop=shop, weekday=3, opens=datetime.time(7, 13), closes=datetime.time(21, 47)
    ),
    markers=lambda o: ["7:13", ":47"],
    add_payload=lambda shop: {"weekday": "5", "opens": "10:00:00", "closes": "19:00:00"},
    hacked_payload=lambda o: {"weekday": "3", "opens": "08:00:00", "closes": "20:00:00"},
)


# --- The booking models: Barbers, Rota, Closures, Absences and Appointments ----------------------

MARKED_YEAR = "2031"  # only Shop B's marked rows are dated in 2031


def a_new_barber(shop):
    return make_barber(shop, f"Hinzu {Barber.unscoped.count()}", 5)


def day(year, month, number):
    return datetime.date(year, month, number)


BARBER = Kind(
    model=Barber,
    make_ordinary=lambda shop, i: make_barber(shop, f"Barber {i}", i),
    make_marked=lambda shop: make_barber(shop, "Fadenbart Zoltan Spezial", 7),
    markers=lambda o: [o.name],
    add_payload=lambda shop: barber_form(name="Neuer Barber", display_order=3),
    hacked_payload=lambda o: barber_form(name="Gehackt", display_order=9),
    can_delete=False,  # Barbers are never deleted; the leaving date retires them
)

ROTA_PATTERN = Kind(
    model=RotaPattern,
    make_ordinary=lambda shop, i: make_rota(
        make_barber(shop, f"Rota-Barber {i}", i), {}, starts_on=day(2027, 6, 7)
    ),
    make_marked=lambda shop: make_rota(
        make_barber(shop, "Fadenbart Rota-Meister", 7), {}, starts_on=day(2031, 7, 19)
    ),
    markers=lambda o: [o.barber.name],
    add_payload=lambda shop: rota_pattern_form(a_new_barber(shop), "2027-06-07"),
    hacked_payload=lambda o: rota_pattern_form(o.barber, "2027-09-06"),
)


def make_closure_in(shop, first_day, last_day, start="09:00", end="12:00"):
    with shop_context(shop):
        return Closure.objects.create(
            starts_at=local(first_day, start), ends_at=local(last_day, end)
        )


CLOSURE = Kind(
    model=Closure,
    make_ordinary=lambda shop, i: make_closure_in(shop, day(2027, 5, 3 + i), day(2027, 5, 3 + i)),
    make_marked=lambda shop: make_closure_in(
        shop, day(2031, 7, 19), day(2031, 7, 19), start="07:13", end="21:47"
    ),
    markers=lambda o: [MARKED_YEAR],
    add_payload=lambda shop: period_form("2027-08-02", "2027-08-02", "09:00:00", "12:00:00"),
    hacked_payload=lambda o: period_form("2027-09-06", "2027-09-06", "08:00:00", "20:00:00"),
)


def make_absence_in(shop, label, order, first_day, last_day, start="09:00", end="12:00"):
    barber = make_barber(shop, f"{label} {order}", order)
    return make_absence(barber, local(first_day, start), local(last_day, end))


ABSENCE = Kind(
    model=Absence,
    make_ordinary=lambda shop, i: make_absence_in(
        shop, "Abwesend", i, day(2027, 5, 3 + i), day(2027, 5, 3 + i)
    ),
    make_marked=lambda shop: make_absence_in(
        shop, "Fadenbart Abwesend", 7, day(2031, 7, 19), day(2031, 7, 19), "07:13", "21:47"
    ),
    markers=lambda o: [o.barber.name, MARKED_YEAR],
    add_payload=lambda shop: (
        {"barber": a_new_barber(shop).pk}
        | period_form("2027-08-02", "2027-08-02", "09:00:00", "12:00:00")
    ),
    hacked_payload=lambda o: (
        {"barber": o.barber_id} | period_form("2027-09-06", "2027-09-06", "08:00:00", "20:00:00")
    ),
)


def make_appointment_in(shop, order, barber_name, service_name):
    barber = make_barber(shop, f"{barber_name} {order}", order)
    service = ServiceFactory(
        shop=shop, name_de=f"{service_name} {order}", name_en=f"{service_name} {order}"
    )
    return make_appointment(barber, service, local(day(2027, 5, 3 + order), "10:00"))


APPOINTMENT = Kind(
    model=Appointment,
    make_ordinary=lambda shop, i: make_appointment_in(shop, i, "Barber", "Schnitt"),
    make_marked=lambda shop: make_appointment_in(
        shop, 7, "Fadenbart Terminmeister", "Fadenlicht Termin"
    ),
    markers=lambda o: [o.barber.name, o.service.name_de],
    add_payload=lambda shop: {},
    hacked_payload=lambda o: {"status": "cancelled", "note": "Gehackt"},
    # Appointments are read-only in the admin; they are made and changed in the booking screens.
    can_add=False,
    can_change=False,
    can_delete=False,
)


@pytest.fixture(
    params=[SERVICE, OPENING_HOURS, BARBER, ROTA_PATTERN, CLOSURE, ABSENCE, APPOINTMENT],
    ids=["service", "opening_hours", "barber", "rota_pattern", "closure", "absence", "appointment"],
)
def kind(request):
    return request.param


def require(kind, *permissions):
    """Skip a test that needs an add, change or delete the model's admin does not offer."""
    for permission in permissions:
        if not getattr(kind, f"can_{permission}"):
            pytest.skip(f"The {kind.model.__name__} admin offers no {permission}.")


@pytest.fixture
def shops_with_data(kind, shop_a, shop_b):
    """Two ordinary rows for Shop A, one marked row and two ordinary rows for Shop B."""
    a_rows = [kind.make_ordinary(shop_a, i) for i in range(2)]
    b_marked = kind.make_marked(shop_b)
    b_rows = [b_marked, *(kind.make_ordinary(shop_b, i + 4) for i in range(2))]
    return a_rows, b_rows


def assert_no_markers(body, kind, obj):
    text = body.decode() if isinstance(body, bytes) else body
    for marker in kind.markers(obj):
        if marker:
            assert marker not in text


def listed_pks(response):
    return {obj.pk for obj in response.context["cl"].result_list}


# --- Spec 1: login required ----------------------------------------------------------------------

ADMIN_PAGES = [
    SELECTOR,
    "/admin/",
    "/admin/shops/service/",
    "/admin/shops/openinghours/",
    "/admin/shops/shop/",
    "/admin/shops/barber/",
    "/admin/booking/rotapattern/",
    "/admin/booking/closure/",
    "/admin/booking/absence/",
    "/admin/booking/appointment/",
]


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_anonymous_visitor_is_sent_to_the_admin_login(client, path):
    """Spec 1."""
    response = client.get(path, HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 302
    assert urlsplit(response.url).path == reverse("admin:login")


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_logged_in_account_without_staff_status_is_sent_to_the_admin_login(
    client, non_staff_user, path
):
    """Spec 1."""
    client.force_login(non_staff_user)

    response = client.get(path, HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 302
    assert urlsplit(response.url).path == reverse("admin:login")


def test_anonymous_visitor_cannot_select_a_shop(client, shop_a):
    """Spec 1."""
    response = client.post(SELECTOR, {"shop": shop_a.pk}, HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 302
    assert urlsplit(response.url).path == reverse("admin:login")
    assert "selected_shop_id" not in client.session


def test_account_without_staff_status_cannot_select_a_shop(client, non_staff_user, shop_a):
    """Spec 1."""
    client.force_login(non_staff_user)

    client.post(SELECTOR, {"shop": shop_a.pk}, HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert "selected_shop_id" not in client.session


def test_selector_lives_at_the_documented_url():
    """Interface: /admin/select-shop/ is named admin_select_shop."""
    assert reverse("admin_select_shop") == SELECTOR


# --- Spec 2: no Shop selected --------------------------------------------------------------------

SHOP_OWNED_PAGES = ["changelist", "add", "change", "delete", "history"]


def page_url(kind, page, obj):
    args = [obj.pk] if page in ("change", "delete", "history") else []
    return kind.url(page, *args)


@pytest.mark.parametrize("page", SHOP_OWNED_PAGES)
def test_shop_owned_page_without_a_selected_shop_redirects_to_the_selector(
    admin_session, kind, shop_a, page
):
    """Spec 2: no 500, no NoCurrentShop."""
    obj = kind.make_ordinary(shop_a, 0)
    url = page_url(kind, page, obj)

    response = admin_session.get(url)

    assert response.status_code == 302
    target = urlsplit(response.url)
    assert target.path == SELECTOR
    assert parse_qs(target.query)["next"] == [url]


@pytest.mark.parametrize("page", SHOP_OWNED_PAGES)
def test_redirect_to_the_selector_carries_a_message(admin_session, kind, shop_a, page):
    """Spec 2."""
    obj = kind.make_ordinary(shop_a, 0)

    response = admin_session.get(page_url(kind, page, obj))

    assert list(get_messages(response.wsgi_request))


def test_posting_to_a_shop_owned_page_without_a_selected_shop_changes_nothing(
    admin_session, kind, shop_a
):
    """Spec 2."""
    obj = kind.make_ordinary(shop_a, 0)
    before = kind.snapshot(obj)

    response = admin_session.post(kind.url("change", obj.pk), kind.hacked_payload(obj))
    admin_session.post(kind.url("delete", obj.pk), {"post": "yes"})

    assert response.status_code == 302
    assert urlsplit(response.url).path == SELECTOR
    assert kind.snapshot(obj) == before


def test_shop_owned_page_for_a_missing_object_without_a_selected_shop_still_redirects(
    admin_session, kind
):
    """Spec 2: even a guessed ID that exists nowhere must not raise."""
    response = admin_session.get(kind.url("change", 999999))

    assert response.status_code == 302
    assert urlsplit(response.url).path == SELECTOR


# --- Spec 3: lists -------------------------------------------------------------------------------


def test_changelist_shows_only_the_selected_shops_rows(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 3."""
    a_rows, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("changelist"))

    assert response.status_code == 200
    assert listed_pks(response) == {o.pk for o in a_rows}
    assert_no_markers(response.content, kind, b_rows[0])


def test_changelist_count_reflects_only_the_selected_shops_rows(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 3: the 'N total' figure must not leak how many rows other Shops have."""
    a_rows, _ = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("changelist"))

    cl = response.context["cl"]
    assert cl.result_count == len(a_rows)
    assert cl.full_result_count == len(a_rows)


# --- Spec 4: the Operator can always see which Shop they are editing -----------------------------


@pytest.mark.parametrize("page", SHOP_OWNED_PAGES)
def test_every_shop_owned_page_names_the_selected_shop_with_a_link_to_change_it(
    admin_session, kind, shop_a, shop_b, page
):
    """Spec 4."""
    if not kind.allows_page(page):
        pytest.skip(f"The {kind.model.__name__} admin refuses the {page} page.")
    obj = kind.make_ordinary(shop_a, 0)
    admin_session.select(shop_a)

    response = admin_session.get(page_url(kind, page, obj))

    body = response.content.decode()
    assert response.status_code == 200
    assert "Kiezschnitt" in body
    assert SELECTOR in body


def test_page_says_you_are_editing_the_selected_shop_in_english(admin_session, kind, shop_a):
    """Spec 4 and 20: the UI copy is 'You are editing: <Shop name>'."""
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("changelist"), HTTP_ACCEPT_LANGUAGE="en")

    assert "You are editing: Kiezschnitt" in response.content.decode()


def test_page_names_the_new_shop_after_switching(admin_session, kind, shop_a, shop_b):
    """Spec 4."""
    admin_session.select(shop_a)
    admin_session.select(shop_b)

    response = admin_session.get(kind.url("changelist"))

    body = response.content.decode()
    assert "Fadenlicht" in body
    assert "You are editing: Kiezschnitt" not in body


# --- Spec 5: guessed ID, read --------------------------------------------------------------------


def test_guessed_id_of_another_shops_object_shows_none_of_its_data(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 5: a 404, or Django's standard 'doesn't exist' redirect, and no B data."""
    _, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("change", b_rows[0].pk))

    assert response.status_code in (302, 404)
    assert_no_markers(response.content, kind, b_rows[0])
    if response.status_code == 302:
        assert urlsplit(response.url).path != kind.url("change", b_rows[0].pk)


def test_guessed_id_redirect_followed_still_shows_none_of_the_other_shops_data(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 5."""
    _, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("change", b_rows[0].pk), follow=True)

    assert_no_markers(response.content, kind, b_rows[0])


# --- Spec 6: guessed ID, write -------------------------------------------------------------------


def test_posting_a_valid_change_to_another_shops_object_leaves_it_unchanged(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 6."""
    _, b_rows = shops_with_data
    target = b_rows[0]
    before = kind.snapshot(target)
    admin_session.select(shop_a)

    admin_session.post(kind.url("change", target.pk), kind.hacked_payload(target))

    assert kind.snapshot(target) == before


def test_changing_the_selected_shops_own_object_works(admin_session, kind, shop_a):
    """Spec 6 (control): the payloads used above are valid, so the refusal is about the Shop."""
    require(kind, "change")
    obj = kind.make_ordinary(shop_a, 3)
    before = kind.snapshot(obj)
    admin_session.select(shop_a)

    response = admin_session.post(kind.url("change", obj.pk), kind.hacked_payload(obj))

    assert response.status_code == 302
    assert kind.snapshot(obj) != before


# --- Spec 7: guessed ID, delete ------------------------------------------------------------------


def test_opening_the_delete_page_of_another_shops_object_shows_none_of_its_data(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 7: a model whose admin refuses deletion answers 403 instead, which is as safe."""
    _, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("delete", b_rows[0].pk))

    assert response.status_code in (302, 404) + (() if kind.can_delete else (403,))
    assert_no_markers(response.content, kind, b_rows[0])
    assert kind.model.unscoped.filter(pk=b_rows[0].pk).exists()


def test_confirming_the_deletion_of_another_shops_object_keeps_it(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 7."""
    _, b_rows = shops_with_data
    before = kind.snapshot(b_rows[0])
    admin_session.select(shop_a)

    admin_session.post(kind.url("delete", b_rows[0].pk), {"post": "yes"})

    assert kind.snapshot(b_rows[0]) == before


def test_deleting_the_selected_shops_own_object_works(admin_session, kind, shop_a):
    """Spec 7 (control)."""
    require(kind, "delete")
    obj = kind.make_ordinary(shop_a, 0)
    admin_session.select(shop_a)

    admin_session.post(kind.url("delete", obj.pk), {"post": "yes"})

    assert not kind.model.unscoped.filter(pk=obj.pk).exists()


# --- Spec 8: guessed ID, history -----------------------------------------------------------------


def test_history_page_of_another_shops_object_shows_none_of_its_data(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 8."""
    _, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("history", b_rows[0].pk), follow=True)

    assert_no_markers(response.content, kind, b_rows[0])


def test_history_page_of_another_shops_object_is_not_served(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 8: a 404 or the standard 'doesn't exist' redirect, never a 200."""
    _, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("history", b_rows[0].pk))

    assert response.status_code in (302, 404)


# --- Spec 9: bulk delete -------------------------------------------------------------------------


def bulk_delete_data(selected, **extra):
    return {"action": "delete_selected", "_selected_action": [o.pk for o in selected]} | extra


def test_bulk_delete_confirmation_page_never_shows_other_shops_data(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 9: the confirmation step."""
    require(kind, "delete")
    a_rows, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.post(
        kind.url("changelist"), bulk_delete_data([a_rows[0], b_rows[0], b_rows[1]])
    )

    assert response.status_code == 200
    assert_no_markers(response.content, kind, b_rows[0])


def test_bulk_delete_with_a_mix_of_shops_deletes_only_the_selected_shops_rows(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 9: the final POST."""
    require(kind, "delete")
    a_rows, b_rows = shops_with_data
    b_before = [kind.snapshot(o) for o in b_rows]
    admin_session.select(shop_a)

    admin_session.post(
        kind.url("changelist"), bulk_delete_data([a_rows[0], b_rows[0], b_rows[1]], post="yes")
    )

    assert not kind.model.unscoped.filter(pk=a_rows[0].pk).exists()
    assert kind.model.unscoped.filter(pk=a_rows[1].pk).exists()
    assert [kind.snapshot(o) for o in b_rows] == b_before


def test_bulk_delete_of_only_another_shops_rows_deletes_nothing(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 9."""
    a_rows, b_rows = shops_with_data
    admin_session.select(shop_a)

    admin_session.post(kind.url("changelist"), bulk_delete_data(b_rows, post="yes"))

    assert kind.model.unscoped.filter(pk__in=[o.pk for o in b_rows]).count() == len(b_rows)
    assert kind.model.unscoped.filter(pk__in=[o.pk for o in a_rows]).count() == len(a_rows)


# --- Spec 10: adding -----------------------------------------------------------------------------


def test_add_form_has_no_shop_field(admin_session, kind, shop_a):
    """Spec 10."""
    require(kind, "add")
    admin_session.select(shop_a)

    response = admin_session.get(kind.url("add"))

    assert "shop" not in response.context["adminform"].form.fields


def test_object_added_in_the_admin_belongs_to_the_selected_shop(
    admin_session, kind, shop_a, shop_b
):
    """Spec 10."""
    require(kind, "add")
    admin_session.select(shop_a)
    payload = kind.add_payload(shop_a)  # may create what the new row links to, so before the count
    existing = set(kind.model.unscoped.values_list("pk", flat=True))

    response = admin_session.post(kind.url("add"), payload)

    assert response.status_code == 302
    created = kind.model.unscoped.exclude(pk__in=existing)
    assert [o.shop_id for o in created] == [shop_a.pk]


def test_adding_with_another_shops_id_smuggled_in_never_creates_it_in_that_shop(
    admin_session, kind, shop_a, shop_b
):
    """Spec 10: created in A, or rejected, but never in B."""
    require(kind, "add")
    admin_session.select(shop_a)
    payload = kind.add_payload(shop_a)
    existing = set(kind.model.unscoped.values_list("pk", flat=True))

    admin_session.post(kind.url("add"), payload | {"shop": shop_b.pk})

    created = kind.model.unscoped.exclude(pk__in=existing)
    assert {o.shop_id for o in created} <= {shop_a.pk}


# --- Spec 11: query-string filters ---------------------------------------------------------------


@pytest.mark.parametrize("param", ["shop", "shop__id__exact", "shop_id"])
def test_query_string_filter_on_another_shop_never_lists_its_rows(
    admin_session, kind, shops_with_data, shop_a, shop_b, param
):
    """Spec 11: Django may answer with the changelist, a ?e=1 redirect or an error page."""
    _, b_rows = shops_with_data
    admin_session.select(shop_a)

    response = admin_session.get(f"{kind.url('changelist')}?{param}={shop_b.pk}", follow=True)

    assert_no_markers(response.content, kind, b_rows[0])
    if response.status_code == 200 and "cl" in (response.context or {}):
        assert listed_pks(response).isdisjoint({o.pk for o in b_rows})


@pytest.mark.parametrize("param", ["shop", "shop__id__exact", "shop_id"])
def test_query_string_filter_never_causes_a_server_error(
    admin_session, kind, shops_with_data, shop_a, shop_b, param
):
    """Spec 11."""
    admin_session.select(shop_a)

    response = admin_session.get(f"{kind.url('changelist')}?{param}={shop_b.pk}")

    assert response.status_code < 500


# --- Spec 12: switching --------------------------------------------------------------------------


def test_selector_lists_all_shops(admin_session, shop_a, shop_b):
    """Spec 12: GET lists all Shops."""
    response = admin_session.get(SELECTOR)

    body = response.content.decode()
    assert response.status_code == 200
    assert "Kiezschnitt" in body
    assert "Fadenlicht" in body


def test_selecting_a_shop_stores_it_in_the_session_and_goes_to_the_admin_index(
    admin_session, shop_a
):
    """Spec 12."""
    response = admin_session.select(shop_a)

    assert admin_session.selected_shop_id == shop_a.pk
    assert response.status_code == 302
    assert response.url == reverse("admin:index")


def test_after_switching_to_another_shop_the_changelists_show_only_its_rows(
    admin_session, kind, shops_with_data, shop_a, shop_b
):
    """Spec 12."""
    a_rows, b_rows = shops_with_data
    admin_session.select(shop_a)
    admin_session.select(shop_b)

    response = admin_session.get(kind.url("changelist"))

    assert listed_pks(response) == {o.pk for o in b_rows}


def test_selecting_a_shop_sends_the_operator_on_to_a_safe_next_page(admin_session, shop_a):
    """Spec 12."""
    response = admin_session.post(SELECTOR + "?next=/admin/shops/service/", {"shop": shop_a.pk})

    assert response.status_code == 302
    assert response.url == "/admin/shops/service/"


def test_selecting_a_shop_honours_next_sent_in_the_form(admin_session, shop_a):
    """Spec 12."""
    response = admin_session.post(SELECTOR, {"shop": shop_a.pk, "next": "/admin/shops/service/"})

    assert response.url == "/admin/shops/service/"


@pytest.mark.parametrize(
    "unsafe_next",
    ["https://evil.example/", "//evil.example/", "http://admin.localhost.evil.example/x"],
)
def test_selecting_a_shop_ignores_a_next_page_on_another_host(admin_session, shop_a, unsafe_next):
    """Spec 12: open redirects fall back to the admin index."""
    response = admin_session.post(SELECTOR, {"shop": shop_a.pk, "next": unsafe_next})

    assert response.status_code == 302
    assert response.url == reverse("admin:index")


@pytest.mark.parametrize("bad_id", ["999999", "abc", "", "-1"])
def test_selecting_a_shop_that_does_not_exist_keeps_the_current_selection(
    admin_session, shop_a, bad_id
):
    """Spec 12: the selection is unchanged and an error is shown."""
    admin_session.select(shop_a)

    response = admin_session.post(SELECTOR, {"shop": bad_id})

    assert response.status_code < 500
    assert admin_session.selected_shop_id == shop_a.pk


@pytest.mark.parametrize("bad_id", ["999999", "abc"])
def test_selecting_a_shop_that_does_not_exist_shows_an_error(admin_session, shop_a, bad_id):
    """Spec 12: an error message, or the selector shown again with an error."""
    response = admin_session.post(SELECTOR, {"shop": bad_id}, follow=True)

    levels = [m.level_tag for m in response.context["messages"]]
    assert "error" in levels
    assert "selected_shop_id" not in admin_session.client.session


def test_selecting_a_nonexistent_shop_when_none_was_selected_selects_nothing(admin_session):
    """Spec 12."""
    admin_session.post(SELECTOR, {"shop": "999999"})

    assert admin_session.selected_shop_id is None


def test_opening_the_selector_never_changes_the_selection(admin_session, shop_a, shop_b):
    """Spec 12: GET is safe, even with a shop parameter."""
    admin_session.select(shop_a)

    admin_session.get(SELECTOR)
    admin_session.get(f"{SELECTOR}?shop={shop_b.pk}")

    assert admin_session.selected_shop_id == shop_a.pk


def test_selecting_a_shop_without_a_csrf_token_is_refused(operator, shop_a):
    """Spec 12."""
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(operator)

    response = strict.post(SELECTOR, {"shop": shop_a.pk}, HTTP_HOST=settings.PLATFORM_DOMAIN)

    assert response.status_code == 403
    assert "selected_shop_id" not in strict.session


def test_selecting_a_shop_with_a_csrf_token_works(operator, shop_a):
    """Spec 12 (control): the refusal above is because of the missing token."""
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(operator)
    page = strict.get(SELECTOR, HTTP_HOST=settings.PLATFORM_DOMAIN)
    token = page.cookies[settings.CSRF_COOKIE_NAME].value

    strict.post(
        SELECTOR,
        {"shop": shop_a.pk, "csrfmiddlewaretoken": token},
        HTTP_HOST=settings.PLATFORM_DOMAIN,
    )

    assert strict.session["selected_shop_id"] == shop_a.pk


# --- Spec 13: sessions are separate --------------------------------------------------------------


def test_two_operators_can_edit_different_shops_at_the_same_time(
    admin_session, second_admin_session, kind, shops_with_data, shop_a, shop_b
):
    """Spec 13."""
    a_rows, b_rows = shops_with_data
    admin_session.select(shop_a)
    second_admin_session.select(shop_b)

    first = admin_session.get(kind.url("changelist"))
    second = second_admin_session.get(kind.url("changelist"))

    assert listed_pks(first) == {o.pk for o in a_rows}
    assert listed_pks(second) == {o.pk for o in b_rows}


def test_one_operator_switching_shop_does_not_affect_the_other(
    admin_session, second_admin_session, shop_a, shop_b
):
    """Spec 13."""
    admin_session.select(shop_a)
    second_admin_session.select(shop_a)

    second_admin_session.select(shop_b)

    assert admin_session.selected_shop_id == shop_a.pk
    assert second_admin_session.selected_shop_id == shop_b.pk


def test_logging_out_drops_the_selected_shop(admin_session, operator, kind, shop_a):
    """Spec 13."""
    admin_session.select(shop_a)

    admin_session.post(reverse("admin:logout"))
    assert admin_session.selected_shop_id is None  # checked before logging in again

    admin_session.client.force_login(operator)
    assert admin_session.selected_shop_id is None
    response = admin_session.get(kind.url("changelist"))
    assert response.status_code == 302
    assert urlsplit(response.url).path == SELECTOR


# --- Spec 14: selected Shop deleted --------------------------------------------------------------


@pytest.mark.parametrize("page", SHOP_OWNED_PAGES)
def test_deleting_the_selected_shop_behaves_like_no_shop_selected(
    admin_session, kind, shop_a, shop_b, page
):
    """Spec 14: redirect to the selector, no 500."""
    other = kind.make_ordinary(shop_b, 0)
    admin_session.select(shop_a)
    shop_a.delete()

    response = admin_session.get(page_url(kind, page, other))

    assert response.status_code == 302
    assert urlsplit(response.url).path == SELECTOR


def test_selector_still_opens_after_the_selected_shop_was_deleted(admin_session, shop_a, shop_b):
    """Spec 14."""
    admin_session.select(shop_a)
    shop_a.delete()

    response = admin_session.get(SELECTOR)

    body = response.content.decode()
    assert response.status_code == 200
    assert "Fadenlicht" in body
    assert "Kiezschnitt" not in body


# --- Spec 15: no leak after a request ------------------------------------------------------------


def test_no_current_shop_is_left_behind_after_admin_requests(
    admin_session, kind, shops_with_data, shop_a
):
    """Spec 15: after pages, redirects, 404s, writes and refusals alike."""
    _, b_rows = shops_with_data
    assert get_current_shop() is None

    admin_session.get(kind.url("changelist"))  # redirect, no Shop yet
    assert get_current_shop() is None
    admin_session.select(shop_a)
    assert get_current_shop() is None
    admin_session.get(kind.url("changelist"))
    assert get_current_shop() is None
    admin_session.get(kind.url("change", b_rows[0].pk))  # not found
    assert get_current_shop() is None
    admin_session.post(kind.url("add"), kind.add_payload(shop_a))
    assert get_current_shop() is None
    admin_session.post(kind.url("delete", b_rows[0].pk), {"post": "yes"})
    assert get_current_shop() is None


# --- Spec 19: every Shop-owned model's admin is scoped -------------------------------------------


def test_every_admin_of_a_shop_owned_model_is_a_shop_scoped_admin():
    """Spec 19: covers future models automatically."""
    from barber.tenancy.admin import ShopScopedAdmin

    unscoped = [
        f"{model.__name__}: {type(model_admin).__name__}"
        for model, model_admin in admin.site._registry.items()
        if issubclass(model, ShopOwnedModel) and not isinstance(model_admin, ShopScopedAdmin)
    ]

    assert unscoped == []


def test_service_and_opening_hours_are_registered_with_a_scoped_admin():
    """Spec 19: makes sure the check above is not passing for lack of registrations."""
    from barber.tenancy.admin import ShopScopedAdmin

    registered = admin.site._registry

    assert isinstance(registered[Service], ShopScopedAdmin)
    assert isinstance(registered[OpeningHours], ShopScopedAdmin)


@pytest.mark.parametrize(
    "model", [Barber, RotaPattern, Closure, Absence, Appointment], ids=lambda m: m.__name__
)
def test_booking_models_are_registered_with_a_scoped_admin(model):
    """Spec 19: Barbers, Rota patterns, Closures, Absences and Appointments each have an admin."""
    from barber.tenancy.admin import ShopScopedAdmin

    assert model in admin.site._registry
    assert isinstance(admin.site._registry[model], ShopScopedAdmin)


# --- Spec 20: translatable copy ------------------------------------------------------------------


@pytest.mark.parametrize("language", ["de", "en"])
def test_selector_page_renders_in_both_languages(admin_session, shop_a, shop_b, language):
    """Spec 20."""
    response = admin_session.get(SELECTOR, HTTP_ACCEPT_LANGUAGE=language)

    body = response.content.decode()
    assert response.status_code == 200
    assert f'lang="{language}"' in body
    assert "Kiezschnitt" in body


@pytest.mark.parametrize("language", ["de", "en"])
def test_redirect_message_for_a_missing_selection_renders_in_both_languages(
    admin_session, kind, shop_a, language
):
    """Spec 20."""
    response = admin_session.get(kind.url("changelist"), HTTP_ACCEPT_LANGUAGE=language, follow=True)

    assert response.status_code == 200
    assert response.context["messages"] is not None


# --- Review fixes --------------------------------------------------------------------------------


def test_no_admin_offers_autocomplete_into_shop_owned_data_yet():
    """Django's autocomplete endpoint lives on the AdminSite, outside ShopScopedAdmin's Shop
    context. The first admin that needs it for a Shop-owned target must scope that endpoint
    (with tests) and then update this test."""
    from django.contrib import admin

    from barber.tenancy.models import ShopOwnedModel

    offenders = [
        f"{model._meta.label}.{name}"
        for model, model_admin in admin.site._registry.items()
        for name in model_admin.autocomplete_fields
        if issubclass(model._meta.get_field(name).related_model, ShopOwnedModel)
    ]

    assert offenders == []


def test_admin_index_does_not_list_recent_edits_from_other_shops(admin_session, shop_a, shop_b):
    """The index's "Recent actions" panel is not Shop-scoped, so it is hidden."""
    from barber.shops.tests.factories import ServiceFactory

    service_b = ServiceFactory(shop=shop_b, name_de="Fadenlicht Spezial", name_en="")
    admin_session.select(shop_b)
    admin_session.post(
        reverse("admin:shops_service_change", args=[service_b.pk]),
        {
            "name_de": "Fadenlicht Spezial",
            "name_en": "Fadenlicht Special",
            "description_de": "",
            "description_en": "",
            "default_price": "40.00",
            "default_duration_minutes": "45",
        },
        follow=True,  # shows (and so consumes) the "was changed" message in Shop B's context
    )
    admin_session.select(shop_a, follow=True)

    response = admin_session.get(reverse("admin:index"))

    assert response.status_code == 200
    assert b"Fadenlicht Spezial" not in response.content
    assert b"Fadenlicht Special" not in response.content
