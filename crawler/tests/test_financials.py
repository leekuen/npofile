"""讀財報先確認範圍與期間（LK-323）：據點、單一勸募、期中、預算、別家的報表不當成整個組織整年的財報。

組織名稱與數字都是虛構的。日期一律自己帶 today，不靠執行測試的那一天。
"""

import json
import unittest
from datetime import date
from types import SimpleNamespace

from npofile_crawler import financials

TODAY = date(2026, 12, 25)
ORG = "財團法人甲乙社會福利基金會"
RAW = {
    "has_statement": True, "entity": ORG, "scope": "organization",
    "period_start": "2025-01-01", "period_end": "2025-12-31", "is_budget": False, "first_year": False,
    "fiscal_year_roc": 114, "audited": True,
    **dict.fromkeys(financials.AMOUNT_FIELDS), "total_revenue": 5_000_000, "total_expenses": 4_000_000, "surplus": 1_000_000,
    "notes": "第 3 頁",
}


def raw(**changes):
    return {**RAW, **changes}


class CoverageTests(unittest.TestCase):
    def check(self, verdict, contains="", today=TODAY, **changes):
        got, why = financials.coverage(raw(**changes), today)
        self.assertEqual(got, verdict, (changes, why))
        self.assertIn(contains, why)
        self.assertEqual(bool(why), verdict != financials.OK)
        return why

    def test_whole_organization_full_year(self):
        self.check(financials.OK)
        self.check(financials.OK, period_start="2024-07-01", period_end="2025-06-30")  # 會計年度不是一月到十二月
        self.check(financials.OK, period_start="2024-01-01", period_end="2024-12-31")  # 閏年 366 天

    def test_unit_project_other_not_accepted(self):
        for scope, label in (("unit", "附設機構或據點"), ("project", "單一專案或勸募活動"), ("other", "別的單位")):
            with self.subTest(scope=scope):
                self.check(financials.PARTIAL, label, scope=scope, entity="某某身障社區長照機構")
        why = self.check(financials.PARTIAL, scope="unit", entity="甲乙基金會附設\n丙丁日照中心")
        self.assertEqual(why, "附設機構或據點的報告：甲乙基金會附設 丙丁日照中心")
        self.assertEqual(self.check(financials.PARTIAL, scope="project", entity=""), "單一專案或勸募活動的報告")

    def test_scope_ignores_case(self):
        """結構化輸出不保證大小寫（官方文件）：寫成 Unit 一樣要擋下來。"""
        self.check(financials.PARTIAL, "附設機構或據點", scope="Unit")
        self.check(financials.OK, scope=" Organization ")

    def test_budget(self):
        self.check(financials.PARTIAL, "預算", is_budget=True)

    def test_interim_period(self):
        self.check(financials.PARTIAL, "不滿一年", period_end="2025-01-31")
        self.check(financials.PARTIAL, "不滿一年", period_end="2025-09-30")
        self.check(financials.PARTIAL, "不滿一年", period_start="2025-07-01")
        self.check(financials.PARTIAL, "不滿一年", period_end="2025-03-31", total_revenue=None, total_assets=9)  # 季底的資產負債表

    def test_period_not_over_yet(self):
        self.check(financials.PARTIAL, "期間還沒結束（到 2026-12-31）", period_start="2026-01-01", period_end="2026-12-31")
        self.check(financials.OK, period_start="2026-01-01", period_end="2026-12-31", today=date(2027, 1, 1))
        self.check(financials.OK, period_start="2026-01-01", period_end="2026-12-31", today=date(2026, 12, 31))

    def test_first_year(self):
        """成立第一年本來就不滿一年：做到年底的收；看不出是不是做到年底的留給管理員。"""
        self.check(financials.OK, first_year=True, period_start="2025-08-15")
        self.check(financials.UNCLEAR, "成立第一年", first_year=True, period_start="2025-03-01", period_end="2025-09-30")
        self.check(financials.PARTIAL, "還沒結束", first_year=True, period_start="2026-08-01", period_end="2026-12-31")

    def test_two_years_joined_is_left_for_review(self):
        """兩年度比較式的報表，模型把兩年接成一段：數字可能是對的，不能整份不收。"""
        self.check(financials.UNCLEAR, "期間超過一年", period_start="2024-01-01")

    def test_unknown_period_or_scope_is_left_for_review(self):
        for start, end in (("", ""), ("", "2025-12-31"), ("2025-01-01", ""), ("2025-12-31", "2025-01-01"),
                           ("2025-13-01", "2025-12-31"), (None, None), ("114年", "114年")):
            with self.subTest(start=start, end=end):
                self.check(financials.UNCLEAR, "看不出報告涵蓋的期間", period_start=start, period_end=end)
        self.check(financials.UNCLEAR, "看不出是不是整個組織", scope="unclear")
        self.check(financials.UNCLEAR, "看不出是不是整個組織", scope="全部")

    def test_not_whole_wins_over_unknown_period(self):
        self.check(financials.PARTIAL, "單一專案", scope="project", period_start="", period_end="")
        self.check(financials.PARTIAL, "不滿一年", scope="unclear", period_end="2025-02-28")

    def test_roc_dates(self):
        self.check(financials.OK, period_start="114-01-01", period_end="114/12/31")
        self.check(financials.PARTIAL, "不滿一年（2025-01-01～2025-01-31）", period_start="114-01-01", period_end="114-01-31")

    def test_missing_fields_do_not_pass(self):
        """回答裡少了範圍與期間（舊格式）：不能當成確認過，要留給管理員。"""
        old = {k: v for k, v in RAW.items() if k not in financials.COVERAGE_PROPERTIES}
        self.assertEqual(financials.coverage(old, TODAY)[0], financials.UNCLEAR)


