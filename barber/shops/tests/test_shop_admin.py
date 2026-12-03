"""The Shop admin (platform data) and the Service admin form in the internal admin (M3).

Shop and ShopDomain are platform data, so the Shop admin works without a selected Shop and lists
every Shop. Deleting a Shop in the admin is disabled on purpose; offboarding is a separate process
(ADR-0008). The "spec N" numbers refer to the M3 behaviour list.
"""

import pytest
from django.urls import reverse

from barber.shops.models import Shop, ShopDomain
from barber.shops.tests.factories import ShopDomainFactory

pytestmark = pytest.mark.django_db


def domain_formset(existing=(), new=()):
    """POST data for the inline domains: existing = ShopDomain rows, new = (domain, primary)."""
    data = {
        "domains-TOTAL_FORMS": str(len(existing) + len(new)),
        "domains-INITIAL_FORMS": str(len(existing)),
        "domains-MIN_NUM_FORMS": "0",
        "domains-MAX_NUM_FORMS": "1000",
    }
    for i, row in enumerate(existing):
        data[f"domains-{i}-id"] = str(row.pk)
        data[f"domains-{i}-shop"] = str(row.shop_id)
        data[f"domains-{i}-domain"] = row.domain
        if row.is_primary:
            data[f"domains-{i}-is_primary"] = "on"
    for j, (domain, primary) in enumerate(new, start=len(existing)):
        data[f"domains-{j}-id"] = ""
        data[f"domains-{j}-shop"] = ""
        data[f"domains-{j}-domain"] = domain
        if primary:
            data[f"domains-{j}-is_primary"] = "on"
    return data


BOOKING_SETTINGS = {
    "time_zone": "Europe/Berlin",
    "slot_grid_minutes": "15",
    "buffer_minutes": "0",
    "minimum_notice_minutes": "60",
    "booking_horizon_days": "42",
    "cancellation_cutoff_hours": "24",
}  # the Shop defaults; the Shop form has these fields, and they are required


def shop_form(shop, **overrides):
    return {
        "name": shop.name,
        "slug": shop.slug,
        "design": shop.design,
        "time_zone": shop.time_zone,
        "slot_grid_minutes": shop.slot_grid_minutes,
        "buffer_minutes": shop.buffer_minutes,
        "minimum_notice_minutes": shop.minimum_notice_minutes,
        "booking_horizon_days": shop.booking_horizon_days,
        "cancellation_cutoff_hours": shop.cancellation_cutoff_hours,
    } | overrides


# --- Spec 16: translations in the admin ----------------------------------------------------------


def test_service_admin_form_edits_german_and_english_names_and_descriptions(admin_session, shop_a):
    """Spec 16."""
    admin_session.select(shop_a)

    response = admin_session.get(reverse("admin:shops_service_add"))

    fields = response.context["adminform"].form.fields
    assert {"name_de", "name_en", "description_de", "description_en"} <= set(fields)


def test_service_saved_in_the_admin_keeps_both_languages(admin_session, shop_a):
    """Spec 16."""
    from barber.shops.models import Service

    admin_session.select(shop_a)

    admin_session.post(
        reverse("admin:shops_service_add"),
        {
            "name_de": "Bartpflege",
            "name_en": "Beard trim",
            "description_de": "Mit Hot Towel",
            "description_en": "With hot towel",
            "default_price": "15.00",
            "default_duration_minutes": "20",
        },
    )

    saved = Service.unscoped.get(name_de="Bartpflege")
    assert (saved.name_en, saved.description_de, saved.description_en) == (
        "Beard trim",
        "Mit Hot Towel",
        "With hot towel",
    )
    assert saved.shop_id == shop_a.pk


# --- Spec 17: Shop admin -------------------------------------------------------------------------


