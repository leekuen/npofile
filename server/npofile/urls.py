from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # 公開唯讀 API v1（LK-176）：欄位只加不刪，前台照舊用下面那組
    path("api/v1/", include("orgs.api_v1.urls")),
    path("api/", include("orgs.urls")),
    path("api/", include("community.urls")),
    path("api/", include("analytics.urls")),
    path("api/", include("press.urls")),  # LK-189 新聞室
    path("api/", include("politicians.urls")),  # LK-227 政治人物
    path("api/", include("sponsor.urls")),  # LK-295 贊助 NPOFile
]
