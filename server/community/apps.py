from django.apps import AppConfig


class CommunityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "community"
    verbose_name = "捐款人與留言"

    def ready(self):
        from . import application_progress

        application_progress.connect()  # LK-223：申請收錄核准／退回寄結果通知信
        from .triage import service as triage

        triage.connect()  # LK-277：設了 API 金鑰時，回報與提交建立當下排進 AI 初判
