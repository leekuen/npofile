"""付費的企業捐款名單（LK-354）：一個領域一份，管理員在後台下載 CSV、手動寄給買家；介紹頁的家數與範例也從這裡拿。

- 領域固定 8 個（`LISTS`）。不照站上的八大領域切：那是看登記用途，大型組織一次登記好幾種，「環境保護」會有六成是捐給慈濟的。
- 哪些組織算這個領域，看它實際在做什麼（`_doing`）：組織名稱有寫、近 5 年至少 2 個勸募活動名稱有寫，或管理員指定。
  一個組織可以算進好幾個領域。
- 哪些捐款算數照 `peer_funders.legal_donations`（近 5 年、不重複、具名），代收的捐款與政府機關不算。多做兩件事：
  - 只留名稱看得出是公司或法人的，不列個人捐款人（`donor_rules.is_sellable_name`）。
  - 公開資訊觀測站、保險業公開資訊觀測站的著作權屬原網站，這兩個來源的紀錄整筆不算（使用者 2026-12-28 決定）。
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import median

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from npofile_crawler.corporate_gifts import INS_SOURCE_NAME, MOPS_SOURCE_NAME
from npofile_crawler.donors import is_agency, is_collected

from . import donor_rules, peer_funders, period, taxonomy
from .models import Donation, Donor, DuplicateReview, OrgCategory, Project


@dataclass(frozen=True)
class FunderList:
    key: str  # 網址與檔名用
    code: str  # 分類表的代號

    @property
    def label(self) -> str:
        return taxonomy.LABELS[self.code]


# 上架的領域（順序就是介紹頁與後台的順序）。條件與家數見 tickets/LK-354
LISTS = (
    FunderList("children", "target.children"),
    FunderList("disability", "target.disability"),
    FunderList("elderly", "target.elderly"),
    FunderList("poor", "target.poor"),
    FunderList("education", "education"),
    FunderList("health", "health"),
    FunderList("animal", "animal"),
    FunderList("environment", "environment"),
)
BY_KEY = {x.key: x for x in LISTS}

HEADERS = (
    "名稱", "統一編號", "類型", "捐過幾個這個領域的組織", "近3年有沒有捐給這個領域", "常見一筆金額（元）", "本站紀錄頁面",
)
SAMPLE_KEY = "children"  # 介紹頁範例用哪個領域
SAMPLE_SIZE = 3
CACHE_VERSION = "v3"  # 口徑一改就升版（v3：姓名辨識補規則，LK-356）

_EXCLUDED_NAMES = frozenset((MOPS_SOURCE_NAME, INS_SOURCE_NAME))
_EXCLUDED_HOSTS = ("//mops.twse.com.tw", "//mopsov.twse.com.tw", "//ins-info.ib.gov.tw")


def is_excluded_source(name: str, url: str) -> bool:
    """不能拿來賣的來源。當事方提供的捐贈，佐證網址指到這兩個網站的也算。"""
    return name in _EXCLUDED_NAMES or any(host in (url or "").lower() for host in _EXCLUDED_HOSTS)


def _listable(name: str) -> bool:
    return donor_rules.is_sellable_name(name) and not is_collected(name) and not is_agency(name)


def _doing(code: str) -> set[int]:
    """實際在做這個領域的組織。登記用途不算根據。"""
    cats = list(
        OrgCategory.objects.filter(code=code, excluded=False).values_list("organization_id", "organization__name", "source")
    )
    hits: Counter[int] = Counter(
        org_id for org_id, name in Project.objects.filter(
            period.project_q(), organization_id__in=[org_id for org_id, _name, _source in cats],
        ).values_list("organization_id", "name")
        if code in taxonomy.infer_codes(["", name])
    )
    return {
        org_id for org_id, name, source in cats
        if source == OrgCategory.Source.ADMIN or code in taxonomy.infer_codes([name])
        or hits[org_id] >= peer_funders.MIN_PROJECTS
    }


def _only_kept_elsewhere() -> set[int]:
    """標成重複、但「留下的那幾筆」全來自不能賣的來源的捐款（LK-357）：這份名單不算那個來源，
    不把這筆算回來，這次捐款就會整個消失。一組只算一筆，不會重複算。"""
    rows = list(DuplicateReview.objects.filter(active=True, applied=True).values_list("marked_ids", "kept_ids"))
    ids = {pk for marked, kept in rows for pk in (*marked, *kept)}
    sellable = {
        pk: not is_excluded_source(name, url)
        for pk, name, url in Donation.objects.filter(id__in=ids).values_list("id", "source_name", "source_url")
    }
    out, used = set(), set()
    for marked, kept in sorted(rows):
        if any(sellable.get(pk) for pk in kept) or used & set(kept):
            continue
        mine = [pk for pk in marked if sellable.get(pk)]
        if mine:
            out.update(mine)
            used.update(kept)
    return out


def _donations():
    """`peer_funders.legal_donations` 加上 `_only_kept_elsewhere`；後者一樣要過期間、隱藏、匿名、姓名那些規則。"""
    back = _only_kept_elsewhere()
    if not back:
        return peer_funders.legal_donations()
    return donor_rules.public_donations(
        Donation.objects.filter(period.donation_q() | (Q(id__in=back) & period.donation_window_q())),
    ).filter(is_anonymous=False).exclude(donor__hidden=True)


def funders_for(key: str) -> list[dict]:
    """一個領域的付費名單：捐過的組織多的在前；同數看近 3 年有沒有、再看常見金額。"""
    this_year = period.today().year - 1911
    recent_since = this_year - (peer_funders.RECENT_YEARS - 1)
    listable: dict[int, bool] = {}  # 同一位常有好多筆，名稱只判一次
    donors: dict[int, tuple[str, str]] = {}
    orgs, amounts, recent = defaultdict(set), defaultdict(list), set()
    donations = (
        _donations().filter(organization_id__in=_doing(BY_KEY[key].code))
        .annotate(_y=donor_rules.roc_year())
        .values_list("donor_id", "donor__name", "donor__kind", "organization_id", "_y", "project__period_year", "amount",
                     "amount_note", "source_name", "source_url")
    )
    for donor_id, name, kind, org_id, year, project_year, amount, note, s_name, s_url in donations:
        if donor_id not in listable:
            listable[donor_id] = _listable(name)
        if not listable[donor_id] or is_excluded_source(s_name, s_url):
            continue
        donors[donor_id] = (name, peer_funders.TYPE_LABELS[peer_funders.donor_type(kind, name)])
        orgs[donor_id].add(org_id)
        if amount > 0 and not note:
            amounts[donor_id].append(amount)
        year = year or project_year
        # 年度晚於今年的多半是清冊打錯（LK-38），不拿來當「近 3 年有」
        if year is not None and recent_since <= year <= this_year:
            recent.add(donor_id)
    out = [
        {
            "donor_id": donor_id, "name": name, "type_label": type_label, "org_count": len(orgs[donor_id]),
            "recent": donor_id in recent,
            "median_amount": int(median(amounts[donor_id])) if amounts[donor_id] else None,
        }
        for donor_id, (name, type_label) in donors.items()
    ]
    out.sort(key=lambda x: (-x["org_count"], not x["recent"], -(x["median_amount"] or 0), x["name"]))
    return out


def rows_for(key: str) -> list[list]:
    """CSV 每家一列。"""
    funders = funders_for(key)
    ubns = dict(Donor.objects.exclude(ubn="").values_list("pk", "ubn"))
    site = settings.SITE_URL.rstrip("/")
    return [
        [
            f["name"], ubns.get(f["donor_id"], ""), f["type_label"], f["org_count"], "是" if f["recent"] else "否",
            "" if f["median_amount"] is None else f["median_amount"], f"{site}/donors/{f['donor_id']}",
        ]
        for f in funders
    ]


def overview() -> dict:
    """介紹頁與後台用：每個領域的家數、近 3 年有捐的家數，加上一個領域的前幾家當範例。
    算一次放共用快取，key 跟著資料變動；每天的 `warm_peer_funders` 會先算好。"""
    key = f"funder_export:{CACHE_VERSION}:{peer_funders._stamp()}"
    data = cache.get(key)
    if data is None:
        lists, sample = [], None
        for x in LISTS:
            funders = funders_for(x.key)
            lists.append({
                "key": x.key, "label": x.label, "total": len(funders), "recent": sum(f["recent"] for f in funders),
            })
            if x.key == SAMPLE_KEY and funders:
                sample = {"label": x.label, "funders": funders[:SAMPLE_SIZE]}
        data = {"lists": lists, "sample": sample}
        cache.set(key, data, peer_funders.CACHE_SECONDS)
    return data


def _cell(value):
    """試算表會把 = + - @ 開頭的格子當公式跑。"""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def to_csv(rows: list[list]) -> bytes:
    """Excel 直接打開不亂碼（UTF-8 加 BOM）；統一編號的前導零用 ="…" 保住。"""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADERS)
    for row in rows:
        cells = [_cell(v) for v in row]
        if cells[1]:
            cells[1] = f'="{cells[1]}"' if str(cells[1]).isdigit() else cells[1]
        writer.writerow(cells)
    return out.getvalue().encode("utf-8-sig")
