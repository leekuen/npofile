from django.core.management.base import BaseCommand
from django.db import transaction
from npofile_crawler.items import Item
from npofile_crawler.orgsite import clean_stored_title

from crawling.models import CrawlRecord
from orgs.models import FinancialYear, OrgDocument

# 待審核的審核紀錄裡，存報告標題的欄位
RECORD_FIELDS = {CrawlRecord.Kind.DOCUMENT: "title", CrawlRecord.Kind.FINANCIAL: "document_title"}


def new_title(old: str) -> str | None:
    """清過的標題；跟原本一樣、或清不出東西回 None（不改）。"""
    new = clean_stored_title(old or "")[:200]
    return new if new and new != old else None


def changes() -> tuple[list[tuple[str, object, str, str, int, str, str]], int]:
    """要改的：（種類, 那一筆, 欄位, 組織, 年度, 舊標題, 新標題），以及管理員鎖定、不改的年度財務筆數。"""
    out = []
    locked = 0
    for doc in OrgDocument.objects.select_related("organization").only("id", "year", "title", "organization__name"):
        if new := new_title(doc.title):
            out.append(("報告文件", doc, "title", doc.organization.name, doc.year, doc.title, new))
    for fy in (FinancialYear.objects.exclude(document_title="").select_related("organization")
               .only("id", "year", "document_title", "locked", "organization__name")):
        if new := new_title(fy.document_title):
            if fy.locked:  # 管理員在後台改過、鎖定的不動
                locked += 1
                continue
            out.append(("年度財務", fy, "document_title", fy.organization.name, fy.year, fy.document_title, new))
    pending = (CrawlRecord.objects.filter(status=CrawlRecord.Status.PENDING, kind__in=list(RECORD_FIELDS))
               .select_related("source"))
    for rec in pending:
        key = RECORD_FIELDS[rec.kind]
        old = (rec.payload or {}).get(key) or ""
        if new := new_title(old):
            out.append(("待審核", rec, key, rec.ubn, (rec.payload or {}).get("year"), old, new))
    return out, locked


def _save_record(rec: CrawlRecord, key: str, new: str) -> bool:
    """改待審核紀錄的標題，內容雜湊跟著重算（不然下次重抓算出新雜湊，審核清單會多一筆一樣的）。
    同來源已經有一筆一模一樣的（撞到唯一限制）就不改，回 False。"""
    payload = {**rec.payload, key: new}
    h = Item(rec.kind, rec.ubn, payload, external_id=rec.external_id).content_hash(rec.source.key)
    if CrawlRecord.objects.filter(source_id=rec.source_id, content_hash=h).exclude(pk=rec.pk).exists():
        return False
    CrawlRecord.objects.filter(pk=rec.pk).update(payload=payload, content_hash=h)
    return True


class Command(BaseCommand):
    help = ("報告標題去掉下載按鈕字與檔案格式徽章（LK-273）：報告文件、年度財務的報告標題、待審核的官網報告與財務紀錄。"
            "預設只列出；加 --apply 才寫入")

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="真的寫入（不加只列出）")

    def handle(self, *args, apply, **opts):
        rows, locked = changes()
        for kind, _obj, _key, who, year, old, new in rows:
            self.stdout.write(f"{kind}\t{who}\t{year}\t{old}\t→\t{new}")
        if locked:
            self.stdout.write(f"另有 {locked} 筆年度財務是管理員鎖定的，不改")
        if not apply:
            self.stdout.write(f"（試算）會改 {len(rows)} 筆；加 --apply 才寫入")
            return
        done = skipped = 0
        with transaction.atomic():
            for kind, obj, key, _who, _year, _old, new in rows:
                if isinstance(obj, CrawlRecord):
                    if not _save_record(obj, key, new):
                        skipped += 1
                        continue
                else:
                    type(obj).objects.filter(pk=obj.pk).update(**{key: new})
                done += 1
        self.stdout.write(f"已改 {done} 筆" + (f"；{skipped} 筆待審核紀錄已有一樣的，沒改" if skipped else ""))
