from django.urls import path

from . import views

urlpatterns = [
    path("pv", views.page_view, name="page-view"),
    path("sq", views.search_query, name="search-query"),
    path("ev", views.action_event, name="action-event"),
    path("csp-report", views.csp_report, name="csp-report"),
]
