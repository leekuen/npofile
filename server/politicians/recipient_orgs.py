"""政治人物捐過、站上還沒收錄的受贈方，依政府名冊新增組織（LK-240）。

政治獻金賸餘捐贈的受贈方很多是社區發展協會、宗親會、宮廟這類地方團體，不在財政部名冊上，所以站上沒有組織頁。
這裡只在下面全部成立時才新增組織（條件確認見 tickets/LK-240）：

1. 受贈方有統一編號（監察院會計報告書上申報的；檢查碼要對，「00000000」不算），而且站上還沒有這個統編。
2. 不是政府機關、學校（縣市政府、公所、局處、專戶、民防義消、國中小、大學…），這些照舊只寫受贈方原文。
3. 名稱對得到一份政府名冊（地方人民團體與社區發展協會名冊、內政部寺廟名冊、全國性人民團體名冊…）上還沒連組織的那一列：
   去掉法人字樣與括號後完全相同；名稱帶縣市的（「臺中市北屯區和平社區發展協會」）要跟名冊縣市相同，
   沒帶縣市的要全國名冊上只有這一個縣市有這個名字、而且就是申報的選舉縣市。
4. 名冊上有統編的（寺廟名冊部分列有）要跟申報的統編相同。

新增的組織：名稱用名冊上的寫法、縣市用名冊縣市，出處記名冊與監察院資料集；地址、電話、負責人一律不填（名冊上那幾欄本來就沒存）。
建好後把同統編的捐贈、同名同縣市的名冊列接上。每天跑一次（排在 recompute_scores 前面）；跑幾次結果都一樣。
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from django.db import transaction
from npofile_crawler import news as feeds

from community.applications import ubn_checksum_ok
from orgs.models import Organization, RegistryEntry

from .models import FundGift

FUND_SOURCE = "監察院政治獻金賸餘捐贈（受贈方統一編號）"

# 政府機關、專戶、民防義消：名稱裡有這些字（但是是協會、基金會、促進會這類團體的不算）
GOV_RE = re.compile(r"政府|公所|社會局|教育局|警察局|消防局|衛生局|社會處|教育處|分局|派出所|衛生福利部|專戶|民防|義勇消防|義警|"
                    r"[部署局處]$")
GROUP_SUFFIX_RE = re.compile(r"(協會|基金會|促進會|協進會|聯合會|學會|宗親會|同鄉會|校友會)$")
SCHOOL_RE = re.compile(r"(國民小學|國民中學|國小|國中|高級中學|高級中等學校|高中|中學|大學|學院|學校|附小|幼兒園|幼稚園)$")

COUNTIES = ("臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市", "基隆市", "新竹市", "嘉義市", "新竹縣", "苗栗縣",
            "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣")
# 縣市合併前的舊名
OLD_COUNTIES = {"臺北縣": "新北市", "桃園縣": "桃園市", "臺中縣": "臺中市", "臺南縣": "臺南市", "高雄縣": "高雄市"}
PREFIX_RE = re.compile(r"^(?:社團法人|財團法人)?(" + "|".join([*COUNTIES, *OLD_COUNTIES]) + ")")


def is_gov_or_school(name: str) -> bool:
    key = _county(feeds.fold(name))
    if GROUP_SUFFIX_RE.search(key):
        return False
    return bool(GOV_RE.search(key) or SCHOOL_RE.search(key))


def name_county(name: str) -> str:
    """名稱開頭寫的縣市（舊縣名換成現在的）；沒寫回空字串。"""
    m = PREFIX_RE.match(_county(feeds.fold(name)))
    if not m:
        return ""
    return OLD_COUNTIES.get(m.group(1), m.group(1))


def _county(text: str) -> str:
    return (text or "").replace("台", "臺").strip()


def _valid_ubn(ubn: str) -> bool:
    return bool(re.fullmatch(r"\d{8}", ubn or "")) and ubn != "00000000" and ubn_checksum_ok(ubn)


class RegistryIndex:
    """名冊上還沒連組織的列：比對字串 → {縣市: [列]}。同一個團體在兩份名冊（地方名冊＋寺廟名冊）各一列算同一個。"""

    def __init__(self):
        self.rows: dict[str, dict[str, list[RegistryEntry]]] = defaultdict(lambda: defaultdict(list))
        for e in RegistryEntry.objects.filter(organization=None).exclude(county=""):
            self.rows[feeds.search_key(e.registry_name)][_county(e.county)].append(e)

    def find(self, recipient: str, area: str) -> list[RegistryEntry]:
        """對到的名冊列（同一個縣市的）；對不到或分不出是哪個縣市的回空的。"""
        by_county = self.rows.get(feeds.search_key(recipient))
        if not by_county:
            return []
        county = name_county(recipient)
        if county:
            return by_county.get(county, [])
        if len(by_county) == 1 and _county(area) in by_county:
            return by_county[_county(area)]
        return []


def candidates() -> dict[str, set[tuple[str, str]]]:
    """還沒對到組織、有統編的受贈方：統編 → {(受贈方原文, 選舉縣市)}。下架的不算。"""
    out: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for ubn, name, area in (FundGift.objects.filter(organization=None, hidden=False)
                            .values_list("recipient_ubn", "recipient_name", "area")):
        if _valid_ubn(ubn):
            out[ubn].add((name, area))
    return out


@transaction.atomic
def add() -> tuple[Counter, list[str]]:
    """依名冊新增組織；回傳統計（created、各種略過原因）與新增的組織（「統編 名稱」）。"""
    stats: Counter = Counter()
    existing = set(Organization.objects.values_list("ubn", flat=True))
    index = RegistryIndex()
    created: list[str] = []
    for ubn, recipients in sorted(candidates().items()):
        if ubn in existing:
            continue  # 站上已有這個統編：relink 會接上
        if any(is_gov_or_school(name) for name, _ in recipients):
            stats["skip_gov_school"] += 1
            continue
        found: dict[int, RegistryEntry] = {}
        for name, area in recipients:
            for e in index.find(name, area):
                found[e.pk] = e
        if not found:
            stats["skip_not_in_registry"] += 1
            continue
        groups = {(feeds.search_key(e.registry_name), _county(e.county)) for e in found.values()}
        if len(groups) != 1:
            stats["skip_ambiguous"] += 1  # 同一個統編的不同寫法對到不同團體
            continue
        if any(e.registry_ubn and e.registry_ubn != ubn for e in found.values()):
            stats["skip_ubn_conflict"] += 1
            continue
        entries = sorted(found.values(), key=lambda e: (e.source_name != "地方政府人民團體與社區發展協會名冊", e.pk))
        first = entries[0]
        dataset_ids = sorted(FundGift.objects.filter(recipient_ubn=ubn).values_list("dataset_id", flat=True).distinct())
        links = [{"name": e.source_name, "url": e.source_url} for e in entries]
        links.append({"name": FUND_SOURCE, "url": f"https://data.gov.tw/dataset/{dataset_ids[0]}" if dataset_ids else ""})
        unique_links = [link for i, link in enumerate(links) if link["name"] not in {x["name"] for x in links[:i]}]
        org = Organization.objects.create(ubn=ubn, name=first.registry_name[:200], city=_county(first.county)[:10],
                                          source_links=unique_links)
        RegistryEntry.objects.filter(pk__in=found, org_manual=False).update(organization=org)
        stats["gifts_linked"] += FundGift.objects.filter(organization=None, recipient_ubn=ubn).update(organization=org)
        stats["created"] += 1
        created.append(f"{ubn} {org.name}")
        existing.add(ubn)
    return stats, created
