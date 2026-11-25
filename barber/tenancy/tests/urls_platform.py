"""Test-only PLATFORM_URLCONF."""

from django.http import HttpResponse, JsonResponse
from django.urls import path

from barber.tenancy.context import get_current_shop


def whoami(request):
    shop = get_current_shop()
    return JsonResponse(
        {
            "context_shop": shop.slug if shop else None,
            "request_shop": request.shop.slug if request.shop else None,
            "urlconf": getattr(request, "urlconf", None),
        }
    )


def platform_page(request):
    return HttpResponse("platform page")


urlpatterns = [
    path("whoami/", whoami),
    path("platform-page/", platform_page),
]
