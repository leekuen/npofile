"""打開跨來源判重（LK-357）：合併同一家公司的名稱、標記重複、打開開關，三件事在同一個交易裡一起生效。

名單含真實企業名稱，不進版控；用 `--plan` 給檔案路徑，或 `--plan -` 從標準輸入讀（正式站用這個，名單不落在伺服器上）：

    {"merges": [{"source": 2, "source_name": "範例銀行", "target": 1, "target_name": "範例商業銀行股份有限公司"}],
     "renames": [{"donor": 1, "name": "範例銀行彰化分行", "to": "範例銀行股份有限公司"}],   # 保留的那位改成登記全名
     "holds": [[受贈組織編號, "識別碼"]],                       # 來源還沒核對到的，不標
     "expect": {"marked": 268, "amount": 123,                   # 唯讀試算看到的數字；寫入時對不上就整批退回
                "annual_to_mark": 0, "annual_to_unmark": 0}}   # 名稱合併後，年度清冊那一層多標、改回的筆數

不加 `--write`：只讀。在記憶體裡假裝已經合併，印出會標幾筆、少多少、每一對的識別碼（JSON），不寫任何東西。
`--off`：關掉開關，把這支標的改回來，回到只看年度清冊與每月徵信（不會拆開已經合併的捐款人）。
"""

import json
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from npofile_crawler.donors import identity_key, normalize

from orgs import annual_lists, cross_source, donor_merge
from orgs.models import DedupeSwitch, Donation, Donor, DonorAlias, DonorMergeCandidate, DuplicateReview

RULE = "管理員同意的合併名單（LK-357）"
EXPECT = ("marked", "amount", "annual_to_mark", "annual_to_unmark")


