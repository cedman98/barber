"""Test-only URLconf for both SHOP_URLCONF and PLATFORM_URLCONF where no view may ever run.

Any request that reaches this module's views is recorded in ``CALLS`` and fails the test.
"""

from django.http import HttpResponse
from django.urls import re_path

CALLS = []


def tripwire(request, *args, **kwargs):
    CALLS.append(request.path)
    return HttpResponse("a view ran, which must not happen", status=200)


urlpatterns = [re_path(r"^.*$", tripwire)]
