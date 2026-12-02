from django.urls import path

from . import views

urlpatterns = [
    path("press", views.press_index, name="press-index"),
    path("press/<slug:slug>", views.press_detail, name="press-detail"),
]
