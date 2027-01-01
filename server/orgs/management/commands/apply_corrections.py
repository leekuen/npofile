"""照名單套用人的決定（LK-357）：重複捐款的「是／不是同一筆」、單筆不計入、改到實際捐款人名下。

名單含真實企業名稱，不進版控；`--plan 檔案` 或 `--plan -`（從標準輸入讀，正式站用）：

    {"verdicts": [{"org": 1, "key": "識別碼", "amount": 100, "verdict": "dup"}],          # dup 是同一筆、diff 不是
     "corrections": [{"donation": 9, "org": 1, "from": 2, "amount": 100, "on": "2025-01-01",
                      "to": 3, "to_name": "範例銀行", "reason": "…", "url": "…"}],         # 沒有 to＝不計入
     "expect": {"marked": 1, "unmarked": 0, "amount": 100}}                               # 試算看到的數字，寫入時要一樣

marked／unmarked／amount：從「有算」變「不算」的筆數、從「不算」變「有算」的筆數、總額少多少。
預設試算：在交易裡真的做一次、量完就退回。加 --write 才留下；數字跟名單不一樣就整批退回。
"""

import json
import sys
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from orgs import annual_lists, corrections
from orgs.models import DedupeSwitch, Donation, DonationCorrection, Donor, DuplicateReview

EXPECT = ("marked", "unmarked", "amount")


class Command(BaseCommand):
    help = "照名單套用重複捐款的決定與單筆更正；預設只試算，--write 才寫入（LK-357）"

    def add_arguments(self, parser):
        parser.add_argument("--plan", required=True, help="名單 JSON 檔；- 是從標準輸入讀")
        parser.add_argument("--write", action="store_true", help="真的寫入")

    def handle(self, *args, plan, write, **opts):
        if plan == "-":
            data = json.load(sys.stdin)
        else:
            with open(plan, encoding="utf-8") as f:
                data = json.load(f)
        if not DedupeSwitch.is_on():
            raise CommandError("跨來源判重沒有打開，決定不會生效；沒有寫入")
        expect = data.get("expect") or {}
        if write and set(expect) != set(EXPECT):
            raise CommandError(f"名單要寫 expect 的 {'、'.join(EXPECT)}（照試算的結果）")
        with transaction.atomic():
            result = self._run(data)
            if write:
                if wrong := [f"{k}：現在 {result[k]:,}、名單 {expect[k]:,}" for k in EXPECT if result[k] != expect[k]]:
                    raise CommandError("跟名單對不上，沒有寫入：" + "；".join(wrong))
            else:
                transaction.set_rollback(True)
        self.stdout.write(json.dumps({"written": write, **result}, ensure_ascii=False))

    def _run(self, data: dict) -> dict:
        verdicts, fixes = data.get("verdicts", []), data.get("corrections", [])
        org_ids = {v["org"] for v in verdicts} | {c["org"] for c in fixes}
        # 先照現在的資料算一次：名單以外、本來就會變的不要算在這次頭上
        annual_lists.mark_duplicates(org_ids)
        before = self._state(org_ids)
        for v in verdicts:
            self._decide(v)
        annual_lists.mark_duplicates(org_ids)
        for c in fixes:
            self._correct(c)
        annual_lists.mark_duplicates(org_ids)
        after = self._state(org_ids)
        if before.keys() != after.keys():
            raise CommandError("捐款筆數變了，沒有寫入")
        for v in verdicts:
            if v["verdict"] == DuplicateReview.Verdict.DUPLICATE and not DuplicateReview.objects.filter(
                    organization_id=v["org"], key=v["key"], active=True, applied=True).exists():
                raise CommandError(f"標了之後沒有生效，沒有寫入：{v['org']} {v['key']}")
        gone = [pk for pk in after if after[pk][0] and not before[pk][0]]
        back = [pk for pk in after if before[pk][0] and not after[pk][0]]
        return {"verdicts": len(verdicts), "corrections": len(fixes), "marked": len(gone), "unmarked": len(back),
                "amount": sum(after[pk][1] for pk in gone) - sum(after[pk][1] for pk in back),
                "marked_ids": sorted(gone), "unmarked_ids": sorted(back)}

    @staticmethod
    def _state(org_ids) -> dict[int, tuple[bool, int]]:
        return {pk: (dup, amount) for pk, dup, amount in
                Donation.objects.filter(organization_id__in=org_ids).values_list("id", "duplicate", "amount")}

    @staticmethod
    def _decide(v: dict) -> None:
        if v["verdict"] not in (DuplicateReview.Verdict.DUPLICATE, DuplicateReview.Verdict.DIFFERENT):
            raise CommandError(f"看不懂的決定：{v['verdict']}")
        n = DuplicateReview.objects.filter(
            organization_id=v["org"], key=v["key"], amount=v["amount"], active=True, verdict=DuplicateReview.Verdict.NONE,
        ).update(verdict=v["verdict"], decided_at=timezone.now())
        if n != 1:
            raise CommandError(f"核對表找不到這一對、金額不同，或已經有人決定過，沒有寫入：{v['org']} {v['key']}")

    @staticmethod
    def _correct(c: dict) -> None:
        d = Donation.objects.filter(pk=c["donation"], organization_id=c["org"], donor_id=c["from"], amount=c["amount"],
                                    donated_on=date.fromisoformat(c["on"])).first()
        if d is None:
            raise CommandError(f"捐款 {c['donation']} 跟名單寫的不一樣，沒有寫入")
        to = None
        if c.get("to"):
            to = Donor.objects.filter(pk=c["to"], name=c["to_name"]).first()
            if to is None:
                raise CommandError(f"捐款人 {c['to']} 不在、或名稱不是「{c['to_name']}」，沒有寫入")
        if not c.get("reason"):
            raise CommandError("每一筆更正都要寫為什麼")
        action = DonationCorrection.Action.DONOR if to else DonationCorrection.Action.EXCLUDE
        try:
            corrections.apply(DonationCorrection(
                organization_id=d.organization_id, from_donor_id=d.donor_id, to_donor=to, donated_on=d.donated_on, amount=d.amount,
                source_name=d.source_name, action=action, reason=c["reason"], evidence_url=c.get("url", "")))
        except corrections.CorrectionError as e:
            raise CommandError(f"{e}，沒有寫入") from e
