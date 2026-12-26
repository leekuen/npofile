"""每週請 Claude 判讀近 30 天「搜不到的字」是哪個組織（LK-316）。排程：docker/crontab、deploy/crontab，每週一 08:00。

沒設 SEARCH_REVIEW_ANTHROPIC_API_KEY：印一行就結束，不算失敗。金鑰或餘額有問題、連續失敗 3 次：停下來並回報失敗。

--dry-run：只印結果，不寫資料庫（照樣花 API 費用）。
--eval 檔案（- 是標準輸入）：拿已知答案的字試跑，不寫資料庫。一行一個「字<Tab>正確統編」，不該配對的統編留空；
那個字若已經是別名，查名冊時會先藏起來。
"""

import sys
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from analytics.search_terms import claude, service
from crawling.org_submissions import safe_client
from orgs.name_key import name_key

MAX_FAILURES_IN_A_ROW = 3


class Command(BaseCommand):
    help = "請 Claude 判讀搜不到的字是哪個組織：通過所有檢查的設成別名，其他列在後台等管理員看"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30, help="看最近幾天的搜尋（預設 30）")
        parser.add_argument("--limit", type=int, default=None, help="最多判讀幾個字（預設 SEARCH_REVIEW_MAX_PER_RUN；0＝不限）")
        parser.add_argument("--dry-run", action="store_true", help="只印結果，不寫資料庫（照樣花 API 費用）")
        parser.add_argument("--eval", dest="eval_file", default="", help="已知答案的檔案，一行一個「字<Tab>統編」；- 是標準輸入")

    def handle(self, *args, days, limit, dry_run, eval_file, **opts):
        ai = claude.client_from_settings()
        if ai is None:
            self.stdout.write("沒有設 SEARCH_REVIEW_ANTHROPIC_API_KEY，這次不判讀")
            return
        self.usage = Counter()
        with safe_client() as web:
            if eval_file:
                self.evaluate(ai, web, eval_file)
            else:
                self.review(ai, web, days, settings.SEARCH_REVIEW_MAX_PER_RUN if limit is None else limit, dry_run)

    def review(self, ai, web, days, limit, dry_run):
        counts, in_a_row, stop = Counter(), 0, ""
        for i, (key, query, n) in enumerate(service.terms(days)):
            if limit and i >= limit:
                break
            try:
                a, org, checks = service.judge(ai, web, query)
            except claude.ReviewError as exc:
                self.usage.update(exc.usage)
                if exc.fatal:  # 不是這個字的問題，不記在它頭上
                    stop = str(exc)
                    break
                in_a_row += 1
                counts["失敗"] += 1
                self.stdout.write(f"  {query}：失敗（{exc}）")
                if not dry_run:
                    service.save_failure(key, query, n, exc)
                if in_a_row >= MAX_FAILURES_IN_A_ROW:
                    stop = f"連續 {in_a_row} 個字失敗，最後一個：{exc}"
                    break
                continue
            in_a_row = 0
            self.usage.update(a.usage)
            if dry_run:
                label = service.Status(service.status_of(a, org)).label
            else:
                label = service.save(key, query, n, a, org, checks).get_status_display()
            counts[label] += 1
            self.line(query, label, a, org, checks)
        done = "、".join(f"{k} {v} 個" for k, v in counts.items()) or "沒有要判讀的字"
        self.stdout.write(f"{done}；{self.spent(sum(counts.values()))}" + ("（試跑，沒寫入）" if dry_run else ""))
        if stop:
            raise CommandError(f"提早停止：{stop}")

    def evaluate(self, ai, web, eval_file):
        text = sys.stdin.read() if eval_file == "-" else Path(eval_file).read_text(encoding="utf-8")
        counts = Counter()
        for row in filter(str.strip, text.splitlines()):
            term, _, want = (p.strip() for p in row.partition("\t"))
            try:
                a, org, checks = service.judge(ai, web, term, hidden=name_key(term))
            except claude.ReviewError as exc:
                self.usage.update(exc.usage)
                if exc.fatal:
                    raise CommandError(str(exc)) from exc
                counts["失敗"] += 1
                self.stdout.write(f"  {term}：失敗（{exc}）")
                continue
            self.usage.update(a.usage)
            got = org.ubn if org and service.status_of(a, org) == service.Status.PENDING else ""
            auto = bool(checks) and all(c["ok"] for c in checks)
            label = ("答對" if got == want else "答錯") + ("、會自動生效" if auto else "")
            counts[label] += 1
            self.line(term, label, a, org, checks)
        self.stdout.write(f"{'、'.join(f'{k} {v} 個' for k, v in counts.items())}；{self.spent(sum(counts.values()))}")
        self.stdout.write(f"自動生效的錯誤：{counts['答錯、會自動生效']} 個")

    def line(self, term, label, a, org, checks):
        failed = "、".join(c["label"] for c in checks if not c["ok"])
        who = f"{org.name}（{org.ubn}）" if org else a.org_name or "－"
        self.stdout.write(f"  {term}：{label}｜{who}｜{service.Relation(a.relation).label}｜{a.evidence_url or '－'}"
                          + (f"｜沒過：{failed}" if failed else ""))

    def spent(self, n: int) -> str:
        usd = claude.cost(self.usage, settings.SEARCH_REVIEW_MODEL)
        each = f"，平均每個字 {usd / n:.3f} 美元" if usd is not None and n else ""
        money = f"約 {usd:.2f} 美元" if usd is not None else "費用不明（不認得的模型）"
        u = self.usage
        tokens = f"（輸入 {u['input']}、輸出 {u['output']}、寫快取 {u['cache_write']}、讀快取 {u['cache_read']} token）"
        return f"搜尋 {self.usage['searches']} 次，{money}{each}{tokens}"
