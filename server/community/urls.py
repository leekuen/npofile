from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf", views.csrf, name="auth-csrf"),
    path("auth/me", views.me, name="auth-me"),
    path("auth/register", views.gone, name="auth-register"),
    path("auth/login", views.gone, name="auth-login"),
    path("auth/google", views.google_auth, name="auth-google"),
    path("auth/profile", views.profile, name="auth-profile"),
    path("auth/logout", views.logout_view, name="auth-logout"),
    path("orgs/<str:ubn>/comments", views.org_comments, name="org-comments"),
    path("comments/<int:pk>", views.comment_delete, name="comment-delete"),
    path("reports", views.data_report, name="data-report"),
    path("donation-submissions", views.donation_submission, name="donation-submission"),
    path("orgs/<str:ubn>/submissions", views.org_submission, name="org-submission"),
    path("orgs/<str:ubn>/follow", views.org_follow, name="org-follow"),
    path("orgs/<str:ubn>/claim", views.org_claim, name="org-claim"),
    path("orgs/<str:ubn>/claim/verify", views.org_claim_verify, name="org-claim-verify"),
    path("watch", views.my_watch, name="my-watch"),
    path("watch/settings", views.watch_settings, name="watch-settings"),
    path("watch/unsubscribe", views.watch_unsubscribe, name="watch-unsubscribe"),
]
