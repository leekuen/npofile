"""政府對民間團體及個人補(捐)助（LK-19 衛福部主管、LK-24 勞動部就業安定基金、LK-30 國教署／勞發署／新住民發展基金／海委會）。

依《中央政府各機關對民間團體及個人補(捐)助預算執行應注意事項》第 7 點，各機關每季公開核定的補(捐)助案件。
衛福部（含社會及家庭署、健保署、疾管署等所屬）的彙總表放在政府資料開放平臺 dataset 44952，
每年度一份「截至第 N 季止」的累計表：同一年取季數最大的那份就是那年最新、最完整的。

各機關照同一套規定公開，欄位大致相同（括號半形全形、有沒有「項次」「補(捐)助機關」欄、日期寫法各家不同）；
每個資料集一個 `DatasetSpec`，要加新的部會多一行設定。
有的資料集同一季分好幾份表（例：勞發署的公務預算、特別預算），`variant_re` 標出怎麼分；
有的資料集只放一份「清單」CSV、每季的表要再點進公告頁拿附件（海委會），`index=True`。
LK-108／LK-117：有的資料集整個只有一份表、每列自己帶年度或日期（文化部、客委會、水利署、臺北市兵役局），`whole="CSV"`／`"XML"`；
欄名寫法跟季報不一樣的用 `columns` 對到同一組欄位。有統編欄的（水利署）統編在名冊裡就直接用統編對組織。

表上的受補助對象只有名稱、沒有統編；名稱對組織由呼叫端給的組織名冊（`orgs`）比對，對不到的不回傳
（多半是醫院診所、社區發展協會、公會、個人，不在收錄的非營利組織裡）。
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from urllib.parse import urljoin
from xml.etree.ElementTree import iterparse

from .donors import _ROW, _cells
from .http import PoliteClient
from .items import Item, money, roc_date

DATASET_API = "https://data.gov.tw/api/v2/rest/dataset/{id}"
DATASET_PAGE = "https://data.gov.tw/dataset/{id}"


@dataclass(frozen=True)
class DatasetSpec:
    id: int
    name: str                           # 存進資料的來源名稱
    title_re: re.Pattern | None = None  # 資料集裡只拿標題符合的檔（None＝全部）
    agency: str = ""                    # 表上沒有「補(捐)助機關」欄時用這個
    variant_re: re.Pattern | None = None  # 同一年有幾份不同的表：標題裡符合的字當成「哪一份」，每份各取季數最大的
    prefix_re: re.Pattern | None = None   # 受補助對象前面黏著承辦單位（例：「北基宜花金馬分署某某協會」）：切下來當補助機關（跟就業安定基金的寫法一樣）
    index: bool = False                   # 資料集只有一份清單 CSV（名稱、連結、期間），每季的表要照連結再抓
    whole: str = ""                       # 整個資料集一份表、每列自帶年度或日期：讀哪個格式（CSV｜XML）；空白＝每年每季一份累計表
    columns: tuple[tuple[str, str], ...] = ()  # 這個資料集自己的欄名（比對時拿掉空白與括號）→ 欄位（agency、recipient、amount…）


# 衛福部主管：同一個資料集還有「補(捐)助情形季報表」「補助地方政府情形表」，只拿逐筆列出受補助對象的彙總表；
# 標題寫法每年不太一樣：「對民間團體及個人補(捐)助經費彙總表」「公務團體個人補(捐)助彙總表」
TITLE_RE = re.compile(r"團體及?個人補\(捐\)助(?:經費)?彙總表")
MOHW = DatasetSpec(44952, "衛生福利部 對民間團體及個人補(捐)助經費彙總表", TITLE_RE)
# 勞動部就業安定基金（多元就業開發方案、職業訓練、身障就業等）：資料集裡每季一份，就是要的那種表
ESF = DatasetSpec(128781, "勞動部 就業安定基金對民間團體及個人之補(捐)助情形季報表", None, "勞動部")
# LK-30：國教署 106～110 年是另一種「執行情形明細表」（已在近 5 年外），111 年起是「截至第 N 季止…彙總表」
K12EA = DatasetSpec(48670, "教育部國民及學前教育署 對民間團體補(捐)助經費彙總表", re.compile(r"截至第\s*\d\s*季止.*彙總表"))
# 勞發署公務預算：每季一份累計表，114 年第 4 季起另有特別預算的表；受補助對象前面常黏著分署名稱。
# 舊制 dataset 45215 只到 109 年第 1 季，已在近 5 年外，不接。
WDA = DatasetSpec(
    143623, "勞動部勞動力發展署及所屬 對民間團體及個人補(捐)助經費季報表", re.compile(r"季報表"), "勞動部勞動力發展署",
    variant_re=re.compile(r"(?:公務|特別)預算|[(（][^()（）]*核定[)）]"),
    prefix_re=re.compile(r"^(?:北基宜花金馬|桃竹苗|中彰投|雲嘉南|高屏澎東)分署"),
)
# 新住民發展基金（內政部移民署）：每季兩份，只拿「個人及團體」，不拿「縣市政府」
NIDF = DatasetSpec(86171, "新住民發展基金 獎補助經費季報表", re.compile(r"個人及團體"), "新住民發展基金")
# 海洋委員會：資料集只放一份清單，113 年第 2 季起的公告頁附 ODS（更早的只有 PDF，讀不到）
OAC = DatasetSpec(139265, "海洋委員會主管預算 對民間團體及個人補(捐)助經費彙總表", None, "海洋委員會", index=True)

# ---- LK-108：再擴充的中央機關（盤點與不接的理由見 tickets/LK-108〈開發備註〉）----
# 文化部（含所屬館所）：整份 XML（108 年起約 2.1 萬筆），是「已結案核銷」的案件，金額用核定金額；
# 申請者類型「個人」的不收（「公務單位」對不到組織，自然不收）
MOC = DatasetSpec(
    24171, "文化部 獎補助已結案核銷案件", None, "文化部", whole="XML",
    columns=(("Year", "year"), ("UnitName", "agency"), ("CaseName", "purpose"), ("CaseType", "kind"),
             ("Apply", "recipient"), ("ApproveMoney", "amount"), ("ApproveDate", "approved")),
)
# 客家委員會：一份 CSV，只放今年度（每季更新，舊的會被換掉；編號不含季數，每季重抓不重複）
HAKKA = DatasetSpec(
    162625, "客家委員會 對民間團體補(捐)助經費", None, "客家委員會", whole="CSV",
    columns=(("city_name", "county"), ("Subsidized_object", "recipient"), ("item", "purpose"), ("Date", "approved"),
             ("DollarTWD", "amount")),
)
# 經濟部水利署：一份 CSV、只放今年度；有統一編號欄，統編在名冊裡就直接對（LK-108 驗收：經濟部用統編比對）
WRA = DatasetSpec(
    131904, "經濟部水利署 對民間團體辦理水利宣導活動或研討會捐助", None, "經濟部水利署", whole="CSV",
    columns=(("獎補助事項", "purpose"), ("獎補助對象類別", "kind"), ("統一編號", "ubn"), ("獎補助對象", "recipient"),
             ("獎補助對象所在直轄市或縣市名稱", "county"), ("補助金額", "amount")),
)
# ---- LK-117：地方政府（盤點與不接的理由見 tickets/LK-117〈開發備註〉）----
# 表上「主辦機關」只寫「觀光旅遊局」「環保局」：不用它，補助機關一律寫成縣市全名
_LOCAL = (("主辦機關", "host"),)
TPE_ENV = DatasetSpec(
    132929, "臺北市政府環境教育基金 對民間團體環境教育計畫補(捐)助", None, "臺北市政府環境保護局",
    columns=(("補助單位", "recipient"), ("補助計畫", "purpose"), ("補助金額", "amount")),
)
TPE_MIL = DatasetSpec(  # 一份 CSV、110 年起每年累加；實施日期只寫月日（不當核准日期）
    121409, "臺北市政府兵役局 補助民間團體經費報告", None, "臺北市政府兵役局", whole="CSV",
    columns=(("年", "year"), ("受補助民間團體名稱", "recipient"), ("活動名稱", "purpose"), ("補助金額核定額", "amount")),
)
TNN_TOUR = DatasetSpec(144629, "臺南市政府觀光旅遊局 對民間團體補(捐)助經費明細表", None, "臺南市政府觀光旅遊局", columns=_LOCAL)
TNN_ENV = DatasetSpec(120876, "臺南市政府環境保護局 對民間團體補(捐)助經費明細表", None, "臺南市政府環境保護局", columns=_LOCAL)
TAO_TOUR = DatasetSpec(161993, "桃園市政府觀光旅遊局 對民間團體補(捐)助經費明細表", None, "桃園市政府觀光旅遊局", columns=_LOCAL)

# 醫療發展基金（衛福部）：基金預算，跟 44952 的公務預算是不同的錢（111 年逐列比對 0 筆重複）；只拿「對民間團體及個人」那份
MDF = DatasetSpec(44953, "醫療發展基金 對民間團體及個人補(捐)助經費彙總表", TITLE_RE, "衛生福利部")

WHOLE_TIMEOUT = 300  # 秒：整份一張表（whole）的下載

DATASET_ID = MOHW.id
SOURCE_NAME = MOHW.name
YEAR_RE = re.compile(r"(\d{3})(?=年|第|Q\d)")
QUARTER_RE = re.compile(r"第\s*([1-4一二三四])\s*季|\d{3}Q([1-4])")
CN_QUARTER = {"一": 1, "二": 2, "三": 3, "四": 4}
WESTERN_DATE_RE = re.compile(r"((?:19|20)\d{2})[/.-]?(\d{1,2})[/.-]?(\d{1,2})")
ROC_TEXT_DATE_RE = re.compile(r"(\d{2,3})年(\d{1,2})月(\d{1,2})日")

# 表頭比對前拿掉所有括號（半形全形都有人用，也有人省略「(含累積金額)」的括號）
HEADERS = {
    "項次": "seq",
    "補捐助機關": "agency",
    "受補捐助對象所歸屬之直轄市或縣市": "county",
    "受補捐助對象": "recipient",
    "受補助對象": "recipient",
    "受補捐獎助種類": "kind",
    "補捐助事項或用途": "purpose",
    "核准日期": "approved",
    "補捐助金額含累積金額": "amount",
    "補捐助金額含累積金額_元": "amount",
    # LK-109 國營事業、LK-117 地方政府的寫法
    "補捐助金額含累積金額核定金額": "amount",
    "補捐助金額含累積金額單位：新台幣元": "amount",
    "補捐助對象": "recipient",
    "補捐助事項": "purpose",
    "累計補捐助金額元": "amount",
    "補助對象": "recipient",
    "補助事項或用途": "purpose",
    "累計撥付金額": "amount",
    "累計撥付金額千元": "amount",
    "主辦機關": "agency",
}
FORMAT_RANK = {"CSV": 2, "ODS": 1, "PAGE": 0}  # 同一季有幾種格式時用哪個（PAGE＝要再進公告頁拿附件）
ATTACHMENT_RE = re.compile(r'href="([^"]*filedownload\?file=[^"]+?\.(ods|csv)[^"]*)"', re.I)

PAREN_TAIL_RE = re.compile(r"\([^()]*\)$")
ATTACHED_RE = re.compile(r"^(.+?(?:基金會|協會|法人|教會|醫院|學會|總會|聯合會|促進會|服務會|慈善會|教區|中會))(附設|附屬|所屬)(.+)$")
# 「長庚醫療財團法人林口長庚紀念醫院」：院區、學校沒有自己的組織，歸上層的「長庚醫療財團法人」（LK-63）。
# 前面一定要有名字（Ｘ）：「醫療財團法人辜公亮基金會…」開頭就是法人類別，不往上歸。
PARENT_RE = re.compile(r"^(.+?(?:醫療|學校|宗教)(?:財團|社團)法人)(.+)$")
# 組織名稱開頭的法人類別（LK-58）：公告常把「財團法人誠致教育基金會」寫成「誠致教育基金會」
LEGAL_PREFIX_RE = re.compile(r"^(?:醫療|學校|宗教|社會福利)?(?:財團|社團)法人")
QUOTES = "「」『』\"“”'‘’"


@dataclass(frozen=True)
class GrantFile:
    year: int      # 民國年度
    quarter: int   # 截至第幾季
    fmt: str       # CSV｜ODS｜PAGE
    url: str
    dataset: int = DATASET_ID
    variant: str = ""


def pick_files(distributions: Iterable[dict], since_roc: int | None = None, spec: DatasetSpec = MOHW) -> list[GrantFile]:
    """資料集的檔案清單 → 每年度（有 variant_re 時每年度每一份）季數最大的那份累計表（新年度在前）。"""
    best: dict[tuple[int, str], GrantFile] = {}
    for d in distributions:
        title = d.get("resourceDescription") or ""
        fmt = (d.get("resourceFormat") or "").upper()
        url = d.get("resourceDownloadUrl") or ""
        y = YEAR_RE.search(title)
        if spec.title_re is not None and not spec.title_re.search(title):
            continue
        if not (y and url and fmt in FORMAT_RANK):
            continue
        q = QUARTER_RE.search(title)
        quarter = q.group(1) or q.group(2) if q else "4"
        variant = "".join(spec.variant_re.findall(title)) if spec.variant_re else ""
        f = GrantFile(int(y.group(1)), CN_QUARTER.get(quarter) or int(quarter), fmt, url, spec.id, variant)
        if since_roc is not None and f.year < since_roc:
            continue
        # 同一年同一季兩種格式都有時用 CSV（解析快）
        key = (f.year, f.variant)
        cur = best.get(key)
        if cur is None or (f.quarter, FORMAT_RANK[f.fmt]) > (cur.quarter, FORMAT_RANK[cur.fmt]):
            best[key] = f
    return [best[k] for k in sorted(best, key=lambda k: (-k[0], k[1]))]


def index_distributions(table: Iterable[list[str]]) -> Iterator[dict]:
    """清單 CSV（名稱、連結、說明、期間…）→ 跟 data.gov.tw 檔案清單同樣的形狀，給 pick_files 挑。
    連結是 PDF 的讀不到（標成 PDF，pick_files 會略過）；是公告頁的標成 PAGE，抓的時候再找附件。"""
    index: dict[str, int] | None = None
    for cells in table:
        if index is None:
            found = {_clean(c): i for i, c in enumerate(cells)}
            if {"名稱", "連結"} <= set(found):
                index = found
            continue

        def get(key: str) -> str:
            i = index.get(key)
            return (cells[i] or "").strip() if i is not None and i < len(cells) else ""

        url = get("連結")
        if not url:
            continue
        target = url.lower()
        if ".ods" in target:
            fmt = "ODS"
        elif ".csv" in target:
            fmt = "CSV"
        elif ".pdf" in target:
            fmt = "PDF"
        else:
            fmt = "PAGE"
        yield {"resourceDescription": f"{get('期間')} {get('名稱')}", "resourceFormat": fmt, "resourceDownloadUrl": url}


def page_attachment(html: str, page_url: str) -> tuple[str, str] | None:
    """公告頁 → 附件的（網址, 格式）；有 ODS 用 ODS，沒有再找 CSV，都沒有（只有 PDF）回 None。"""
    found = {ext.upper(): href.replace("&amp;", "&") for href, ext in ATTACHMENT_RE.findall(html)}
    for fmt in ("ODS", "CSV"):
        if fmt in found:
            return urljoin(page_url, found[fmt]), fmt
    return None


def _clean(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _header(text: str) -> str:
    return re.sub(r"[()（）\[\]［］【】]", "", _clean(text))


def _date(text: str):
    """「1140528」「114/05/28」「114年05月28日」「114.05.28」都認；西元的「2026/06/15」「20250402」也認（文化部、水利署）。"""
    m = ROC_TEXT_DATE_RE.fullmatch(text)
    if m:
        return roc_date(f"{m.group(1)}/{m.group(2)}/{m.group(3)}")
    m = WESTERN_DATE_RE.fullmatch(text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return roc_date(text.replace(".", "/"))


def _roc_year(text: str) -> int | None:
    """「115」「115年」「2026」→ 民國年。"""
    m = re.search(r"\d{3,4}", text or "")
    if not m:
        return None
    y = int(m.group(0))
    return y - 1911 if y > 1911 else y


def rows_from_table(table: Iterable[list[str]], columns: Iterable[tuple[str, str]] = ()) -> Iterator[dict]:
    """表格的列 → 每筆補助（表頭依欄名找；總計、合計、註解列跳過）。columns：這個資料集自己的欄名寫法（優先於通用的）。
    金額欄名寫「千元」、或「單位」欄寫「千元」的，金額換成元。"""
    headers = {**HEADERS, **{_header(k): v for k, v in columns}}
    index: dict[str, int] | None = None
    thousand = False
    for cells in table:
        if index is None:
            found: dict[str, int] = {}
            for i, c in enumerate(cells):
                key = headers.get(_header(c))
                if key and key not in found:  # 同一個欄位對到兩欄時用左邊先列的；要別欄就用 columns 指定
                    found[key] = i
            if {"recipient", "amount"} <= set(found):
                index = found
                thousand = "千元" in cells[found["amount"]]
            continue
        if not cells:
            continue
        # 有「項次」欄的表：項次不是數字的是總計、合計、註解列
        seq = index.get("seq")
        if seq is not None and not (cells[seq] if seq < len(cells) else "").strip().isdigit():
            continue

        def get(key: str) -> str:
            i = index.get(key)
            return (cells[i] or "").strip() if i is not None and i < len(cells) else ""

        recipient = get("recipient")
        amount = money(get("amount").split(".")[0])
        if not recipient or amount is None:
            continue
        if thousand or "千元" in get("unit"):
            amount *= 1000
        # 有「受補(捐)助種類」欄的表（勞發署、文化部）：寫「個人」的列不收（LK-30 條件確認、LK-108）
        if "個人" in get("kind"):
            continue
        dates = [d for d in (_date(x) for x in re.split(r"[\s、,]+", get("approved")) if x) if d]
        extra = {}
        if (ubn := re.sub(r"\D", "", get("ubn"))) and len(ubn) == 8:
            extra["ubn"] = ubn
        if (year := _roc_year(get("year"))) is not None:
            extra["year"] = year
        if (month := get("month")).isdigit() and 1 <= int(month) <= 12:  # 只有年月、沒有日期的表（LK-109 中油）
            extra["month"] = int(month)
        yield {
            "agency": get("agency"),
            "county": get("county"),
            "recipient": " ".join(recipient.split()),
            "purpose": " ".join(get("purpose").split()),
            "approved_on": min(dates) if dates else None,
            "approved_dates": [d.isoformat() for d in sorted(dates)],
            "amount": amount,
            **extra,
        }


def csv_table(data: bytes) -> Iterator[list[str]]:
    # 大多是 UTF-8，勞動部有幾季是 Big5
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp950", errors="replace")
    yield from csv.reader(io.StringIO(text))


def xml_table(data: bytes) -> Iterator[list[str]]:
    """「<Case><Year>…</Year><Apply>…</Apply>…</Case>」這種一筆一個元素的 XML（文化部）→ 表格：
    第一列是欄名（第一筆的子元素名稱），之後每筆一列。"""
    header: list[str] | None = None
    for _event, elem in iterparse(io.BytesIO(data), events=("end",)):
        children = list(elem)
        if not children or any(len(c) for c in children):
            continue  # 只看「子元素都是葉子」的那一層（一筆資料）
        if header is None:
            header = [c.tag for c in children]
            yield header
        values = {c.tag: (c.text or "").strip() for c in children}
        yield [values.get(k, "") for k in header]
        elem.clear()


def ods_table(data: bytes) -> Iterator[list[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf, zf.open("content.xml") as fh:
        for _event, elem in iterparse(fh, events=("end",)):
            if elem.tag != _ROW:
                continue
            cells = _cells(elem)
            elem.clear()
            yield cells


def normalize(name: str) -> str:
    # 「巿」（U+5DFF）常被打成「市」：一個字換一個字，長度不變（附設單位名稱要從原文切）
    return _clean(name).replace("臺", "台").replace("巿", "市").replace("（", "(").replace("）", ")")


def _fold(name: str) -> str:
    """相容字元與全形英數字換成一般字（「財團法⼈」的 U+2F08、「３Ｄ」）。一個字換一個字，
    換完變好幾個字的（「㈱」）不換，長度才不變（附設單位名稱要從原文切）。只給比對用，不改存下來的名稱。"""
    out = []
    for ch in name:
        folded = unicodedata.normalize("NFKC", ch)
        out.append(folded if len(folded) == 1 else ch)
    return "".join(out)


def _key(name: str) -> str:
    return normalize(_fold(name))


class OrgMatcher:
    """名稱 → 統編。只認「正規化後完全相同、而且只有一個組織叫這個名字」；
    「X附設Y」「X(台中分事務所)」歸給上層的 X（同樣要完全相同且唯一）。不做模糊比對。
    LK-63：「Ｘ醫療財團法人Ｙ醫院」整個名稱對不到時歸上層的「Ｘ醫療財團法人」（學校、宗教財團法人、醫療社團法人同）。

    loose_prefix=True（只給企業捐贈用，LK-58）：受贈名稱沒寫法人類別（「誠致教育基金會」）時，
    再拿「去掉開頭法人類別後」的名稱比一次，一樣要唯一（財團法人X 跟 社團法人X 都有就不認）。
    名稱自己寫了法人類別的照舊要完全相同——寫「社團法人X」不會對到「財團法人X」。"""

    def __init__(self, orgs: Iterable[tuple[str, str]], loose_prefix: bool = False):
        by_name: dict[str, set[str]] = defaultdict(set)
        by_bare: dict[str, set[str]] = defaultdict(set)
        for ubn, name in orgs:
            if ubn and name:
                key = _key(name)
                by_name[key].add(ubn)
                if loose_prefix:
                    by_bare[LEGAL_PREFIX_RE.sub("", key)].add(ubn)
        self._by_name = by_name
        self._by_bare = by_bare
        self.ubns = {ubn for ubns in by_name.values() for ubn in ubns}
        self.loose_prefix = loose_prefix

    def _unique(self, name: str) -> str | None:
        ubns = self._by_name.get(name)
        if not ubns and self.loose_prefix and not LEGAL_PREFIX_RE.match(name):
            ubns = self._by_bare.get(name)
        return next(iter(ubns)) if ubns and len(ubns) == 1 else None

    def match(self, recipient: str, ubn: str = "") -> tuple[str, str] | None:
        """回傳（統編, 附設單位名稱；直接對到時是空字串）；對不到回 None。
        表上有統編（LK-108 水利署）而且統編在名冊裡：直接用統編，不看名稱。"""
        if ubn and ubn in self.ubns:
            return ubn, ""
        recipient = _clean(recipient).strip(QUOTES)  # 「財團法人台聚教育基金會」整個加了引號
        name = _key(recipient)
        if ubn := self._unique(name):
            return ubn, ""
        trimmed = PAREN_TAIL_RE.sub("", name)
        if trimmed != name and (ubn := self._unique(trimmed)):
            return ubn, ""
        m = ATTACHED_RE.match(trimmed)
        if m and (ubn := self._unique(m.group(1))):
            # 正規化只換字不改長度：附設單位名稱從原文切，保留「臺」與全形括號
            return ubn, recipient[m.start(3):m.end(3)]
        m = PARENT_RE.match(trimmed)
        if m and (ubn := self._unique(m.group(1))):
            return ubn, recipient[m.start(2):m.end(2)]
        return None


def grant_id(year: int, row: dict, seq: int = 1) -> str:
    """同一案件跨季累計金額會變，編號不能含金額：年度＋機關＋對象＋事項＋最早核准日；
    同一份表裡這幾項全同的（例：分兩次核定、分列兩行）加流水號，不互相蓋掉。"""
    key = "|".join([str(year), row["agency"], normalize(row["recipient"]), row["purpose"],
                    row["approved_on"].isoformat() if row["approved_on"] else ""])
    suffix = f"-{seq}" if seq > 1 else ""
    return f"{year}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:16]}{suffix}"


def to_items(f: GrantFile, rows: Iterable[dict], matcher: OrgMatcher, agency: str = "",
             prefix_re: re.Pattern | None = None) -> Iterator[Item]:
    seen: dict[str, int] = defaultdict(int)
    for row in rows:
        if not row["agency"] and agency:
            row = {**row, "agency": agency}
        if prefix_re is not None and (m := prefix_re.match(row["recipient"])):
            row = {**row, "recipient": row["recipient"][m.end():].strip(), "agency": m.group(0)}
        hit = matcher.match(row["recipient"], row.get("ubn", ""))
        if hit is None:
            continue
        ubn, facility = hit
        year = row.get("year") or f.year
        base = grant_id(year, row)
        seen[base] += 1
        yield Item(
            kind="grant",
            ubn=ubn,
            external_id=grant_id(year, row, seen[base]),
            source_url=DATASET_PAGE.format(id=f.dataset),
            data={**{k: v for k, v in row.items() if k != "ubn"}, "year": year, "quarter": f.quarter, "facility": facility},
        )


def looks_like_html(data: bytes) -> bool:
    """下載回來的不是表格，是網頁（機器人驗證、錯誤頁）：不讀、不繞過（LK-109 臺灣銀行）。"""
    head = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"<!doctype", b"<html", b"<head", b"<body", b"<script"))


def _table(data: bytes, fmt: str) -> Iterator[list[str]]:
    if fmt == "XML":
        return xml_table(data)
    return csv_table(data) if fmt == "CSV" else ods_table(data)


def dataset_tables(client: PoliteClient, spec: DatasetSpec, since_roc: int | None = None,
                   skipped: list[str] | None = None) -> Iterator[tuple[GrantFile, Iterator[dict]]]:
    """資料集 →（哪份檔, 那份檔的列）。每季累計表：近 5 年每年取最新一份；整份一張表（whole）：每列自帶年度，
    年度看「年度」欄、沒有就看核准日期，近 5 年外的列不回傳。抓回來不是表格（網頁）的檔略過，原因記進 skipped。"""
    meta = client.get(DATASET_API.format(id=spec.id)).json()["result"]
    distributions = meta.get("distribution", [])
    if spec.whole:
        found = [d for d in distributions if (d.get("resourceFormat") or "").upper() == spec.whole]
        if not found:
            if skipped is not None:
                skipped.append(f"資料集 {spec.id} 沒有 {spec.whole} 檔")
            return
        url = found[0]["resourceDownloadUrl"]
        data = client.get(url, timeout=WHOLE_TIMEOUT).content  # 文化部整份約 20MB、主機慢，30 秒會逾時
        if looks_like_html(data):
            if skipped is not None:
                skipped.append(f"資料集 {spec.id} 下載到的是網頁不是表格")
            return
        f = GrantFile(0, 4, spec.whole, url, spec.id)

        def whole_rows() -> Iterator[dict]:
            for row in rows_from_table(_table(data, spec.whole), spec.columns):
                year = row.get("year") or (row["approved_on"].year - 1911 if row["approved_on"] else None)
                if year is None or (since_roc is not None and year < since_roc):
                    continue
                yield {**row, "year": year}
        yield f, whole_rows()
        return
    if spec.index:
        lists = [d for d in distributions if (d.get("resourceFormat") or "").upper() == "CSV"]
        distributions = [d for lst in lists
                         for d in index_distributions(csv_table(client.get(lst["resourceDownloadUrl"]).content))]
    for f in pick_files(distributions, since_roc, spec):
        url, fmt = f.url, f.fmt
        if fmt == "PAGE":
            found_page = page_attachment(client.get(url).text, url)
            if found_page is None:
                continue
            url, fmt = found_page
        data = client.get(url).content
        if looks_like_html(data):
            if skipped is not None:
                skipped.append(f"{f.year} 年第 {f.quarter} 季的檔下載到的是網頁不是表格")
            continue
        yield f, rows_from_table(_table(data, fmt), spec.columns)


def fetch(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
          orgs: Iterable[tuple[str, str]] = (), spec: DatasetSpec = MOHW) -> Iterator[Item]:
    """近 5 年每年最新一份累計表，對到組織的補助一筆一個 Item。limit 算的是 Item 數。"""
    matcher = OrgMatcher(orgs)
    count = 0
    for f, rows in dataset_tables(client, spec, since_roc):
        for item in to_items(f, rows, matcher, spec.agency, spec.prefix_re):
            if limit is not None and count >= limit:
                return
            count += 1
            yield item


def fetch_mohw(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
               orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    return fetch(client, limit, since_roc, orgs, MOHW)


def fetch_esf(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
              orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    return fetch(client, limit, since_roc, orgs, ESF)


def fetcher(spec: DatasetSpec):
    """給來源登記表用：綁好 spec 的 fetch（LK-30 起新部會用這個，不再一個部會寫一個函式）。"""
    def run(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
            orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
        return fetch(client, limit, since_roc, orgs, spec)
    return run


# ---- LK-117：衛福部公益彩券回饋金申請補助核定表（PDF）----
# 衛福部網站沒有固定的清單頁可以跟（搜尋只找得到單檔下載點），每年核定後把那年的檔加一行。
LOTTERY_NAME = "公益彩券回饋金（衛福部核定）"
LOTTERY_AGENCY = "衛生福利部（公益彩券回饋金）"
LOTTERY_FILES: tuple[tuple[int, str], ...] = (
    (115, "https://www.mohw.gov.tw/dl-98463-2997b167-5d5f-4ac1-afc1-c807fee0b4dc.html"),  # (全國性)115年公彩核定表.pdf
)
LOTTERY_PAGE = LOTTERY_FILES[-1][1]
LOTTERY_HEADERS = ("序號", "地區別", "計畫名稱", "年度", "申請需求", "核定經常", "核定資本", "合")
PLAN_CODE_RE = re.compile(r"\d{4}[A-Z]\d{4}[0-9A-Z]")


def lottery_rows(pdf: bytes, year: int) -> list[dict]:
    """核定表（Excel 轉的 PDF，橫式）→ 每個計畫一筆：{agency, county, recipient, purpose, approved_on, amount, plan}。
    一格的字常跨好幾列（申請單位、計畫名稱太長就折行，跟序號不在同一列），所以先找每一筆的序號列，
    再把其他列的字依高度歸給最近的序號列，依表頭的位置分欄。核定經常＋核定資本是 0 的（沒通過）不收。"""
    from .annual_donors import pdf_page_lines

    def header(lines) -> tuple[dict[str, float], float | None]:
        head: dict[str, float] = {}
        head_y = None
        for y, line in lines:
            for x0, _x1, t in line:
                for key in LOTTERY_HEADERS:
                    if t.startswith(key) and key not in head:
                        head[key] = x0
                        head_y = y if head_y is None else min(head_y, y)
        return head, head_y

    # 先讀一次找表頭位置（每頁一樣），再用欄的分界重讀：申請單位與計畫名稱都折行時兩欄的字會靠在一起
    first, _ = header((y, line) for _p, y, line in pdf_page_lines(pdf))
    if len(first) < len(LOTTERY_HEADERS):
        return []
    cols = (  # （欄位, 左緣下限, 左緣上限）
        ("county", first["地區別"] - 15, first["地區別"] + 20),
        ("name", first["地區別"] + 25, first["計畫名稱"] - 37),
        ("purpose", first["計畫名稱"] - 37, first["年度"] - 10),
        ("year", first["年度"] - 10, first["申請需求"] - 15),
        ("regular", first["核定經常"] - 15, first["核定資本"]),
        ("capital", first["核定資本"], first["合"] - 5),
    )
    pages: dict[int, list[tuple[float, list[tuple[float, float, str]]]]] = defaultdict(list)
    for page, y, line in pdf_page_lines(pdf, breaks=[hi for _k, _lo, hi in cols]):
        pages[page].append((y, line))
    out: list[dict] = []
    for lines in pages.values():
        head, head_y = header(lines)
        if len(head) < len(LOTTERY_HEADERS) or head_y is None:
            continue
        body = [(y, line) for y, line in lines if y < head_y - 2]
        anchors = [y for y, line in body if line and line[0][0] < head["地區別"] - 25 and line[0][2].strip().isdigit()]
        if not anchors:
            continue
        cells: dict[float, dict[str, list[tuple[float, str]]]] = {a: defaultdict(list) for a in anchors}
        for y, line in body:
            anchor = min(anchors, key=lambda a: abs(a - y))
            for x0, _x1, t in line:
                for key, lo, hi in cols:
                    if lo <= x0 < hi:
                        cells[anchor][key].append((y, t))
                        break

        def text(parts, sep=""):
            return sep.join(t for _y, t in sorted(parts, key=lambda v: -v[0]))

        for a in anchors:
            c = cells[a]
            raw = text(c["name"])
            recipient = PLAN_CODE_RE.sub("", raw).strip()
            # 跨年度計畫：同一格分成每年一列（115、116 各一個計畫編號與金額），只取這份表那一年的那一列
            years = [(y, t.strip()) for y, t in c["year"] if t.strip().isdigit()]
            amounts = {"regular": c["regular"], "capital": c["capital"]}
            if len(years) > 1:
                target = [y for y, t in years if t == str(year)]
                if not target:
                    continue

                def same_row(y, ty=target[0]):
                    return min(years, key=lambda v: abs(v[0] - y))[0] == ty
                amounts = {k: [(y, t) for y, t in v if same_row(y)] for k, v in amounts.items()}
            amount = (money(text(amounts["regular"])) or 0) + (money(text(amounts["capital"])) or 0)
            if not recipient or not amount:
                continue
            codes = PLAN_CODE_RE.findall(raw)
            plan = next((x for x in codes if x.startswith(str(year))), codes[0] if codes else "")
            out.append({
                "agency": LOTTERY_AGENCY, "county": text(c["county"])[:20], "recipient": recipient,
                "purpose": text(c["purpose"]), "approved_on": None, "approved_dates": [], "amount": amount,
                "plan": plan,
            })
    return out


def fetch_lottery(client: PoliteClient, limit: int | None = None, since_roc: int | None = None,
                  orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    """近 5 年每年一份核定表；對到組織的一筆一個 Item（同一計畫編號＝同一筆）。limit 算的是 Item 數。"""
    matcher = OrgMatcher(orgs)
    count = 0
    for year, url in LOTTERY_FILES:
        if since_roc is not None and year < since_roc:
            continue
        data = client.get(url, timeout=WHOLE_TIMEOUT).content
        if looks_like_html(data):
            continue
        for row in lottery_rows(data, year):
            hit = matcher.match(row["recipient"])
            if hit is None:
                continue
            if limit is not None and count >= limit:
                return
            count += 1
            key = row["plan"] or hashlib.sha1(f"{row['recipient']}|{row['purpose']}".encode("utf-8")).hexdigest()[:12]
            yield Item(kind="grant", ubn=hit[0], external_id=f"{year}-lottery-{key}", source_url=url,
                       data={**row, "year": year, "quarter": 4, "facility": hit[1]})
