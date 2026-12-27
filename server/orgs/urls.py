from django.urls import path

from . import category_api, media_views, report_api, topics_api, views

urlpatterns = [
    path("stats", views.stats, name="stats"),
    path("open-data", views.open_data_index, name="open-data"),
    path("open-data/files/<str:name>", views.open_data_file, name="open-data-file"),
    path("sitemap/orgs", views.sitemap_orgs, name="sitemap-orgs"),
    path("sitemap/donors", views.sitemap_donors, name="sitemap-donors"),
    path("home/discover", views.home_discover, name="home-discover"),
    path("home/picks", views.home_picks, name="home-picks"),
    path("home/guide", views.home_guide, name="home-guide"),
    path("home/guide/pool", views.home_guide_pool, name="home-guide-pool"),
    path("filters", views.filters, name="filters"),
    path("orgs", views.OrganizationList.as_view(), name="org-list"),
    path("orgs-cards", views.org_list_cards, name="org-list-cards"),  # 捐款指南文章裡的資料卡（LK-259）
    path("orgs-suggest", views.organization_suggest, name="org-suggest"),  # 搜尋零結果的「你可能在找」（LK-204）
    path("orgs/<str:ubn>/badge.svg", views.organization_badge, name="org-badge"),
    path("orgs/<str:ubn>/share", views.organization_share, name="org-share"),
    path("orgs/<str:ubn>/logo", views.organization_logo, name="org-logo"),
    path("orgs/<str:ubn>/media", media_views.org_media, name="org-media"),
    path("orgs/<str:ubn>/media/<int:pk>", media_views.org_media_item, name="org-media-item"),
    path("orgs/<str:ubn>/peer-funders", views.organization_peer_funders, name="org-peer-funders"),
    path("orgs/<str:ubn>/peer-funders/records", views.organization_peer_funder_records, name="org-peer-funder-records"),
    path("funder-list/sample", views.funder_list_sample, name="funder-list-sample"),
    path("orgs/<str:ubn>/similar", views.organization_similar, name="org-similar"),
    path("orgs/<str:ubn>/exists", views.organization_exists, name="org-exists"),
    path("orgs/<str:ubn>", views.organization_detail, name="org-detail"),
    path("donors", views.DonorList.as_view(), name="donor-list"),
    path("taxonomy", category_api.taxonomy_tree, name="taxonomy"),
    path("topics", topics_api.topics, name="topics"),
    path("rankings/<int:year>", topics_api.year_ranking, name="year-ranking"),
    path("reports/<int:year>", report_api.year_report, name="year-report"),
    path("categories/<str:code>", category_api.category_overview, name="category-overview"),
    path("donors/<int:pk>/exists", views.donor_exists, name="donor-exists"),
    path("donors/<int:pk>", views.donor_detail, name="donor-detail"),
]
