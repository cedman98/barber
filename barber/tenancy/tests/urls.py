"""Test-only URLconfs, selected with ``override_settings(SHOP_URLCONF=..., PLATFORM_URLCONF=...)``.

Shop-domain URLs are in ``urlpatterns`` (this module is the SHOP_URLCONF). The platform side is
``barber.tenancy.tests.urls_platform``.
"""

from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path

from barber.shops.models import Service
from barber.tenancy.context import get_current_shop


def whoami(request):
    shop = get_current_shop()
    return JsonResponse(
        {
            "context_shop": shop.slug if shop else None,
            "request_shop": request.shop.slug if request.shop else None,
            "urlconf": getattr(request, "urlconf", None),
            "query": request.META.get("QUERY_STRING", ""),
        }
    )


def service_detail(request, pk):
    service = get_object_or_404(Service, pk=pk)
    return HttpResponse(f"service {service.pk}")


def boom(request):
    raise RuntimeError("view failed")


def site_page(request):
    return HttpResponse("site page")


urlpatterns = [
    path("whoami/", whoami),
    path("services/<int:pk>/", service_detail),
    path("boom/", boom),
    path("site-page/", site_page),
]
