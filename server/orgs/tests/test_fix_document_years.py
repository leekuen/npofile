from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from orgs import period
from orgs.models import OrgDocument, Organization


class FixDocumentYearsTests(TestCase):
    """LK-107：官網舊報告年度回填。"""

    def setUp(self):
        self.org = Organization.objects.create(ubn="87556960", name="測試協會")
        self.since = period.since_roc_year()
        old = self.since - 1

        def doc(title, year, source="組織官網", url=None):
            return OrgDocument.objects.create(
                organization=self.org, kind="financial", year=year, title=title,
                url=url or f"https://example.org/{title}.pdf", source_name=source)

        self.stale = doc(f"financial-report-{old}", self.since + 3)          # 早於範圍、存錯 → 改
        self.recent = doc(f"financial-report-{self.since + 1}", self.since + 3)  # 範圍內不符 → 不動
        self.correct = doc(f"financial-report-{self.since + 2}", self.since + 2)  # 本來就對 → 不動
        self.untitled = doc("財務報表", self.since + 3)                         # 判不出年度 → 不動
        self.other_src = doc(f"{old}年度財務報告", self.since + 3, source="台灣公益團體自律聯盟")  # 其他來源 → 不動

    def run_cmd(self, *args):
        out = StringIO()
        call_command("fix_document_years", *args, stdout=out)
        return out.getvalue()

    def years(self):
        return {d.pk: d.year for d in OrgDocument.objects.all()}

    def test_dry_run_writes_nothing(self):
        before = self.years()
        out = self.run_cmd()
        self.assertIn("會改 1 份", out)
        self.assertEqual(self.years(), before)

    def test_apply_only_fixes_stale_out_of_window(self):
        before = self.years()
        out = self.run_cmd("--apply")
        self.assertIn("已改 1 份", out)
        after = self.years()
        self.assertEqual(after[self.stale.pk], self.since - 1)
        for d in (self.recent, self.correct, self.untitled, self.other_src):
            self.assertEqual(after[d.pk], before[d.pk])

    def test_apply_twice_is_noop(self):
        self.run_cmd("--apply")
        self.assertIn("已改 0 份", self.run_cmd("--apply"))
