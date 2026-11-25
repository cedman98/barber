"""Tenant-scoped admin (M3; ADR-0004, ADR-0007, ADR-0009).

Operators work across Shops, so the admin keeps the selected Shop in the session. Every Shop-owned
admin view runs inside that Shop's context; with no (or a deleted) Shop selected, it redirects to
the Shop selector instead.
"""

import functools
from urllib.parse import urlencode

from django.contrib import admin, messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from barber.shops.models import Shop

from .context import shop_context

SESSION_KEY = "selected_shop_id"


def _selected_shop(request):
    """The Shop selected in this session, or None (dropping a stale selection)."""
    shop_id = request.session.get(SESSION_KEY)
    if shop_id is None:
        return None
    try:
        shop = Shop.objects.filter(pk=shop_id).first()
    except (TypeError, ValueError):
        shop = None
    if shop is None:
        del request.session[SESSION_KEY]
    return shop


def _in_selected_shop(view):
    @functools.wraps(view)
    def wrapper(self, request, *args, **kwargs):
        shop = _selected_shop(request)
        if shop is None:
            messages.warning(request, _("Please select the Shop you want to edit."))
            return redirect(
                f"{reverse('admin_select_shop')}?{urlencode({'next': request.get_full_path()})}"
            )
        request.selected_shop = shop
        with shop_context(shop):
            response = view(self, request, *args, **kwargs)
            # Admin views return lazy responses whose queries run while rendering, so render here.
            if hasattr(response, "render") and not getattr(response, "is_rendered", True):
                response.render()
            return response

    return wrapper


class ShopScopedAdmin(admin.ModelAdmin):
    """Base ModelAdmin for every Shop-owned model."""

    changelist_view = _in_selected_shop(admin.ModelAdmin.changelist_view)
    add_view = _in_selected_shop(admin.ModelAdmin.add_view)
    change_view = _in_selected_shop(admin.ModelAdmin.change_view)
    delete_view = _in_selected_shop(admin.ModelAdmin.delete_view)
    history_view = _in_selected_shop(admin.ModelAdmin.history_view)


def _safe_next(request):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return ""


@require_http_methods(["GET", "HEAD", "POST"])
def select_shop(request):
    next_url = _safe_next(request)
    if request.method == "POST":
        raw = request.POST.get("shop", "")
        shop = None
        if raw.isascii() and raw.isdigit() and len(raw) < 10:
            shop = Shop.objects.filter(pk=int(raw)).first()
        if shop is not None:
            request.session[SESSION_KEY] = shop.pk
            messages.success(request, _("The Shop was changed."))
            return redirect(next_url or reverse("admin:index"))
        messages.error(request, _("That Shop does not exist. Please choose one from the list."))
        query = f"?{urlencode({'next': next_url})}" if next_url else ""
        return redirect(reverse("admin_select_shop") + query)
    context = {
        **admin.site.each_context(request),
        "title": _("Select Shop"),
        "shops": Shop.objects.order_by("name"),
        "next": next_url,
        "current_shop": _selected_shop(request),
    }
    return render(request, "admin/select_shop.html", context)
