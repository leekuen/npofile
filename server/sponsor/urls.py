from django.urls import path

from . import views

urlpatterns = [
    path("sponsor/status", views.sponsor_status),
    path("sponsor/checkout", views.checkout),
    path("sponsor/manage", views.manage),
    path("sponsor/portaly/callback", views.portaly_callback),
]
