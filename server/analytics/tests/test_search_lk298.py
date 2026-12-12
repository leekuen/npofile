"""後台〈搜不到的字〉的「現在搜得到幾筆」與「設為別名」（LK-298）。"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.utils import timezone

from analytics import stats
from analytics.models import SearchQuery
from orgs.models import OrgAlias, Organization

URL = "/admin/analytics/pageview/add-alias/"
DASHBOARD = "/admin/analytics/pageview/"


class ZeroSearchAdminTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(ubn="83867936", name="社團法人中華基督教救助協會")
        today = timezone.localdate()
        for i, q in enumerate(["1919食物銀行", "1919食物銀行", "紅鼻子"]):
            SearchQuery.objects.create(day=today, query=q, result_count=0, visitor=f"v{i}")
        self.client.force_login(get_user_model().objects.create_superuser("boss", "b@example.org", "pw-123456"))

    def zero(self):
        rows = stats.search_terms(timezone.localdate())["zero"]
        return [(r["query"], r["found"]) for r in rows]

    def add(self, query="1919食物銀行", ubn="83867936", **extra):
        return self.client.post(URL, {"query": query, "ubn": ubn, "days": "7", **extra}, follow=True)

    def texts(self, res):
        return " ".join(str(m) for m in res.context["messages"])

    def test_add_alias_makes_row_found_and_moves_it_down(self):
        self.assertEqual(self.zero(), [("1919食物銀行", 0), ("紅鼻子", 0)])
        res = self.add(source_url="https://www.ccra.org.tw/")
        self.assertEqual(res.redirect_chain[0][0], f"{DASHBOARD}?days=7#zero-searches")
        alias = OrgAlias.objects.get()
        self.assertEqual((alias.name, alias.source, alias.source_url), ("1919食物銀行", "admin", "https://www.ccra.org.tw/"))
        self.assertEqual(self.zero(), [("紅鼻子", 0), ("1919食物銀行", 1)])
        self.assertContains(res, "已把「1919食物銀行」設為")
        # W4：結果卡的「又稱」
        row = self.client.get("/api/orgs", {"q": "1919食物銀行"}).json()["results"][0]
        self.assertEqual(row["matched_aliases"], ["1919食物銀行"])

    def test_refusals_create_nothing(self):
        for kwargs, text in (
            ({"ubn": "00000000"}, "查無這個統編"),
            ({"ubn": "123"}, "查無這個統編"),
            ({"source_url": "javascript:alert(1)"}, "沒有新增"),
            ({"query": "字" * 51}, "沒有新增"),
            ({"query": "---"}, "沒有字"),
        ):
            self.assertIn(text, self.texts(self.add(**kwargs)), kwargs)
        self.assertEqual(OrgAlias.objects.count(), 0)

    def test_duplicate_alias_refused(self):
        self.add()
        self.assertIn("已經有別名", self.texts(self.add()))
        self.assertEqual(OrgAlias.objects.count(), 1)

    def test_dashboard_shows_column_and_form(self):
        res = self.client.get(DASHBOARD)
        self.assertContains(res, "現在搜得到幾筆")
        self.assertContains(res, f'action="{URL}"')

    def test_permissions(self):
        staff = get_user_model().objects.create_user("s", password="pw-123456", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_pageview"))
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(DASHBOARD), f'action="{URL}"')
        self.assertEqual(self.client.post(URL, {"query": "x", "ubn": "83867936"}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(URL, {"query": "x", "ubn": "83867936"}).status_code, 302)
        self.assertEqual(self.client.get(URL).status_code, 302)
        self.assertEqual(OrgAlias.objects.count(), 0)
