from django.urls import path

from . import views

urlpatterns = [
    path("politicians", views.politician_list, name="politician-list"),
    path("politicians/orgs", views.politician_orgs, name="politician-orgs"),
    path("politicians/<int:pk>", views.politician_detail, name="politician-detail"),
    path("sitemap/politicians", views.sitemap_politicians, name="sitemap-politicians"),
]
