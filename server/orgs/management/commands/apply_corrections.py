"""照名單套用人的決定（LK-357）：重複捐款的「是／不是同一筆」、單筆不計入、改到實際捐款人名下。

名單含真實企業名稱，不進版控；`--plan 檔案` 或 `--plan -`（從標準輸入讀，正式站用）：

    {"new_donors": ["範例化學股份有限公司"],                                              # 實際捐款的公司站上還沒有：先建
     "verdicts": [{"org": 1, "key": "識別碼", "amount": 100, "verdict": "dup"}],          # dup 是同一筆、diff 不是
     "corrections": [{"donation": 9, "org": 1, "from": 2, "amount": 100, "on": "2025-01-01",
                      "to": 3, "to_name": "範例銀行", "reason": "…", "url": "…",         # 沒有 to＝不計入
                      "subsidiaries": ["範例銀行"]}],                                     # 錢記在哪幾家子公司名下；不是這種就不寫
     "credited": [{"correction": 8, "amount": 100, "subsidiaries": ["範例銀行"]}],         # 補填已經套用的更正
     "reread": [{"record": 7, "org": 1, "donor": "範例證券股份有限公司", "amount": 100, "on": "2025-01-01"}],
                                                                                          # 被併掉而少算的公告：照現在的規則補一筆
     "merges": [{"source": 5, "source_name": "範例銀行", "target": 6, "target_name": "臺灣範例商業銀行股份有限公司"}],
     "expect": {"marked": 1, "unmarked": 0, "amount": 100, "created": 0}}                 # 試算看到的數字，寫入時要一樣

marked／unmarked／amount：從「有算」變「不算」的筆數、從「不算」變「有算」的筆數、總額少多少；created：補了幾筆（不算在 amount 裡）。
credited 只補說明頁要用的子公司名稱，不動捐款、不算在上面的數字裡。
預設試算：在交易裡真的做一次、量完就退回。加 --write 才留下；數字跟名單不一樣就整批退回。

長期同意（Leekuen 2027-01-02：「直接改，改完回報」）：再發現同樣的情形可以直接更正，不用先問。範圍只有兩種：
公告或清冊寫明實際捐款人是誰；同一筆錢有公告或清冊可以對上。要靠推論的、要刪資料的、不能復原的，仍然先問。
改到子公司、或跟子公司重複的，名單一定要填 subsidiaries，不然母公司的企業頁會變成找不到（沒有說明頁）。
做法與紀錄見 tickets/LK-357。
"""

import json
import sys
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crawling.models import CrawlRecord
from npofile_crawler import corporate_gifts
from npofile_crawler.donors import identity_key, normalize

from orgs import annual_lists, corrections, donor_merge
from orgs.models import (
    DedupeSwitch,
    Donation,
    DonationCorrection,
    Donor,
    DonorAlias,
    DonorMergeCandidate,
    DuplicateReview,
    Organization,
)

