from django.urls import path

from . import client_views, queue_views, views

app_name = "counter"

urlpatterns = [
    path("login/", views.login, name="login"),
    path("logout/", views.logout, name="logout"),
    path("", views.today, name="today"),
    path("columns/", views.today_columns, name="today_columns"),
    path("entry/", views.entry_new, name="entry_new"),
    path("appointments/<int:pk>/", views.appointment, name="appointment"),
    path("appointments/<int:pk>/reschedule/", views.reschedule, name="appointment_reschedule"),
    path("appointments/<int:pk>/cancel/", views.cancel, name="appointment_cancel"),
    path("appointments/<int:pk>/outcome/", views.outcome, name="appointment_outcome"),
    path("appointments/<int:pk>/correct/", views.correct, name="appointment_correct"),
    path("needs-outcome/", views.needs_outcome, name="needs_outcome"),
    path("affected/", views.affected, name="affected"),
    path("queue/", queue_views.queue, name="queue"),
    path("queue/add/", queue_views.walk_in_add, name="walk_in_add"),
    path("queue/<int:pk>/action/", queue_views.walk_in_action, name="walk_in_action"),
    path("queue/<int:pk>/barber/", queue_views.walk_in_barber, name="walk_in_barber"),
    path("clients/", client_views.clients, name="clients"),
    path("clients/<int:pk>/", client_views.client, name="client"),
    path("clients/<int:pk>/edit/", client_views.client_edit, name="client_edit"),
    path("clients/<int:pk>/notes/add/", client_views.note_add, name="note_add"),
    path("notes/<int:pk>/edit/", client_views.note_edit, name="note_edit"),
    path("notes/<int:pk>/delete/", client_views.note_delete, name="note_delete"),
]
