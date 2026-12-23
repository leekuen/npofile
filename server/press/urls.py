from django.urls import path

from . import views

urlpatterns = [
    path("press", views.press_index, name="press-index"),
    path("press/<slug:slug>", views.press_detail, name="press-detail"),
    path("press/<slug:slug>/images/<int:number>", views.press_image, name="press-image"),
]