def test_shop_changelist_lists_all_shops_without_a_selected_shop(admin_session, shop_a, shop_b):
    """Spec 17: Shop is platform data, so it is cross-Shop by design."""
    response = admin_session.get(reverse("admin:shops_shop_changelist"))

    assert response.status_code == 200
    assert {s.pk for s in response.context["cl"].result_list} == {shop_a.pk, shop_b.pk}


def test_shop_changelist_still_lists_all_shops_while_one_is_selected(admin_session, shop_a, shop_b):
    """Spec 17."""
    admin_session.select(shop_a)

    response = admin_session.get(reverse("admin:shops_shop_changelist"))

    assert response.context["cl"].result_count == 2


def test_new_shop_domain_can_be_added_inline_and_is_saved_normalised(admin_session, shop_a):
    """Spec 17: normalised means lower-case, no port, no trailing dot."""
    primary = shop_a.domains.get()
    data = shop_form(shop_a) | domain_formset(
        existing=[primary], new=[("  Kiez-Neu.LOCALHOST. ", False)]
    )

    response = admin_session.post(reverse("admin:shops_shop_change", args=[shop_a.pk]), data)

    assert response.status_code == 302
    assert shop_a.domains.filter(domain="kiez-neu.localhost", is_primary=False).exists()


def test_existing_shop_domain_can_be_edited_inline_and_is_saved_normalised(admin_session, shop_a):
    """Spec 17."""
    primary = shop_a.domains.get()
    primary.domain = "Kiezschnitt-NEU.localhost"
    data = shop_form(shop_a) | domain_formset(existing=[primary])

    response = admin_session.post(reverse("admin:shops_shop_change", args=[shop_a.pk]), data)

    assert response.status_code == 302
    primary.refresh_from_db()
    assert primary.domain == "kiezschnitt-neu.localhost"


def test_shop_can_be_created_with_its_first_domain_inline(admin_session):
    """Spec 17."""
    data = (
        {"name": "Neuer Laden", "slug": "neuer-laden", "design": "placeholder"}
        | BOOKING_SETTINGS
        | domain_formset(new=[("Neuer-Laden.localhost", True)])
    )

    response = admin_session.post(reverse("admin:shops_shop_add"), data)

    assert response.status_code == 302
    assert ShopDomain.objects.get(domain="neuer-laden.localhost").shop.slug == "neuer-laden"


def test_second_primary_domain_for_a_shop_is_a_form_error_not_a_server_error(admin_session, shop_a):
    """Spec 17."""
    primary = shop_a.domains.get()
    data = shop_form(shop_a) | domain_formset(existing=[primary], new=[("zweite.localhost", True)])

    response = admin_session.post(reverse("admin:shops_shop_change", args=[shop_a.pk]), data)

    assert response.status_code == 200
    assert response.context["errors"] or any(
        fs.total_error_count() for fs in response.context["inline_admin_formsets"]
    )
    assert shop_a.domains.filter(is_primary=True).count() == 1
    assert not ShopDomain.objects.filter(domain="zweite.localhost").exists()


def test_domain_already_used_by_another_shop_is_a_form_error(admin_session, shop_a, shop_b):
    """Spec 17: a clash with another Shop's domain is rejected, not a 500."""
    primary = shop_a.domains.get()
    data = shop_form(shop_a) | domain_formset(
        existing=[primary], new=[("fadenlicht.localhost", False)]
    )

    response = admin_session.post(reverse("admin:shops_shop_change", args=[shop_a.pk]), data)

    assert response.status_code == 200
    assert shop_b.domains.get().domain == "fadenlicht.localhost"
    assert ShopDomain.objects.filter(domain="fadenlicht.localhost").count() == 1


# --- Spec 18: Shop deletion is disabled ----------------------------------------------------------


def test_shop_delete_page_is_refused(admin_session, shop_a):
    """Spec 18."""
    response = admin_session.get(reverse("admin:shops_shop_delete", args=[shop_a.pk]))

    assert response.status_code == 403