class CleanTests(unittest.TestCase):
    def test_accepted_keeps_coverage_fields_without_note(self):
        d = financials.clean(raw(period_start="114-01-01"), 114, TODAY)
        self.assertEqual((d["entity"], d["scope"], d["period_start"], d["period_end"]),
                         (ORG, "organization", "2025-01-01", "2025-12-31"))
        self.assertNotIn("coverage_note", d)
        self.assertEqual(d["total_revenue"], 5_000_000)

    def test_partial_is_dropped(self):
        self.assertIsNone(financials.clean(raw(scope="unit"), 114, TODAY))
        self.assertIsNone(financials.clean(raw(period_end="2025-01-31"), 114, TODAY))

    def test_unclear_is_kept_with_note(self):
        d = financials.clean(raw(period_start="", period_end=""), 114, TODAY)
        self.assertEqual(d["coverage_note"], "看不出報告涵蓋的期間")
        self.assertEqual(d["total_revenue"], 5_000_000)


class PromptTests(unittest.TestCase):
    def test_tells_the_model_which_organization(self):
        text = financials.prompt(114, "114年度{財務}報告", ORG)
        self.assertIn(f"這個組織是：{ORG}", text)
        self.assertIn("114年度{財務}報告", text)  # 標題是外部來的，有大括號也不能壞
        self.assertIn("民國 114 年", text)
        self.assertIn("沒有提供名稱", financials.prompt(114, "t"))

    def test_schema_asks_coverage_before_amounts(self):
        """欄位順序就是模型填的順序：先判斷範圍與期間、再抄數字。"""
        names = list(financials.SCHEMA["properties"])
        self.assertLess(max(names.index(f) for f in financials.COVERAGE_PROPERTIES), names.index("total_revenue"))
        self.assertEqual(set(names), set(financials.SCHEMA["required"]))
        self.assertEqual(set(financials.COVERAGE_PROPERTIES["scope"]["enum"]), set(financials.SCOPE_LABELS))
        for field in financials.COVERAGE_PROPERTIES:
            self.assertIn(field, financials.PROMPT)
        for scope in financials.SCOPE_LABELS:
            self.assertIn(f"- {scope}：", financials.PROMPT)

    def test_coverage_fields_are_not_nullable(self):
        """API 的結構化輸出對可為 null 的欄位數有上限，金額已經用掉很多：新欄位看不出來就填空字串。"""
        for field, spec in financials.COVERAGE_PROPERTIES.items():
            with self.subTest(field=field):
                self.assertIsInstance(spec["type"], str)


def api(answer, stop_reason="end_turn"):
    sent = []
    msg = SimpleNamespace(stop_reason=stop_reason, model="m", content=[SimpleNamespace(type="text", text=json.dumps(answer))])

    def create(**kwargs):
        sent.append(kwargs)
        return msg
    ex = financials.ClaudeExtractor(SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))))
    return ex, lambda: sent[-1]["messages"][0]["content"][1]["text"]


def cli(answer):
    sent = []

    def run(args, input, **kwargs):
        sent.append(input)
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({"is_error": False, "structured_output": answer}))
    return financials.ClaudeCodeExtractor(run=run), lambda: sent[-1]


class ExtractorOutcomeTests(unittest.TestCase):
    """兩種讀法（API、claude -p）的結果與原因要一樣。"""

    def read(self, answer):
        for make in (api, cli):
            ex, sent = make(answer)
            yield make.__name__, ex, ex(b"%PDF", 114, "114年度財務報告", ORG), sent()

    def test_organization_name_is_sent(self):
        for name, ex, data, sent in self.read(RAW):
            with self.subTest(name):
                self.assertIn(ORG, sent)
                self.assertEqual((ex.last_outcome, financials.reason(ex)), (financials.OK, ""))
                self.assertEqual(data["total_revenue"], 5_000_000)
                self.assertIn("model", data)

    def test_partial_has_reason(self):
        for name, ex, data, _ in self.read(raw(scope="unit", entity="丙丁日照中心")):
            with self.subTest(name):
                self.assertIsNone(data)
                self.assertEqual(ex.last_outcome, financials.PARTIAL)
                self.assertEqual(financials.outcome(ex, data), financials.PARTIAL)
                self.assertEqual(financials.reason(ex), "附設機構或據點的報告：丙丁日照中心")

    def test_no_numbers_is_empty_not_partial(self):
        for answer in (raw(has_statement=False, scope="project"), raw(**dict.fromkeys(financials.AMOUNT_FIELDS))):
            for name, ex, data, _ in self.read(answer):
                with self.subTest(name):
                    self.assertIsNone(data)
                    self.assertEqual((ex.last_outcome, financials.reason(ex)), (financials.EMPTY, ""))

    def test_reason_does_not_leak_into_next_read(self):
        ex, _ = api(raw(scope="other", entity="某公司"))
        ex(b"%PDF", 114, "t", ORG)
        self.assertTrue(financials.reason(ex))
        ex.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **k: 1 / 0)))
        self.assertIsNone(ex(b"%PDF", 114, "t", ORG))
        self.assertEqual((ex.last_outcome, financials.reason(ex)), (financials.ERROR, ""))


if __name__ == "__main__":
    unittest.main()
