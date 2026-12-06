import json
import subprocess
import unittest
from datetime import date
from types import SimpleNamespace

from npofile_crawler import news_gifts as ng

TITLE = "國泰人壽捐贈新台幣100萬元 助家扶基金會弱勢兒童"
SUMMARY = "（中央社記者台北30日電）國泰人壽今天捐贈新台幣100萬元給台灣兒童暨家庭扶助基金會，並致贈救護車1輛給創世基金會。"
PUB = date(2026, 11, 30)


def gift(**kw):
    base = {"donor": "國泰人壽", "donor_type": ng.LEGAL, "recipient": "台灣兒童暨家庭扶助基金會",
            "amount_text": "新台幣100萬元", "goods": "", "date": "2026-11-30"}
    base.update(kw)
    return base


class KeywordTest(unittest.TestCase):
    def test_gift_keywords(self):
        for t in ["某公司捐贈物資", "企業贊助路跑", "善款專戶", "認養流浪動物", "樂捐"]:
            self.assertTrue(ng.has_keyword(t), t)

    def test_not_gift(self):
        for t in ["市長呼籲民眾踴躍捐血", "器官捐贈宣導", "政治獻金申報", "颱風來襲停班停課", "", None]:
            self.assertFalse(ng.has_keyword(t), t)

    def test_blood_drive_with_real_gift_still_counts(self):
        self.assertTrue(ng.has_keyword("捐血活動之外，公司另捐款50萬元"))


class AmountTest(unittest.TestCase):
    def test_parse(self):
        cases = {"新台幣100萬元": 1_000_000, "逾1.5億元": 150_000_000, "三千萬元": 30_000_000, "5百萬": 5_000_000,
                 "1,000萬元": 10_000_000, "3千5百萬元": 35_000_000, "NT$2,000,000": 2_000_000, "2億3000萬元": 230_000_000,
                 "十萬元": 100_000, "二十五萬元": 250_000, "100萬餘元": 1_000_000, "新臺幣１２０萬元": 1_200_000,
                 "12萬5000元": 125_000, "逾億元": 100_000_000}
        for text, want in cases.items():
            self.assertEqual(ng.parse_amount(text), want, text)

    def test_not_amount(self):
        for text in ["一筆善款", "救護車1輛", "", "3.5.1萬", "1萬萬元"]:
            self.assertIsNone(ng.parse_amount(text), text)