def test_confirming_a_shop_deletion_is_refused_and_the_shop_stays(admin_session, shop_a):
    """Spec 18."""
    response = admin_session.post(
        reverse("admin:shops_shop_delete", args=[shop_a.pk]), {"post": "yes"}
    )

    assert response.status_code == 403
    assert Shop.objects.filter(pk=shop_a.pk).exists()


def test_delete_selected_is_not_offered_for_shops(admin_session, shop_a, shop_b):
    """Spec 18."""
    response = admin_session.get(reverse("admin:shops_shop_changelist"))

    action_form = response.context.get("action_form")
    offered = [name for name, _label in action_form.fields["action"].choices] if action_form else []
    assert "delete_selected" not in offered


def test_bulk_deleting_shops_by_a_hand_made_post_deletes_nothing(admin_session, shop_a, shop_b):
    """Spec 18."""
    admin_session.post(
        reverse("admin:shops_shop_changelist"),
        {
            "action": "delete_selected",
            "_selected_action": [shop_a.pk, shop_b.pk],
            "post": "yes",
        },
    )

    assert Shop.objects.filter(pk__in=[shop_a.pk, shop_b.pk]).count() == 2


def test_shop_change_page_has_no_delete_link(admin_session, shop_a):
    """Spec 18."""
    response = admin_session.get(reverse("admin:shops_shop_change", args=[shop_a.pk]))

    assert response.status_code == 200
    assert reverse("admin:shops_shop_delete", args=[shop_a.pk]) not in response.content.decode()


def test_shop_domain_rows_can_still_be_removed_inline_without_deleting_the_shop(
    admin_session, shop_a
):
    """Spec 18: only deleting the Shop itself is disabled."""
    extra = ShopDomainFactory(shop=shop_a, domain="alt.localhost")
    primary = shop_a.domains.get(is_primary=True)
    data = shop_form(shop_a) | domain_formset(existing=[primary, extra])
    data["domains-1-DELETE"] = "on"

    admin_session.post(reverse("admin:shops_shop_change", args=[shop_a.pk]), data)

    assert Shop.objects.filter(pk=shop_a.pk).exists()
    assert not ShopDomain.objects.filter(domain="alt.localhost").exists()


# --- Review fix: moving the primary flag to another domain ---------------------------------------


def shop_with_alias_created_before_its_primary():
    """Rows are saved in form order, so the domain that becomes primary must come first to
    reproduce the clash with the old primary (one primary per Shop is a DB constraint)."""
    from barber.shops.tests.factories import ShopFactory

    shop = ShopFactory(name="Wechsel", slug="wechsel")
    alias = ShopDomainFactory(shop=shop, domain="alt-wechsel.localhost", is_primary=False)
    primary = ShopDomainFactory(shop=shop, domain="wechsel.localhost", is_primary=True)
    return shop, alias, primary


def test_moving_the_primary_flag_to_another_domain_works(admin_session):
    """Ticking a new primary and unticking the old one in one save is the normal way to switch."""
    shop, alias, primary = shop_with_alias_created_before_its_primary()
    alias.is_primary, primary.is_primary = True, False

    response = admin_session.post(
        reverse("admin:shops_shop_change", args=[shop.pk]),
        shop_form(shop) | domain_formset(existing=[alias, primary]),
    )

    assert response.status_code == 302
    assert ShopDomain.objects.get(shop=shop, is_primary=True).pk == alias.pk


def test_deleting_the_primary_domain_and_making_another_primary_works(admin_session):
    shop, alias, primary = shop_with_alias_created_before_its_primary()
    alias.is_primary = True
    data = shop_form(shop) | domain_formset(existing=[alias, primary])
    data["domains-1-DELETE"] = "on"

    response = admin_session.post(reverse("admin:shops_shop_change", args=[shop.pk]), data)

    assert response.status_code == 302
    assert list(ShopDomain.objects.filter(shop=shop).values_list("pk", "is_primary")) == [
        (alias.pk, True)
    ]
