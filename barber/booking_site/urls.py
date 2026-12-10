from django.urls import path

from . import manage_views, views

app_name = "booking"

urlpatterns = [
    path("", views.services, name="services"),
    path("barbers/", views.barbers, name="barbers"),
    path("days/", views.days, name="days"),
    path("slots/", views.slots, name="slots"),
    path("details/", views.details, name="details"),
    path("verify/", views.verify, name="verify"),
    path("verify/<str:token>/", views.verify_link, name="verify_link"),
    path("done/", views.done, name="done"),
    path("manage/<str:token>/", manage_views.manage, name="manage"),
    path("manage/<str:token>/cancel/", manage_views.cancel, name="manage_cancel"),
    path("manage/<str:token>/reschedule/", manage_views.reschedule, name="manage_reschedule"),
]