EXPECT = ("marked", "unmarked", "amount", "created")
MERGE_RULE = "管理員同意的合併名單（LK-357）"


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
        expect = {"created": 0, **expect} if expect else expect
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
        rereads, merges = data.get("reread", []), data.get("merges", [])
        for name in data.get("new_donors", []):
            self._new_donor(name)
        org_ids = {x["org"] for x in (*verdicts, *fixes, *rereads)}
        org_ids |= set(Donation.objects.filter(donor_id__in=[m["source"] for m in merges]).values_list("organization_id", flat=True))
        # 先照現在的資料算一次：名單以外、本來就會變的不要算在這次頭上
        annual_lists.mark_duplicates(org_ids)
        before = self._state(org_ids)
        for v in verdicts:
            self._decide(v)
        annual_lists.mark_duplicates(org_ids)
        for c in fixes:
            self._correct(c)
        for x in data.get("credited", []):
            c = DonationCorrection.objects.filter(pk=x["correction"], amount=x["amount"], active=True).first()
            if c is None:
                raise CommandError(f"更正 {x['correction']} 跟名單寫的不一樣，沒有寫入")
            self._credit(c, x["subsidiaries"])
        created = {self._reread(r) for r in rereads}
        for m in merges:
            self._merge(m)
        annual_lists.mark_duplicates(org_ids)
        after = self._state(org_ids)
        if before.keys() | created != after.keys() or before.keys() & created:
            raise CommandError("捐款筆數變了，沒有寫入")
        for v in verdicts:
            if v["verdict"] == DuplicateReview.Verdict.DUPLICATE and not DuplicateReview.objects.filter(
                    organization_id=v["org"], key=v["key"], active=True, applied=True).exists():
                raise CommandError(f"標了之後沒有生效，沒有寫入：{v['org']} {v['key']}")
        gone = [pk for pk in before if after[pk][0] and not before[pk][0]]
        back = [pk for pk in before if before[pk][0] and not after[pk][0]]
        return {"verdicts": len(verdicts), "corrections": len(fixes), "merges": len(merges), "created": len(created),
                "created_ids": sorted(created), "marked": len(gone), "unmarked": len(back),
                "amount": sum(after[pk][1] for pk in gone) - sum(after[pk][1] for pk in back),
                "marked_ids": sorted(gone), "unmarked_ids": sorted(back)}

    @staticmethod
    def _new_donor(name: str) -> None:
        name = normalize(name)[:200]
        key = identity_key(name)[:200]
        if Donor.objects.filter(name_key=key).exists() or DonorAlias.objects.filter(name_key=key).exists():
            raise CommandError(f"「{name}」已經在了，不用新建，沒有寫入")
        Donor.objects.create(name=name, name_key=key, kind=Donor.Kind.COMPANY)

    @staticmethod
    def _reread(r: dict) -> int:
        """同一天、同金額的兩家子公司公告，以前都算在母公司、只記成一筆：把少記的那則照現在的規則補進來。"""
        from crawling.ingest import _apply_gift, record_source_name

        rec = CrawlRecord.objects.select_related("source").filter(pk=r["record"], organization_id=r["org"], kind="gift").first()
        p = rec.payload if rec else {}
        if rec is None or p.get("amount") != r["amount"] or p.get("donated_on") != r["on"]:
            raise CommandError(f"公告紀錄 {r['record']} 跟名單寫的不一樣，沒有寫入")
        name = corporate_gifts.subsidiary_name(p.get("subject") or "")
        if not name or identity_key(name) != identity_key(r["donor"]):
            raise CommandError(f"公告紀錄 {r['record']} 認到的是「{name}」，不是「{r['donor']}」，沒有寫入")
        org = Organization.objects.get(pk=r["org"])
        old = set(Donation.objects.filter(organization=org).values_list("id", flat=True))
        rec.payload = {**p, "subsidiary": name, "donor_name": name[:200]}
        rec.save(update_fields=["payload"])
        _apply_gift(rec, org, record_source_name(rec.source))
        new = list(Donation.objects.filter(organization=org).exclude(id__in=old))
        if len(new) != 1 or new[0].amount != r["amount"] or new[0].donor.name != r["donor"]:
            raise CommandError(f"公告紀錄 {r['record']} 沒有剛好補到一筆，沒有寫入（{rec.review_note}）")
        return new[0].pk

    @staticmethod
    def _merge(m: dict) -> None:
        source = Donor.objects.filter(pk=m["source"], name=m["source_name"]).first()
        target = Donor.objects.filter(pk=m["target"], name=m["target_name"]).first()
        if source is None or target is None or source.kind != target.kind or (
                source.ubn and target.ubn and source.ubn != target.ubn):
            raise CommandError(f"合併「{m['source_name']} → {m['target_name']}」跟現在的資料不一樣，沒有寫入")
        candidate, _ = DonorMergeCandidate.objects.get_or_create(
            source_old_id=source.pk, target=target, defaults={"source": source, "source_name": source.name, "rule": MERGE_RULE})
        if candidate.status == DonorMergeCandidate.Status.REJECTED or not donor_merge.merge_candidate(candidate):
            raise CommandError(f"管理員決定過不合併、或合併失敗，沒有寫入：{candidate}")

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
        if c.get("to") or c.get("to_name"):  # 剛建的那位還沒有編號，只寫名稱
            to = Donor.objects.filter(name=c["to_name"], **({"pk": c["to"]} if c.get("to") else {})).first()
            if to is None:
                raise CommandError(f"捐款人 {c.get('to') or ''} 不在、或名稱不是「{c['to_name']}」，沒有寫入")
        if not c.get("reason"):
            raise CommandError("每一筆更正都要寫為什麼")
        action = DonationCorrection.Action.DONOR if to else DonationCorrection.Action.EXCLUDE
        fix = DonationCorrection(
            organization_id=d.organization_id, from_donor_id=d.donor_id, to_donor=to, donated_on=d.donated_on, amount=d.amount,
            source_name=d.source_name, action=action, reason=c["reason"], evidence_url=c.get("url", ""))
        try:
            corrections.apply(fix)
        except corrections.CorrectionError as e:
            raise CommandError(f"{e}，沒有寫入") from e
        Command._credit(fix, c.get("subsidiaries", []))

    @staticmethod
    def _credit(c: DonationCorrection, names: list[str]) -> None:
        """記下錢記在哪幾家子公司名下。改捐款人的，只能是改過去的那一位。"""
        donors = []
        for name in names:
            donor = Donor.objects.filter(name=name, kind=Donor.Kind.COMPANY).first()
            if donor is None or (c.to_donor_id and donor.pk != c.to_donor_id) or donor.pk == c.from_donor_id:
                raise CommandError(f"子公司「{name}」不在，或跟更正寫的捐款人不一樣，沒有寫入：{c}")
            donors.append(donor)
        c.subsidiaries.set(donors)
