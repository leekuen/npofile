"""LK-160：正式站改用 ANTHROPIC_API_KEY。每個 `claude -p` 呼叫點只設 API 金鑰也要能跑；兩個都沒設照舊跳過。"""

from unittest import mock

from django.test import SimpleTestCase, override_settings

from crawling import bank_targets, impact_targets, mission_targets, orgsite_targets, partner_targets
from news import gifts
from npofile import ai

CLI_ONLY = {  # 只有 `claude -p` 一種讀法的呼叫點
    "orgsite_partners": partner_targets.extractor,
    "bank_donations": bank_targets.reader,
    "news_gifts": gifts.reader_from_settings,
}
BOTH = {  # API 與 `claude -p` 兩種讀法都有的呼叫點
    "orgsite": orgsite_targets.extractor,
    "orgsite_mission": mission_targets.summarizer,
    "orgsite_impact": impact_targets.extractor,
}


class ClaudeCliTest(SimpleTestCase):
    @override_settings(ANTHROPIC_API_KEY="", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_no_credentials_skips_everything(self):
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            self.assertIsNone(ai.claude_cli("x"))
            for name, factory in {**CLI_ONLY, **BOTH}.items():
                with self.subTest(name):
                    self.assertIsNone(factory())

    @override_settings(ANTHROPIC_API_KEY="sk-test", CLAUDE_CODE_OAUTH_TOKEN="", FINANCIAL_EXTRACT_CLI="claude")
    def test_api_key_alone_runs_cli_callers(self):
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            for name, factory in CLI_ONLY.items():
                with self.subTest(name):
                    reader = factory()
                    self.assertIsNotNone(reader)
                    self.assertEqual(reader.command, "/usr/bin/claude")

    @override_settings(ANTHROPIC_API_KEY="sk-test", CLAUDE_CODE_OAUTH_TOKEN="")
    def test_api_key_without_cli_installed(self):
        with mock.patch("shutil.which", return_value=None), self.assertLogs("npofile.ai", "WARNING"):
            self.assertIsNone(partner_targets.extractor())

    @override_settings(ANTHROPIC_API_KEY="sk-test", CLAUDE_CODE_OAUTH_TOKEN="", FINANCIAL_EXTRACT_MAX_PER_RUN=3,
                       MISSION_SUMMARY_MAX_PER_RUN=5, IMPACT_EXTRACT_MAX_PER_RUN=4)
    def test_api_key_uses_sdk_with_per_run_caps(self):
        fake = mock.MagicMock()
        with mock.patch.dict("sys.modules", {"anthropic": fake}):
            caps = {name: factory().max_calls for name, factory in BOTH.items()}
        self.assertEqual(caps, {"orgsite": 3, "orgsite_mission": 5, "orgsite_impact": 4})
        fake.Anthropic.assert_called_with(api_key="sk-test")