class Command(BaseCommand):
    help = "跨來源判重：預設只讀試算；--plan 名單 --write 才合併、標記並打開；--off 關掉並改回來（LK-357）"

    def add_arguments(self, parser):
        parser.add_argument("--plan", help="名單 JSON 檔；- 是從標準輸入讀")
        parser.add_argument("--write", action="store_true", help="真的寫入")
        parser.add_argument("--off", action="store_true", help="關掉並把標記改回來")

    def handle(self, *args, plan, write, off, **opts):
        if off:
            return self._off(write)
        data = {}
        if plan == "-":
            data = json.load(sys.stdin)
        elif plan:
            with open(plan, encoding="utf-8") as f:
                data = json.load(f)
        merges = self._check_merges(data.get("merges", []))
        renames = self._check_renames(data.get("renames", []), merges)
        holds = {(int(org_id), key) for org_id, key in data.get("holds", [])}
        result = self._simulate(merges, renames, holds)
        if not write:
            self.stdout.write(json.dumps(result, ensure_ascii=False))
            return None
        if not plan:
            raise CommandError("--write 要帶 --plan 名單")
        if DedupeSwitch.is_on():
            raise CommandError("已經打開了；要重來先 --off")
        expect = data.get("expect") or {}
        if set(expect) != set(EXPECT):
            raise CommandError(f"名單要寫 expect 的 {'、'.join(EXPECT)}（照唯讀試算的結果）")
        if wrong := [f"{k}：現在 {result[k]:,}、名單 {expect[k]:,}" for k in EXPECT if result[k] != expect[k]]:
            raise CommandError("跟名單對不上，沒有寫入：" + "；".join(wrong))
        with transaction.atomic():
            self._write(merges, renames, holds, result)
        self.stdout.write(f"已合併 {len(merges)} 位、改名 {len(renames)} 位、標記 {result['marked']} 筆（{result['amount']:,} 元），開關已打開")
        return None

    def _check_merges(self, rows: list[dict]) -> list[tuple[Donor, Donor]]:
        """編號與名稱都要跟現在的資料一樣；不接受連鎖合併（甲併進乙、乙又併進丙）。"""
        sources, targets = {r["source"] for r in rows}, {r["target"] for r in rows}
        if len(sources) != len(rows) or sources & targets:
            raise CommandError("合併名單有重複或連鎖：每一位都要直接併進最後保留的那一位")
        donors = Donor.objects.in_bulk(sources | targets)
        out, wrong = [], []
        for r in rows:
            source, target = donors.get(r["source"]), donors.get(r["target"])
            if (source is None or target is None or source.name != r["source_name"] or target.name != r["target_name"]
                    or source.kind != target.kind or (source.ubn and target.ubn and source.ubn != target.ubn)):
                wrong.append(f"{r['source']} {r['source_name']} → {r['target']} {r['target_name']}")
            else:
                out.append((source, target))
        if wrong:
            raise CommandError("這幾組跟現在的資料不一樣（不在了、改名、類型或統編不同），沒有寫入：\n" + "\n".join(wrong))
        rejected = DonorMergeCandidate.objects.filter(
            source_old_id__in=sources, target_id__in=targets, status=DonorMergeCandidate.Status.REJECTED)
        if rejected:
            raise CommandError("這幾組管理員決定過不合併：\n" + "\n".join(map(str, rejected)))
        return out

    def _check_renames(self, rows: list[dict], merges) -> dict[int, str]:
        """合併後要改成登記全名的那幾位 → 新名稱。現在的名稱要一樣；新名稱不能是另一位（這次要併進來的除外）。"""
        kept = {t.pk: {s.pk for s, x in merges if x.pk == t.pk} for _, t in merges}
        donors = Donor.objects.in_bulk([r["donor"] for r in rows])
        taken = {d.name_key: d.pk for d in Donor.objects.filter(name_key__in=[identity_key(r["to"])[:200] for r in rows])}
        wrong = []
        for r in rows:
            owner = taken.get(identity_key(r["to"])[:200])
            if (r["donor"] not in kept or donors[r["donor"]].name != r["name"]
                    or (owner is not None and owner != r["donor"] and owner not in kept[r["donor"]])):
                wrong.append(f"{r['donor']} {r['name']} → {r['to']}")
        if wrong or len({r["donor"] for r in rows}) != len(rows):
            raise CommandError("這幾個改名不能做（不是保留的那位、現在的名稱不同，或新名稱是另一位），沒有寫入：\n" + "\n".join(wrong))
        return {r["donor"]: normalize(r["to"])[:200] for r in rows}

    def _simulate(self, merges, renames, holds) -> dict:
        """只讀：假裝已經合併，算出會標哪些。"""
        ubns = {t.pk: t.ubn for _, t in merges}
        for s, t in merges:
            ubns[t.pk] = ubns[t.pk] or s.ubn
        remap = {d.pk: (t.pk, renames.get(t.pk, t.name), t.kind, ubns[t.pk]) for s, t in merges for d in (s, t)}
        org_ids = annual_lists.orgs_to_check(True)
        if merges:
            org_ids |= set(Donation.objects.filter(donor_id__in=remap).values_list("organization_id", flat=True))
        flags = annual_lists._annual_flags(org_ids, remap) or {}
        found = annual_lists.cross_source_matches(org_ids, flags, remap)
        verdicts = dict(((o, k), v) for o, k, v in DuplicateReview.objects.exclude(verdict="").values_list(
            "organization_id", "key", "verdict"))
        verdicts |= {h: DuplicateReview.Verdict.HOLD for h in holds}
        pairs, marked, amount = [], set(), 0
        for org_id, matches in found.items():
            for m in matches:
                verdict = verdicts.get((org_id, m.key), "")
                applied = verdict == DuplicateReview.Verdict.DUPLICATE or (not verdict and m.level == cross_source.SURE)
                if applied:
                    marked |= {r.id for r in m.marked}
                    amount += m.amount
                pairs.append({
                    "org": org_id, "key": m.key, "level": m.level, "rule": m.rule, "amount": m.amount, "applied": applied,
                    "marked": [r.id for r in m.marked], "kept": [r.id for r in m.kept], "donor": m.marked[0].name,
                })
        missing = holds - {(p["org"], p["key"]) for p in pairs}
        if missing:
            raise CommandError(f"名單裡有 {len(missing)} 對「先不標」的現在找不到，沒有寫入：{sorted(missing)[:5]}")
        annual = [(should, now) for should, now in flags.values() if should != now]
        return {
            "merges": len(merges), "renames": len(renames), "marked": len(marked), "amount": amount, "holds": len(holds),
            "review": sum(p["level"] == cross_source.REVIEW for p in pairs),
            "annual_to_mark": sum(s for s, _ in annual), "annual_to_unmark": sum(n for _, n in annual), "pairs": pairs,
        }

    def _write(self, merges, renames, holds, result) -> None:
        for source, target in merges:
            if source.ubn and not target.ubn:
                Donor.objects.filter(pk=target.pk).update(**{f: getattr(source, f) for f in donor_merge.REGISTRY_FIELDS})
            candidate, _ = DonorMergeCandidate.objects.get_or_create(
                source_old_id=source.pk, target=target,
                defaults={"source": source, "source_name": source.name, "rule": RULE},
            )
            if not donor_merge.merge_candidate(candidate, recompute=False):
                raise CommandError(f"合併失敗，整批退回：{candidate}")
        for pk, name in renames.items():  # 原本的名稱留成別名，之後匯入還是歸到這一位
            donor = Donor.objects.get(pk=pk)
            DonorAlias.objects.update_or_create(name_key=donor.name_key, defaults={"name": donor.name, "donor": donor})
            key = identity_key(name)[:200]
            DonorAlias.objects.filter(name_key=key).delete()  # 新名稱是捐款人自己的名稱，不再是別名
            Donor.objects.filter(pk=pk).update(name=name, name_key=key)
        # 以前在後台合併掉的名稱也補上別名（那時候還沒有別名這張表）
        for name, target_id in DonorMergeCandidate.objects.filter(
                status=DonorMergeCandidate.Status.MERGED).values_list("source_name", "target_id"):
            key = identity_key(name)[:200]
            if not Donor.objects.filter(name_key=key).exists():
                DonorAlias.objects.get_or_create(name_key=key, defaults={"name": name, "donor_id": target_id})
        DuplicateReview.objects.bulk_create([
            DuplicateReview(organization_id=org_id, key=key, level=cross_source.SURE, rule="", donor_name="", amount=0,
                            marked_text="", kept_text="", verdict=DuplicateReview.Verdict.HOLD, decided_at=timezone.now())
            for org_id, key in holds
        ], update_conflicts=True, unique_fields=["organization", "key"], update_fields=["verdict", "decided_at"])
        DedupeSwitch.objects.update_or_create(pk=1, defaults={"enabled": True})
        annual_lists.mark_all_duplicates()
        rows = DuplicateReview.objects.filter(applied=True, active=True).values_list("marked_ids", "amount")
        marked = {pk for ids, _ in rows for pk in ids}
        expected = {pk for p in result["pairs"] if p["applied"] for pk in p["marked"]}
        really = set(Donation.objects.filter(id__in=marked, duplicate=True).values_list("id", flat=True))
        if marked != expected or really != expected or sum(a for _, a in rows) != result["amount"]:
            raise CommandError("寫入後跟唯讀試算不一樣，整批退回")

    @transaction.atomic
    def _off(self, write: bool) -> None:
        ids = {pk for row in DuplicateReview.objects.filter(applied=True).values_list("marked_ids", flat=True) for pk in row}
        if not write:
            self.stdout.write(f"會改回 {len(ids)} 筆；加 --write 才寫入")
            return
        DedupeSwitch.objects.update_or_create(pk=1, defaults={"enabled": False})
        Donation.objects.filter(id__in=ids).update(duplicate=False)
        DuplicateReview.objects.filter(applied=True).update(applied=False)
        annual_lists.mark_all_duplicates()  # 年度清冊與每月徵信那一層照舊規則重算
        self.stdout.write(f"已關掉，改回 {len(ids)} 筆")
