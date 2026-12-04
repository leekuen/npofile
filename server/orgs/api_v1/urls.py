from django.urls import path, re_path

from . import views

# 公開唯讀 API v1（LK-176）：網址與欄位只加不刪；要刪就開 v2（/developers 提前 3 個月公告）
urlpatterns = [
    path("openapi.json", views.OpenApi.as_view(), name="v1-openapi"),
    path("orgs", views.OrgList.as_view(), name="v1-org-list"),
    path("orgs/<str:ubn>", views.OrgDetail.as_view(), name="v1-org-detail"),
    path("orgs/<str:ubn>/fundraising", views.OrgFundraising.as_view(), name="v1-org-fundraising"),
    path("orgs/<str:ubn>/penalties", views.OrgPenalties.as_view(), name="v1-org-penalties"),
    path("orgs/<str:ubn>/grants", views.OrgGrants.as_view(), name="v1-org-grants"),
    path("orgs/<str:ubn>/donors", views.OrgDonors.as_view(), name="v1-org-donors"),
    path("donors", views.DonorList.as_view(), name="v1-donor-list"),
    path("donors/<str:donor_id>", views.DonorDetail.as_view(), name="v1-donor-detail"),
    path("taxonomy", views.Taxonomy.as_view(), name="v1-taxonomy"),
    path("stats", views.Stats.as_view(), name="v1-stats"),
    # 其他 /api/v1/* 一律回 JSON 的 404（不是 Django 的 HTML 錯誤頁）
    re_path(r"^.*$", views.NotFoundView.as_view(), name="v1-not-found"),
]
