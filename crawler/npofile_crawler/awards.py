"""知名 NPO 獎項得獎名單（LK-260）。

獎項只當參考資訊顯示在組織頁的「獲獎紀錄」：不進揭露指數、不影響排序與層級。

- 全國性社會團體公益貢獻獎（金質、銀質；104～105 年舊制「全國性社會團體工作評鑑」優等、甲等）：
  內政部在政府資料開放平臺公開的 CSV（DATASETS）。每次讀資料集的中繼資料取下載網址，UTF-8 與 Big5 混用。
  112 年度兩份 CSV 的「年度」欄寫錯（從 112 一路加到 131），有寫年度的資料集一律用資料集的年度。
  新年度的資料集要在 DATASETS 加一行（平臺上每年金、銀各一個新資料集）。
- 傳善獎、醫療奉獻獎團體獎、國家永續發展獎民間團體類、天下永續公民獎非營利組織組：
  人工整理、跟程式一起放在 data/awards_curated.csv（每列都有出處網址）。只存事實：年度、獎名、組別、得主名稱。

名單沒有統編：照 OrgMatcher（loose_prefix）——名稱完全相同且唯一；名單沒寫「社團法人／財團法人」時，
再拿去掉法人類別的組織名稱比一次，一樣要唯一。同名多家而且只有一家沒註銷的（例：慈濟基金會另有一個已註銷的舊統編），
掛沒註銷的那家。對不上的照存（統編空白），後台可手動指定。
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from .grants import OrgMatcher
from .http import PoliteClient
from .items import Item

KEY = "npo_awards"
SOURCE_NAME = "知名 NPO 獎項得獎名單"
SITE = "https://data.gov.tw"
DATASET_API = SITE + "/api/v2/rest/dataset/{id}"
DATASET_PAGE = SITE + "/dataset/{id}"
CURATED = Path(__file__).parent / "data" / "awards_curated.csv"

SOCIAL_AWARD = "social_contribution"
SOCIAL_ORGANIZER = "內政部合作及人民團體司"
# 資料集編號 → 年度（None：一份資料集收好幾年，用列上的年度）
DATASETS: dict[int, int | None] = {
    45434: None,  # 104、105、108、109 年（含舊制工作評鑑）
    162914: 111, 162915: 111,
    170198: 112, 170199: 112,
    173826: 113, 173827: 113,
}
OLD_LEVELS = {"優等", "甲等"}  # 舊制「全國性社會團體工作評鑑」的等第

# 人工名單的獎項代號 → 顯示用的獎項總稱（當年的正式獎名在每一列的 award_name）
CURATED_AWARDS = {
    "chuanshan": "傳善獎",
    "medical_devotion": "醫療奉獻獎",
    "ncsd": "國家永續發展獎",
    "cw_csr": "天下永續公民獎",
}
AWARD_LABELS = {SOCIAL_AWARD: "全國性社會團體公益貢獻獎", **CURATED_AWARDS}


@dataclass
class Row:
    award: str  # 獎項代號
    award_name: str  # 當年的獎名
    organizer: str
    year: int  # 民國年
    level: str  # 等級／組別
    name: str  # 名單上的得主名稱
    source_url: str
    file_url: str = ""


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp950", errors="replace")


def social_award_name(year: int, level: str) -> str:
    """獎改過名：104～105 年是「全國性社會團體工作評鑑」（優等、甲等），之後是公益貢獻獎（金質、銀質）。"""
    title = "全國性社會團體工作評鑑" if level in OLD_LEVELS else AWARD_LABELS[SOCIAL_AWARD]
    return f"{year}年度{title}"


def parse_social_csv(raw: bytes, year: int | None, source_url: str, file_url: str) -> list[Row]:
    """欄位：序號、年度、類別、團體名稱、獎項、統計單位。名稱或獎項空白的列略過；年度讀不出來整份報錯。"""
    rows = list(csv.reader(io.StringIO(_decode(raw))))
    if not rows or len(rows[0]) < 5:
        raise RuntimeError(f"公益貢獻獎 CSV 欄位變了：{rows[:1]}")
    out = []
    for r in rows[1:]:
        if len(r) < 5:
            continue
        name, level = r[3].strip(), r[4].strip()
        if not name or not level:
            continue
        if year is not None:
            y = year
        else:
            try:
                y = int(r[1].strip())
            except ValueError as exc:
                raise RuntimeError(f"公益貢獻獎 CSV 年度讀不出來：{r}") from exc
        out.append(Row(SOCIAL_AWARD, social_award_name(y, level), SOCIAL_ORGANIZER, y, level, name, source_url, file_url))
    return out


def parse_curated(text: str) -> list[Row]:
    """人工名單：award,award_name,organizer,year,level,winner_name,source_url。少欄、代號不認得、沒有出處的列報錯（寧可不收也不收錯）。"""
    out = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text.lstrip("﻿"))), start=2):
        award = (r.get("award") or "").strip()
        name = (r.get("winner_name") or "").strip()
        url = (r.get("source_url") or "").strip()
        if award not in CURATED_AWARDS or not name or not url.startswith("http"):
            raise ValueError(f"awards_curated.csv 第 {i} 列不完整：{r}")
        out.append(Row(award, (r.get("award_name") or "").strip() or CURATED_AWARDS[award],
                       (r.get("organizer") or "").strip(), int(r["year"]), (r.get("level") or "").strip() or "得獎",
                       name, url))
    return out


def external_id(row: Row) -> str:
    """同一筆＝獎項＋年度＋名單上的名稱（同一年同一家拿兩個組別的，組別也算進去）。"""
    key = "|".join([row.award, str(row.year), row.name, row.level])
    return f"{row.award}-{row.year}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"


class AwardMatcher:
    """先用全部組織比；對不到（含同名多家）再只用沒註銷的組織比一次。"""

    def __init__(self, orgs: Iterable[tuple[str, str]], cancelled: Iterable[str] = ()):
        pairs = list(orgs)
        dead = set(cancelled)
        self.all = OrgMatcher(pairs, loose_prefix=True)
        self.alive = OrgMatcher([p for p in pairs if p[0] not in dead], loose_prefix=True) if dead else None

    def match(self, name: str) -> tuple[str, str] | None:
        return self.all.match(name) or (self.alive.match(name) if self.alive else None)


def match(matcher: OrgMatcher | AwardMatcher, name: str) -> str:
    hit = matcher.match(name)
    return hit[0] if hit else ""


def to_item(row: Row, matcher: OrgMatcher | AwardMatcher) -> Item:
    return Item(
        kind="award",
        ubn=match(matcher, row.name),
        external_id=external_id(row),
        source_url=row.source_url,
        data={
            "award": row.award, "award_name": row.award_name, "organizer": row.organizer, "year": row.year,
            "level": row.level, "name": row.name, "file_url": row.file_url,
        },
    )


def dataset_files(client: PoliteClient, dataset_id: int) -> list[str]:
    meta = client.get(DATASET_API.format(id=dataset_id)).json()
    result = meta.get("result", meta)
    urls = [d.get("resourceDownloadUrl") for d in result.get("distribution", [])]
    if not urls:
        raise RuntimeError(f"資料集 {dataset_id} 沒有下載檔")
    return [u for u in urls if u]


def fetch(client: PoliteClient, limit: int | None = None, orgs: Iterable[tuple[str, str]] = (),
          listed: list[int] | None = None, cancelled_ubns: Iterable[str] = ()) -> Iterator[Item]:
    """公益貢獻獎各資料集＋人工名單。limit 算的是 Item 數；listed[0] 記讀到幾份檔；cancelled_ubns＝已註銷組織的統編。"""
    matcher = AwardMatcher(orgs, cancelled_ubns)

    def rows() -> Iterator[Row]:
        curated = parse_curated(CURATED.read_text(encoding="utf-8")) if CURATED.exists() else []
        for dataset_id, year in DATASETS.items():
            for url in dataset_files(client, dataset_id):
                if listed is not None:
                    listed[0] += 1
                yield from parse_social_csv(client.get(url).content, year, DATASET_PAGE.format(id=dataset_id), url)
        if listed is not None:
            listed[0] += 1
        yield from curated

    seen: set[str] = set()
    count = 0
    for row in rows():
        item = to_item(row, matcher)
        if item.external_id in seen:  # 同一份名單重複列
            continue
        seen.add(item.external_id)
        if limit is not None and count >= limit:
            return
        count += 1
        yield item
