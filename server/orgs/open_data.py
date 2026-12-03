"""開放資料下載（LK-175）：每天把站上已公開的政府來源事實欄位整包輸出成 CSV＋JSON，附說明、授權與 zip。

放哪些、不放哪些（條件已由使用者 2026-12-02 確認）：
- 放：組織名冊、公開勸募、裁罰（組織頁直接顯示的）、政府補助、企業與團體的捐款、捐款企業排行、領域分類。
- 不放：個人捐款人（誰看得到只由 donor_rules 決定）、群眾集資、官網財報與年報、AI 整理的理念句、留言。

怎麼換上：先整份產生到 releases/<編號>/，全部成功才改 CURRENT（一個小檔，原子替換）；
任何一步失敗，CURRENT 不動，舊檔照舊可下載。公開服務見 orgs/views.py 的 open_data_file。
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import os
import re
import shutil
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from . import donor_rules, period, scoring, taxonomy
from .models import Donation, Grant, Organization, OrgCategory, Penalty, Project
from .serializers import distinct_grants

LICENSE_NAME = "CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/deed.zh-hant"
GOV_LICENSE_NAME = "政府資料開放授權條款－第 1 版"
GOV_LICENSE_URL = "https://data.gov.tw/license"

README_NAME = "README.md"
DATAPACKAGE_NAME = "datapackage.json"
ZIP_ALIAS = "npofile-open-data.zip"  # 固定網址，指到最新那份；實際檔名帶日期
MANIFEST = "manifest.json"
POINTER = "CURRENT"
KEEP_RELEASES = 2  # 換上新的之後留幾份：剛開始下載舊檔的人還下得完

SUMMARY_MAX = 300


@dataclass(frozen=True)
class Field:
    key: str
    title: str  # 中文欄名
    type: str  # string／integer／date／number
    desc: str  # 意義、單位、口徑


@dataclass(frozen=True)
class Dataset:
    name: str
    title: str
    about: str  # 這份資料一句話
    anchor: str  # 站內說明頁：口徑寫在哪
    fields: tuple[Field, ...]
    rows: Callable[[], Iterable[dict]]


def _iso(d: date | datetime | None) -> str | None:
    if d is None:
        return None
    if isinstance(d, datetime):
        d = timezone.localtime(d).date()
    return d.isoformat()


def _ad(roc_year: int | None) -> int | None:
    return roc_year + 1911 if roc_year else None


def _site(path: str) -> str:
    return f"{settings.SITE_URL.rstrip('/')}{path}"


def _squash(text: str, limit: int = SUMMARY_MAX) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _chunked(qs, size: int = 2000):
    return qs.iterator(chunk_size=size)


# ── 各資料集的列 ────────────────────────────────────────────────────────────

def _primary_fields() -> dict[int, tuple[str, str]]:
    """每個組織的主要領域（跟組織頁同口徑：管理員沒拿掉的分類，依分類表順序第一個大類）。"""
    codes: dict[int, set[str]] = {}
    for org_id, code in _chunked(OrgCategory.objects.filter(excluded=False).values_list("organization_id", "code")):
        codes.setdefault(org_id, set()).add(code)
    out: dict[int, tuple[str, str]] = {}
    for org_id, have in codes.items():
        for f in taxonomy.FIELDS:
            if f.code in have or any(s.code in have for s in f.subs):
                out[org_id] = (f.code, f.label)
                break
    return out


def _target_labels() -> dict[int, str]:
    codes: dict[int, set[str]] = {}
    for org_id, code in _chunked(OrgCategory.objects.filter(excluded=False).values_list("organization_id", "code")):
        if taxonomy.is_target(code):
            codes.setdefault(org_id, set()).add(code)
    return {
        org_id: "、".join(t.label for t in taxonomy.TARGETS if t.code in have) for org_id, have in codes.items()
    }


def organizations_rows() -> Iterator[dict]:
    primary, targets = _primary_fields(), _target_labels()
    status = dict(Organization.Status.choices)
    qs = Organization.objects.order_by("ubn").values_list(
        "id", "ubn", "name", "org_type", "city", "status", "disclosure_level", "website", "updated_at"
    )
    for oid, ubn, name, org_type, city, st, level, website, updated in _chunked(qs):
        code, label = primary.get(oid, ("", ""))
        yield {
            "ubn": ubn, "name": name, "org_type": org_type, "city": city, "status": status.get(st, st),
            "primary_field_code": code, "primary_field": label, "service_targets": targets.get(oid, ""),
            "disclosure_level": level, "disclosure_level_name": scoring.LEVEL_NAMES.get(level, ""),
            "website": website, "url": _site(f"/orgs/{ubn}"), "updated_on": _iso(updated),
        }


def fundraising_rows() -> Iterator[dict]:
    qs = (
        Project.objects.filter(channel=Project.Channel.PERMIT)
        .filter(period.project_q())
        .order_by("organization__ubn", "-period_year", "id")
        .values_list("organization__ubn", "period_year", "name", "permit_no", "target", "raised", "source_url")
    )
    for ubn, year, name, permit_no, target, raised, url in _chunked(qs):
        yield {
            "ubn": ubn, "year_roc": year, "year_ad": _ad(year), "name": name, "permit_no": permit_no,
            "permitted_amount": target, "raised_amount": raised, "source_url": url,
        }


def penalties_rows() -> Iterator[dict]:
    # 口徑只有 scoring.penalty_shown_q（LK-57）：任何時期的重大＋近 5 年的一般；輕微與更早的一般不放
    levels, cats = dict(Penalty.Level.choices), dict(Penalty.Category.choices)
    qs = (
        Penalty.objects.filter(scoring.penalty_shown_q())
        .order_by("organization__ubn", "-decided_on", "id")
        .values_list("organization__ubn", "decided_on", "authority", "category", "level", "content", "source_url")
    )
    for ubn, decided, authority, cat, level, content, url in _chunked(qs):
        yield {
            "ubn": ubn, "decided_on": _iso(decided), "authority": authority, "category": cats.get(cat, cat),
            "level": levels.get(level, level), "summary": _squash(content), "source_url": url,
        }


def grants_rows() -> Iterator[dict]:
    qs = Grant.objects.filter(period.grant_q()).select_related("organization").order_by("organization__ubn", "-year", "-amount", "id")
    for ubn, grants in itertools.groupby(_chunked(qs), key=lambda g: g.organization.ubn):
        # 同一筆補助被兩個部會的表都列出來時只留一筆：跟組織頁同一個函式
        for g in distinct_grants(list(grants)):
            yield {
                "ubn": ubn, "year_roc": g.year, "year_ad": _ad(g.year), "agency": g.agency, "purpose": g.purpose,
                "amount": g.amount, "source_url": g.source_url,
            }


def donations_rows() -> Iterator[dict]:
    labels = dict(Donation._meta.get_field("donor").related_model.Kind.choices)
    qs = (
        donor_rules.open_data_donations(Donation.objects.all())
        .annotate(roc=donor_rules.roc_year())
        .order_by("organization__ubn", "id")
        .values_list(
            "organization__ubn", "donor_id", "donor__name", "donor__kind", "donated_on", "roc", "month_only", "amount",
            "amount_note", "purpose", "source_url",
        )
    )
    for ubn, donor_id, name, kind, donated, roc, month_only, amount, note, purpose, url in _chunked(qs):
        yield {
            "ubn": ubn, "donor_id": donor_id, "donor_name": name, "donor_kind": labels[kind],
            "donated_on": _iso(donated), "date_precision": "月" if month_only else ("日" if donated else ""),
            "year_roc": roc, "year_ad": _ad(roc),
            # 金額寫成範圍等讀不出確定數字的，金額留空、原文放 amount_note（站上也不算進加總）
            "amount": None if note else amount, "amount_note": note,
            "purpose": donor_rules.clean_purpose(purpose), "source_url": url,
        }


def donors_rows() -> Iterator[dict]:
    labels = dict(Donation._meta.get_field("donor").related_model.Kind.choices)
    qs = donor_rules.public_donors().order_by("pk")
    for d in _chunked(qs):
        yield {
            "donor_id": d.pk, "name": d.name, "kind": labels[d.kind], "ubn": d.ubn, "total_5y": d.total,
            "org_count": d.org_count, "url": _site(f"/donors/{d.pk}"),
        }


def taxonomy_rows() -> Iterator[dict]:
    for f in taxonomy.FIELDS:
        yield {"code": f.code, "name": f.label, "parent_code": "", "kind": "領域"}
        for s in f.subs:
            yield {"code": s.code, "name": s.label, "parent_code": f.code, "kind": "子領域"}
    for t in taxonomy.TARGETS:
        yield {"code": t.code, "name": t.label, "parent_code": "", "kind": "服務對象"}


F = Field
DATASETS: tuple[Dataset, ...] = (
    Dataset(
        "organizations", "組織名冊", "全部收錄的非營利組織（含還沒有任何紀錄的，來源是財政部名冊）。", "/about#score",
        (
            F("ubn", "統一編號", "string", "8 碼；全部資料集都用它連回組織。"),
            F("name", "名稱", "string", "名冊上的組織名稱。"),
            F("org_type", "團體類型", "string", "例：財團法人、社團法人。"),
            F("city", "縣市", "string", "所在縣市；名冊沒寫的留空。"),
            F("status", "營運狀態", "string", "營運中、已註銷、已撤銷、擅自歇業。"),
            F("primary_field_code", "主要領域代碼", "string", "對應 taxonomy 的 code；沒有分類的留空。"),
            F("primary_field", "主要領域", "string", "同組織頁標示的第一個領域；部分是依名稱推測，見「分類怎麼來」。"),
            F("service_targets", "服務對象", "string", "多個以「、」分隔；沒有的留空。"),
            F("disclosure_level", "揭露層級", "integer", "0～4：0 資料不足（沒到銅級）、1 銅、2 銀、3 金、4 鑽石；只代表公開了多少資料，不是好壞評價。"),
            F("disclosure_level_name", "揭露層級名稱", "string", "資料不足、身分可查、活動可查、財務可查、長期可查。"),
            F("website", "官網", "string", "沒有的留空。"),
            F("url", "本站網址", "string", "NPOFile 的組織頁。"),
            F("updated_on", "資料更新日", "date", "本站這個組織的資料最後更新日（ISO 日期）。"),
        ),
        organizations_rows,
    ),
    Dataset(
        "fundraising", "公開勸募", "衛福部公益勸募管理系統上，組織近 5 年的勸募活動（不含群眾集資）。", "/about#public-raised",
        (
            F("ubn", "統一編號", "string", "募款組織。"),
            F("year_roc", "年度（民國）", "integer", "依活動開始日期；沒有就看名稱開頭的年度，看不出來的留空。"),
            F("year_ad", "年度（西元）", "integer", "同上，換算成西元。"),
            F("name", "勸募活動名稱", "string", "許可文件上的活動名稱。"),
            F("permit_no", "許可文號", "string", "勸募許可字號。"),
            F("permitted_amount", "許可金額", "integer", "新臺幣元；預計募得的金額。"),
            F("raised_amount", "實募金額", "integer", "新臺幣元；申報的實際募得金額，還沒申報的留空。"),
            F("source_url", "來源網址", "string", "衛福部公益勸募管理系統的活動頁。"),
        ),
        fundraising_rows,
    ),
    Dataset(
        "penalties", "裁罰", "組織頁直接顯示的受裁罰紀錄：任何時期的重大，加上處分日在近 5 年內的一般（輕微不放）。", "/penalty-levels",
        (
            F("ubn", "統一編號", "string", "受處分組織。"),
            F("decided_on", "處分日期", "date", "ISO 日期；來源沒寫的留空。"),
            F("authority", "處分機關", "string", "公告機關。"),
            F("category", "類型", "string", "公益勸募、勞動法令、環境保護、政府採購停權、社福補助停止。"),
            F("level", "等級", "string", "重大或一般，分法見「裁罰怎麼分級」。"),
            F("summary", "摘要", "string", f"處分內容，超過 {SUMMARY_MAX} 字截斷；完整內容與裁罰以原機關公告為準。"),
            F("source_url", "來源網址", "string", "原機關公告或資料集。"),
        ),
        penalties_rows,
    ),
    Dataset(
        "grants", "政府補助", "各機關每季公開的補(捐)助案件（近 5 年；同一案被兩份表重複列的只留一筆）。", "/about#sources",
        (
            F("ubn", "統一編號", "string", "受補助組織。"),
            F("year_roc", "年度（民國）", "integer", "補助年度。"),
            F("year_ad", "年度（西元）", "integer", "同上，換算成西元。"),
            F("agency", "補助機關", "string", "例：衛生福利部社會及家庭署。"),
            F("purpose", "計畫名稱", "string", "補助事項或用途，照來源表寫法。"),
            F("amount", "金額", "integer", "新臺幣元；核定金額（含累積）。"),
            F("source_url", "來源網址", "string", "公開該補助的資料集。"),
        ),
        grants_rows,
    ),
    Dataset(
        "donations", "企業與團體捐款", "清冊與依法公開資料上，企業與團體捐給組織的明細（近 5 年；個人與匿名不放）。", "/about#donors",
        (
            F("ubn", "受贈組織統編", "string", "收到捐款的組織。"),
            F("donor_id", "捐款人編號", "integer", "對應 donors 的 donor_id，也是本站捐款企業頁網址 /donors/<編號>。"),
            F("donor_name", "捐款人名稱", "string", "企業或團體名稱。"),
            F("donor_kind", "捐款人類型", "string", "企業或團體。"),
            F("donated_on", "捐款日期", "date", "ISO 日期；年度清冊只有年度的留空。"),
            F("date_precision", "日期精確度", "string", "日：到日；月：來源只公開月份，日期是該月最後一天；空白：沒有日期。"),
            F("year_roc", "年度（民國）", "integer", "清冊年度，或捐款日期的年度。"),
            F("year_ad", "年度（西元）", "integer", "同上，換算成西元。"),
            F("amount", "金額", "integer", "新臺幣元；來源只寫範圍的留空，原文見 amount_note。"),
            F("amount_note", "金額原文", "string", "金額讀不出確定數字時的原文；站上不算進加總。"),
            F("purpose", "用途", "string", "捐贈用途；來源沒寫或寫「無」的留空。"),
            F("source_url", "來源網址", "string", "清冊或公開資訊頁面。"),
        ),
        donations_rows,
    ),
    Dataset(
        "donors", "捐款企業", "「捐款企業」排行上的企業與團體（近 5 年；政策性捐助分開，不計入）。", "/about#donors",
        (
            F("donor_id", "捐款人編號", "integer", "本站編號。"),
            F("name", "名稱", "string", "同公司不同寫法已合併。"),
            F("kind", "類型", "string", "企業或團體。"),
            F("ubn", "統一編號", "string", "對得到商工登記才有，沒有的留空。"),
            F("total_5y", "近 5 年合計", "integer", "新臺幣元；不含政策性捐助。"),
            F("org_count", "受贈組織數", "integer", "近 5 年捐給幾個組織。"),
            F("url", "本站網址", "string", "NPOFile 的捐款企業頁。"),
        ),
        donors_rows,
    ),
    Dataset(
        "taxonomy", "領域與服務對象", "組織分類表：領域（大類、小類）與服務對象的代碼、名稱、上層。", "/about#categories",
        (
            F("code", "代碼", "string", "例：welfare、welfare.family、target.children。"),
            F("name", "名稱", "string", "分類名稱。"),
            F("parent_code", "上層代碼", "string", "小類的大類代碼；其餘留空。"),
            F("kind", "種類", "string", "領域、子領域、服務對象。"),
        ),
        taxonomy_rows,
    ),
)
BY_NAME = {d.name: d for d in DATASETS}


# ── 寫檔 ────────────────────────────────────────────────────────────────────

def _write(ds: Dataset, out: Path) -> dict:
    """同一趟讀取同時寫 CSV（UTF-8 含 BOM，Excel 直接開不亂碼）與 JSON（陣列）。回傳筆數。"""
    keys = [f.key for f in ds.fields]
    n = 0
    with open(out / f"{ds.name}.csv", "w", encoding="utf-8-sig", newline="") as cf, open(
        out / f"{ds.name}.json", "w", encoding="utf-8", newline="\n"
    ) as jf:
        writer = csv.writer(cf, lineterminator="\r\n")
        writer.writerow(keys)
        jf.write("[")
        for row in ds.rows():
            writer.writerow(["" if row[k] is None else row[k] for k in keys])
            jf.write(("\n" if n == 0 else ",\n") + json.dumps({k: row[k] for k in keys}, ensure_ascii=False))
            n += 1
        jf.write("\n]\n")
    return {"rows": n}


def _file_info(path: Path) -> dict:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": h.hexdigest()}


def readme_text(data_date: str, infos: dict[str, dict]) -> str:
    site = _site("")
    lines = [
        "# 非營利檔案 NPOFile 開放資料",
        "",
        f"資料日期：{data_date}（每天凌晨更新，這個包是當天重算之後的版本）",
        f"網站：{site}　說明頁：{_site('/data')}",
        "",
        "## 授權",
        "",
        f"- 本站整理的部分：{LICENSE_NAME}（{LICENSE_URL}），使用時請註明出處。",
        f"- 原始政府資料：依《{GOV_LICENSE_NAME}》（{GOV_LICENSE_URL}）利用，原提供機關列在 {_site('/about#sources')}。",
        "",
        "## 引用方式",
        "",
        f"「資料來源：非營利檔案 NPOFile，資料日期 {data_date}，{_site('/data')}」",
        "引用單一組織時，請連到該組織頁（每份資料的 url 欄或 ubn 欄對得到：" + _site("/orgs/<統一編號>") + "）。",
        "",
        "## 限制",
        "",
        f"- 公開募款不是全部捐款：fundraising 只有申請勸募許可的公開募款，定期定額、會員、企業指定捐贈等不在內（{_site('/about#public-raised')}）。",
        f"- 裁罰以原機關公告為準：penalties 只放組織頁直接顯示的（重大與近 5 年一般），摘要可能被截斷（分級見 {_site('/penalty-levels')}）。",
        "- 募款、補助、捐款只收近 5 年（民國年度）；裁罰不受年限。",
        "- 揭露層級只代表資料公開了多少，不是組織好壞的評價。",
        "- 不含：個人捐款人、群眾集資專案、組織官網的財報與年報內容、AI 整理的介紹、使用者留言。",
        "- donations 的捐款人編號不一定都在 donors 裡：donors 跟「捐款企業」排行一樣，政策性捐助不計入。",
        "",
        "## 檔案",
        "",
        "每份資料有 CSV（UTF-8 含 BOM，Excel 直接開）與 JSON（物件陣列）兩種，欄位相同；日期是 ISO 格式（YYYY-MM-DD），金額是新臺幣整數元，空值在 CSV 是空白、在 JSON 是 null。",
        "datapackage.json 是 Frictionless Data 格式的描述檔，給程式讀。",
        "",
    ]
    for ds in DATASETS:
        info = infos[ds.name]
        lines += [
            f"### {ds.name}（{ds.title}，{info['rows']:,} 筆）",
            "",
            ds.about,
            f"口徑說明：{_site(ds.anchor)}",
            "",
            "| 欄位 | 中文名 | 型別 | 說明 |",
            "|---|---|---|---|",
            *[f"| {f.key} | {f.title} | {f.type} | {f.desc} |" for f in ds.fields],
            "",
        ]
    return "\n".join(lines)


def datapackage(data_date: str, infos: dict[str, dict]) -> dict:
    type_map = {"string": "string", "integer": "integer", "date": "date", "number": "number"}
    return {
        "name": "npofile-open-data",
        "title": "非營利檔案 NPOFile 開放資料",
        "description": "台灣非營利組織的名冊、公開勸募、裁罰、政府補助、企業與團體捐款、領域分類。",
        "homepage": _site("/data"),
        "version": data_date,
        "created": data_date,
        "licenses": [
            {"name": "CC-BY-4.0", "title": LICENSE_NAME, "path": LICENSE_URL},
            {"name": "open-government-data-license-tw-1.0", "title": GOV_LICENSE_NAME, "path": GOV_LICENSE_URL},
        ],
        "sources": [{"title": "非營利檔案 NPOFile 資料說明（原始來源清單）", "path": _site("/about#sources")}],
        "resources": [
            {
                "name": ds.name,
                "title": ds.title,
                "description": ds.about,
                "path": f"{ds.name}.csv",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "bytes": infos[ds.name]["csv"]["bytes"],
                "hash": f"sha256:{infos[ds.name]['csv']['sha256']}",
                "schema": {
                    "fields": [
                        {"name": f.key, "title": f.title, "type": type_map[f.type], "description": f.desc} for f in ds.fields
                    ]
                },
            }
            for ds in DATASETS
        ],
    }


def _zip_all(out: Path, zip_name: str, names: list[str]) -> None:
    with zipfile.ZipFile(out / zip_name, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.write(out / n, n)


def build(root: Path | None = None, today: date | None = None) -> dict:
    """產生一整份並換上。失敗就丟例外，CURRENT 不動、半成品清掉。回傳新的 manifest。"""
    root = Path(root or settings.OPEN_DATA_DIR)
    today = today or timezone.localdate()
    data_date = today.isoformat()
    release = f"{timezone.localtime():%Y%m%d-%H%M%S-%f}-{os.getpid()}"
    out = root / "releases" / release
    out.mkdir(parents=True, exist_ok=False)
    try:
        infos: dict[str, dict] = {}
        for ds in DATASETS:
            info = _write(ds, out)
            info["csv"] = _file_info(out / f"{ds.name}.csv")
            info["json"] = _file_info(out / f"{ds.name}.json")
            infos[ds.name] = info
        (out / README_NAME).write_text(readme_text(data_date, infos), encoding="utf-8", newline="\n")
        (out / DATAPACKAGE_NAME).write_text(
            json.dumps(datapackage(data_date, infos), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        zip_name = f"npofile-open-data-{today:%Y%m%d}.zip"
        members = [README_NAME, DATAPACKAGE_NAME] + [f"{ds.name}.{ext}" for ds in DATASETS for ext in ("csv", "json")]
        _zip_all(out, zip_name, members)
        manifest = {
            "available": True,
            "data_date": data_date,
            "generated_at": timezone.now().isoformat(),
            "license": {"name": LICENSE_NAME, "url": LICENSE_URL},
            "gov_license": {"name": GOV_LICENSE_NAME, "url": GOV_LICENSE_URL},
            "zip": {**_file_info(out / zip_name), "alias": ZIP_ALIAS},
            "readme": _file_info(out / README_NAME),
            "datapackage": _file_info(out / DATAPACKAGE_NAME),
            "datasets": [
                {
                    "name": ds.name, "title": ds.title, "about": ds.about, "anchor": ds.anchor,
                    "rows": infos[ds.name]["rows"], "csv": infos[ds.name]["csv"], "json": infos[ds.name]["json"],
                    "fields": [{"key": f.key, "title": f.title, "type": f.type, "desc": f.desc} for f in ds.fields],
                }
                for ds in DATASETS
            ],
        }
        (out / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        raise
    # 全部成功才換上：CURRENT 是一個小檔，原子替換
    tmp = root / f".{POINTER}.{os.getpid()}"
    tmp.write_text(release, encoding="utf-8")
    os.replace(tmp, root / POINTER)
    _prune(root, keep=release)
    return manifest


def _prune(root: Path, keep: str) -> None:
    releases = sorted(p for p in (root / "releases").iterdir() if p.is_dir())
    for p in releases[:-KEEP_RELEASES]:
        if p.name != keep:
            shutil.rmtree(p, ignore_errors=True)


# ── 讀（公開服務用）────────────────────────────────────────────────────────

def current_dir(root: Path | None = None) -> Path | None:
    root = Path(root or settings.OPEN_DATA_DIR)
    try:
        release = (root / POINTER).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    path = root / "releases" / release
    return path if release and path.is_dir() else None


def current_manifest(root: Path | None = None) -> dict | None:
    d = current_dir(root)
    if d is None:
        return None
    try:
        return json.loads((d / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def public_names(manifest: dict) -> dict[str, str]:
    """公開的檔名（只有這些）→ 實際檔名。固定網址的 zip 別名指到帶日期的那份。"""
    names = {manifest["readme"]["name"]: manifest["readme"]["name"], manifest["datapackage"]["name"]: manifest["datapackage"]["name"]}
    for ds in manifest["datasets"]:
        for ext in ("csv", "json"):
            names[ds[ext]["name"]] = ds[ext]["name"]
    names[manifest["zip"]["name"]] = manifest["zip"]["name"]
    names[manifest["zip"]["alias"]] = manifest["zip"]["name"]
    return names