class CheckTest(unittest.TestCase):
    def test_keeps_verbatim_legal_gift_and_computes_amount_from_text(self):
        gifts, dropped = ng.check({"gifts": [gift()]}, TITLE, SUMMARY, PUB)
        self.assertEqual(dropped, {})
        self.assertEqual(gifts, [ng.Gift("國泰人壽", "台灣兒童暨家庭扶助基金會", 1_000_000, "新台幣100萬元", "", PUB)])

    def test_goods_only(self):
        gifts, _ = ng.check({"gifts": [gift(recipient="創世基金會", amount_text="", goods="救護車1輛")]}, TITLE, SUMMARY, PUB)
        self.assertEqual((gifts[0].amount, gifts[0].goods), (None, "救護車1輛"))

    def test_individual_donor_is_dropped(self):
        raw = {"gifts": [gift(donor="王小明", donor_type=ng.INDIVIDUAL), gift(donor_type=ng.UNCLEAR)]}
        gifts, dropped = ng.check(raw, "王小明捐100萬元給家扶", "王小明今天捐贈新台幣100萬元給台灣兒童暨家庭扶助基金會。國泰人壽", PUB)
        self.assertEqual(gifts, [])
        self.assertEqual(dropped[ng.DROP_INDIVIDUAL], 2)

    def test_politician_on_roster_is_kept_as_person(self):
        # LK-227：個人捐款只有「名字在政治人物名冊上」才留，標 person=True（新聞是不是以公職身分寫他，後端再判斷）
        text = "議員王小明今天捐贈新台幣100萬元給台灣兒童暨家庭扶助基金會。善心人士李四也捐了新台幣100萬元"
        raw = {"gifts": [gift(donor="王小明", donor_type=ng.INDIVIDUAL), gift(donor="李四", donor_type=ng.INDIVIDUAL),
                         gift(donor="王小明", donor_type=ng.UNCLEAR)]}
        gifts, dropped = ng.check(raw, "議員捐款家扶", text, PUB, allow_person=lambda name: name == "王小明")
        self.assertEqual([(g.donor, g.person) for g in gifts], [("王小明", True)])
        self.assertEqual(dropped[ng.DROP_INDIVIDUAL], 2)  # 李四不在名冊上；看不出是不是個人的照舊不收

    def test_names_must_appear_verbatim(self):
        raw = {"gifts": [gift(donor="國泰人壽保險股份有限公司"), gift(recipient="財團法人台灣兒童暨家庭扶助基金會")]}
        gifts, dropped = ng.check(raw, TITLE, SUMMARY, PUB)
        self.assertEqual(gifts, [])
        self.assertEqual((dropped[ng.DROP_DONOR_TEXT], dropped[ng.DROP_RECIPIENT_TEXT]), (1, 1))

    def test_verbatim_ignores_width_and_tai(self):
        gifts, _ = ng.check({"gifts": [gift(recipient="臺灣兒童暨家庭扶助基金會", amount_text="新台幣１００萬元")]},
                            TITLE, SUMMARY, PUB)
        self.assertEqual(gifts[0].amount, 1_000_000)

    def test_invented_amount_is_not_kept(self):
        gifts, dropped = ng.check({"gifts": [gift(amount_text="新台幣200萬元")]}, TITLE, SUMMARY, PUB)
        self.assertEqual(gifts, [])
        self.assertEqual(dropped[ng.DROP_NOTHING], 1)

    def test_same_party_bad_format_and_duplicates(self):
        raw = {"gifts": [gift(recipient="國泰人壽"), "壞的", gift(), gift()]}
        gifts, dropped = ng.check(raw, TITLE, SUMMARY, PUB)
        self.assertEqual(len(gifts), 1)
        self.assertEqual((dropped[ng.DROP_SAME], dropped[ng.DROP_FORMAT]), (1, 1))
        self.assertEqual(ng.check(None, TITLE, SUMMARY)[1][ng.DROP_FORMAT], 1)
        self.assertEqual(ng.check({"gifts": "x"}, TITLE, SUMMARY)[1][ng.DROP_FORMAT], 1)

    def test_date_outside_publish_window_is_dropped(self):
        self.assertIsNone(ng.check({"gifts": [gift(date="2020-01-01")]}, TITLE, SUMMARY, PUB)[0][0].gift_date)
        self.assertIsNone(ng.check({"gifts": [gift(date="2026-12-25")]}, TITLE, SUMMARY, PUB)[0][0].gift_date)
        self.assertIsNone(ng.check({"gifts": [gift(date="昨天")]}, TITLE, SUMMARY, PUB)[0][0].gift_date)


class ClaudeCodeReaderTest(unittest.TestCase):
    def fake_run(self, stdout, code=0, captured=None):
        def run(args, **kw):
            if captured is not None:
                captured.update(args=args, **kw)
            return SimpleNamespace(stdout=stdout, stderr="", returncode=code)
        return run

    def test_no_tools_and_prompt_has_text(self):
        seen = {}
        out = json.dumps({"is_error": False, "structured_output": {"gifts": [gift()]}})
        reader = ng.ClaudeCodeReader(run=self.fake_run(out, captured=seen))
        self.assertEqual(reader(TITLE, SUMMARY, PUB), {"gifts": [gift()]})
        self.assertIn("--tools", seen["args"])
        self.assertEqual(seen["args"][seen["args"].index("--tools") + 1], "")
        self.assertIn(TITLE, seen["input"])
        self.assertIn("2026-11-30", seen["input"])

    def test_falls_back_to_result_text(self):
        out = json.dumps({"is_error": False, "result": "好的：{\"gifts\": []}"})
        self.assertEqual(ng.ClaudeCodeReader(run=self.fake_run(out))(TITLE, SUMMARY, PUB), {"gifts": []})

    def test_failures_return_none(self):
        self.assertIsNone(ng.ClaudeCodeReader(run=self.fake_run("not json"))(TITLE, SUMMARY))
        self.assertIsNone(ng.ClaudeCodeReader(run=self.fake_run(json.dumps({"is_error": True})))(TITLE, SUMMARY))
        self.assertIsNone(ng.ClaudeCodeReader(run=self.fake_run("{}", code=1))(TITLE, SUMMARY))

        def boom(*a, **kw):
            raise subprocess.TimeoutExpired("claude", 1)
        self.assertIsNone(ng.ClaudeCodeReader(run=boom)(TITLE, SUMMARY))


if __name__ == "__main__":
    unittest.main()
