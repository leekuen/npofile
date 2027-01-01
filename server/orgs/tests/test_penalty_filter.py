"""查資料庫的裁罰篩選與排序（LK-145）：口徑同 LK-57——重大不限年份、一般只算近 5 年、輕微不算。"""

from datetime import timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from orgs import scoring
from orgs.models import Organization, Penalty


def make_org(ubn, **kw):
    kw.setdefault("name", f"測試協會{ubn}")
    return Organization.objects.create(ubn=ubn, **kw)


def penalize(org, level, days_ago=30, category=Penalty.Category.FUNDRAISING):
    # 管理員指定等級，免得被 penalty_levels 的規則依內容改掉
    return Penalty.objects.create(
        organization=org, level=level, level_source=Penalty.LevelSource.ADMIN, category=category,
        decided_on=scoring.today() - timedelta(days=days_ago), content="測試",
    )


M, G, MINOR = Penalty.Level.MAJOR, Penalty.Level.GENERAL, Penalty.Level.MINOR


class PenaltyFilterTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.major_old = make_org("10000001", city="花蓮縣")  # 6 年前的重大：重大永久算
        penalize(self.major_old, M, days_ago=365 * 6)
        self.major2 = make_org("10000002")  # 重大 2 筆＋勞動一般 1 筆
        penalize(self.major2, M)
        penalize(self.major2, M)
        penalize(self.major2, G, category=Penalty.Category.LABOR)
        self.labor = make_org("10000003", city="花蓮縣")  # 勞動一般 3 筆
        for _ in range(3):
            penalize(self.labor, G, category=Penalty.Category.LABOR)
        self.old_general = make_org("10000004")  # 6 年前的一般：不算
        penalize(self.old_general, G, days_ago=365 * 6)
        self.minor = make_org("10000005")  # 只有輕微：不算
        penalize(self.minor, MINOR)
        self.clean = make_org("10000006", city="花蓮縣")

    def ubns(self, qs):
        return {o["ubn"] for o in self.client.get(f"/api/orgs?{qs}").json()["results"]}

    def test_any_matches_site_count(self):
        """「有重大或一般」跟查資料庫上方「受裁罰的組織」同口徑、同一個數"""
        any_ = self.ubns("penalty=any")
        self.assertEqual(any_, {"10000001", "10000002", "10000003"})
        self.assertEqual(len(any_), self.client.get("/api/stats").json()["penalized_5y"])

    def test_major(self):
        self.assertEqual(self.ubns("penalty=major"), {"10000001", "10000002"})

    def test_none_is_complement(self):
        self.assertEqual(self.ubns("penalty=none"), {"10000004", "10000005", "10000006"})

    def test_type_applies_to_same_penalty(self):
        self.assertEqual(self.ubns("penalty=any&ptype=labor"), {"10000002", "10000003"})
        # 10000002 有重大、也有勞動一般，但重大那兩筆不是勞動：不能湊在一起算「重大的勞動」
        self.assertEqual(self.ubns("penalty=major&ptype=labor"), set())
        self.assertEqual(self.ubns("penalty=major&ptype=fundraising"), {"10000001", "10000002"})

    def test_type_ignored_without_or_with_none(self):
        self.assertEqual(len(self.ubns("ptype=labor")), 6)
        self.assertEqual(self.ubns("penalty=none&ptype=labor"), {"10000004", "10000005", "10000006"})

    def test_bad_values_ignored(self):
        self.assertEqual(len(self.ubns("penalty=xyz&ptype=nope")), 6)
        self.assertEqual(self.ubns("penalty=any&ptype=nope"), {"10000001", "10000002", "10000003"})

    def test_combines_with_other_filters(self):
        self.assertEqual(self.ubns("penalty=any&city=花蓮縣"), {"10000001", "10000003"})

    def test_order_by_penalties(self):
        r = self.client.get("/api/orgs?penalty=any&ordering=penalties").json()["results"]
        self.assertEqual([o["ubn"] for o in r], ["10000002", "10000001", "10000003"])
        self.assertEqual([(o["penalty_major_count"], o["penalty_count_5y"]) for o in r], [(2, 3), (1, 1), (0, 3)])
