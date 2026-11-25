from django.contrib import admin
from django.urls import path

from barber.tenancy.admin import select_shop

urlpatterns = [
    path("admin/select-shop/", admin.site.admin_view(select_shop), name="admin_select_shop"),
    path("admin/", admin.site.urls),
]
