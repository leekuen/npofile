from django.urls import path

from . import views

urlpatterns = [
    path("pv", views.page_view, name="page-view"),
]
