from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("community", "0001_initial"),
        ("orgs", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="DataReport",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("page_url", models.CharField(blank=True, max_length=500, verbose_name="在哪一頁")),
                ("kind", models.CharField(choices=[("wrong", "資料有錯"), ("ai", "AI 摘要或讀出的數字不對"), ("missing", "少了資料"), ("remove", "希望下架（例如個人資料）"), ("other", "其他")], default="wrong", max_length=10, verbose_name="問題類型")),
                ("message", models.TextField(max_length=2000, verbose_name="內容")),
                ("contact", models.CharField(blank=True, max_length=200, verbose_name="聯絡方式（選填）")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="回報時間")),
                ("handled", models.BooleanField(db_index=True, default=False, verbose_name="處理完了")),
                ("handled_note", models.CharField(blank=True, max_length=300, verbose_name="處理備註")),
                ("organization", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="orgs.organization", verbose_name="組織")),
            ],
            options={"verbose_name": "資料回報", "verbose_name_plural": "資料回報", "ordering": ["handled", "-created_at"]},
        ),
    ]
