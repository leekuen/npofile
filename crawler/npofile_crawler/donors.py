"""捐贈人清冊：解析公益勸募系統的 ODS 檔、把捐款人名稱分成企業／團體／個人／匿名。

隱私：個人只保留「同一活動累計達門檻」者的姓名，其餘只回傳人數與金額，不往下游傳姓名。
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from xml.etree.ElementTree import iterparse

from .items import money, roc_date

COMPANY, GROUP, INDIVIDUAL, ANONYMOUS = "company", "group", "individual", "anonymous"

# 匿名，以及金流平台／通路把很多筆小額捐款併成一筆的名稱（不是那家平台自己捐的）
ANON_RE = re.compile(
    r"不公開|匿名|有心人|善心人|無名氏|愛心人士|^MOMO$|LINE ?PAY|街口|超商|便利商店|門市捐款|發票捐贈", re.IGNORECASE
)
COMPANY_RE = re.compile(r"公司|企業社|商行|商號|工作室|銀行|實業|事務所|診所|藥局|有限|股份|保險|證券|行號")
GROUP_RE = re.compile(
    r"基金會|協會|學會|公會|扶輪社|獅子會|同濟會|青商會|教會|寺|宮|廟|禪|佛堂|功德會|學校|國小|國中|高中|高工|高商|大學|幼兒園|"
    r"社區發展|里辦公處|聯誼會|校友會|合作社|農會|漁會|醫院|小學|中學|實驗教育|"
    r"總會|展望會|促進會|聯合會|"  # 「高雄市慈善團體聯合總會」「台灣世界展望會」「藥學生聯合會」（LK-111）
    r"財團法人|社團法人"  # 名稱寫明是法人，後面是研究院、中心、修會都算（LK-339）
)
COMPANY_EN_RE = re.compile(
    r"\b(plc|inc|ltd|llc|corp|corporation|company|co\.|holdings|limited|gmbh|bank|bhd|pte)\b", re.IGNORECASE
)
GROUP_EN_RE = re.compile(
    r"\b(foundation|association|church|society|club|trust|funds?|ministry|ministries|temple|school|university|"
    r"college|rotary|lions|world vision)\b",
    re.IGNORECASE,
)
# 政府機關與宗教場所：名稱結尾判斷（「外交部」「台北真理堂」）
GROUP_SUFFIX_RE = re.compile(r"(部|署|局|政府|公所|議會|法院|委員會|辦公室|堂|宮|寺|廟|教會)$")
# 三個字的人名剛好帶到「禪」「堂」結尾，或姓「宮」（翁靜禪、莊銘堂、宮全喜，LK-133）：常見姓氏開頭才算人名；
# 「慈惠堂」「碧雲堂」這類不是姓氏開頭的照舊算宗教團體
COMMON_SURNAMES = (
    "陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高潘簡朱鍾游彭詹胡施沈余盧梁趙顏柯翁魏孫戴范方宋鄧杜傅"
    "侯曹薛丁卓阮馬董温唐藍石蔣古紀姚連馮歐程湯黎田康姜白汪鄒尤巫鐘涂龔嚴韓袁金童陸夏柳邵錢伍倪溫于譚駱熊任甘秦顧毛章史"
    "官萬俞雷粘饒張闕凃崔尹孔辛武辜陶段龍韋葛池孟褚殷麥賀賈莫文管關向包丘梅華利裴樊房全佘左花鄞宮"
)
PERSON_LIKE_TEMPLE_RE = re.compile(rf"^(?:[{COMMON_SURNAMES}][一-鿿](?:禪|堂)|宮[一-鿿]{{2}})$")
# 「王小明(同001772220)」「李素菁 (同 001179057)」：清冊的內部附註，分類前去掉
NOTE_RE = re.compile(r"[（(]\s*同\s*\d+\s*[)）]")
# 看不見的字元（零寬空白、方向控制、軟連字號…）：畫面上看不出來，卻會讓同一家變成兩家（LK-16）
INVISIBLE_RE = re.compile("[­᠎​-‏‪-‮⁠-⁯﻿]")
# 名稱後面附的統編：「米〇國際股份有限公司 統一編號：16230598」「青域設計有限公司 統編：54362423」
UBN_NOTE_RE = re.compile(r"\s*[(]?\s*(?:統一編號|統編)\s*[:]?\s*\d{8}\s*[)]?\s*$")
TRAILING_PUNCT_RE = re.compile(r"[\s。.,，、;；]+$")
SHARE_RE = re.compile(r"\(股\)(?:公司)?")
# 名稱被遮住（LK-322）。長得像 O、X 的字先換成同一個：俄文 U+041E／U+043E、希臘文 U+039F／U+03BF、乘號
MASK_LOOKALIKE = str.maketrans("\u041e\u043e\u039f\u03bf×✕", "OoOoXX")
# 名稱後面附的統編不算名稱：有清冊把每一格正中間的字換成 O，落在空白或統編上時公司名稱其實完整
# （「某某有限公司O 12345678」）。至少要有一個數字，「社OOOOOOOO」才不會被當成統編
MASK_UBN_TAIL_RE = re.compile(r"(?<=[司社室所行會局])(?=\D*\d)O? *(?:[統O][編O])?:? *[\dO]{8,9}$")
CN_DIGITS = "一二三四五六七八九十"
MASKED_RE = re.compile(
    r"[○〇◯●◎□]"
    r"|(?<![0-9])\*|\*(?![0-9])"  # 夾在兩個數字中間的是乘號：「4*4車隊」「58*32.005匯率」（LK-332）
    r"|(?<![A-Za-z0-9])(?:[Oo]{2,}|[Xx]{2,})(?![A-Za-z0-9])"  # 連續兩個以上；單獨一個 X 是兩家聯名，不算
    r"|(?<![A-Za-z0-9])(?<![A-Za-z][.&'-])[Oo][一-鿿]"  # 單獨一個 O 緊貼中文字；「A&O音響」不算
    r"|[一-鿿][Oo](?![A-Za-z0-9]|[.&'-][A-Za-z])"  # 「某某O.K.商店」不算
    # 單獨一個 0 夾在中文字中間（「某0人壽」）；中文數字裡的 0（「三六0度」）、連續兩個 0（清冊多打的字）不算
    rf"|(?![{CN_DIGITS}])[一-鿿]0(?![{CN_DIGITS}])[一-鿿]"
)

# 替別人收捐款的店家（「某某藥局 募款箱零錢捐」「某某公司暨全體消費群」）：錢是客人出的（LK-325）
COLLECTED_RE = re.compile(
    r"零錢[箱捐]|(?:募款|捐款|樂捐|愛心|功德|發票)箱(?!包)"  # 只認這幾種箱子：「木箱公司」「柚子65箱」不算
    r"|顧客(?:消費)?(?:群|大德|一同)|(?:全體|[與及暨之])(?:顧客|客戶)|(?:訂購客戶|工作室客人)$"
    r"|消費(?:顧客)?群|全體消費|消費者(?:一同|捐贈)"  # 「消費合作社」是合作社自己捐的，不算
    r"|(?<!隱名)善士們?$|(?:眾等?|十方|善信|善心)大德|愛心民眾|群體大眾"  # 「隱名善士」是匿名的人
    r"|代收.{0,12}捐款"
)

# 政府機關（LK-328）：不算捐款人，站上另有「政府補助」（使用者 2026-11-28 決定）。衛福部清冊沒有先濾掉機關，
# classify() 會判成團體，戶政、地政事務所判成公司。只認寫得出層級的名稱：
# 光看「局、處、部」結尾，會連書局、藥局、俱樂部、小吃部、供銷部一起擋掉
_MINISTRIES = "外交|內政|國防|財政|教育|法務|經濟|交通|勞動|農業|文化|環境|衛生福利|數位發展"
_LOCAL_BUREAUS = (
    "民政|財政|稅務|地政|教育|社會|警察|消防|衛生|環境保護|環保|環境|工務|建設|水利|交通|農業|農政|勞工|勞動|文化觀光|文化|"
    "觀光旅遊|觀光傳播|觀光|新聞|資訊|經濟發展|經濟|產業發展|都市發展|城鄉發展|住宅發展|都市更新|捷運工程|新建工程|養護工程|"
    "青年事務|青年|體育|運動|客家事務|原住民事務|原住民行政|海洋|風景區管理|動物保護|殯葬管理|兵役|人事|主計|政風|法制|計畫|行政|秘書"
)
# 後端查資料庫也用這一條（orgs/donor_rules.agency_q）：只用 PostgreSQL、SQLite 與 Python 都認得的寫法
AGENCY_RE = re.compile(
    rf"(?:^|院|國)(?:{_MINISTRIES})部$|(?:{_MINISTRIES})部.{{1,10}}局$"  # 「外交部」「交通部某某局」
    r"|(?<!合)署$"  # 「某某署」「某某分署」；「合署」是幾家合租辦公室的商家
    r"|(?:行政|立法|司法|考試|監察)院$|總統府$"
    rf"|[縣市]政府$|(?:政府|[縣市])(?:{_LOCAL_BUREAUS})[局處]$"  # 「某某市政府水利局」「某某市教育局」
    r"|(?:警察|國稅|稅務|調查)局$"
    r"|(?:警察|消防|國稅|稅務|環境保護|環保|衛生|調查)局.{0,8}(?:分局|[大中分]隊|派出所|分駐所|稽徵所|調查[站處])$"
    r"|[縣市鄉鎮町]議會$|[鄉鎮市區]民代表會$"  # 「町」是日本的町議會
    r"|[鄉鎮市區]公所$|[村里]長?辦公[處室]$"
    r"|(?:戶政|地政)事務所$"  # 「地政士事務所」是民間的
    r"|(?:地方|高等|最高|行政|智慧財產及商業|少年及家事)法院(?:.{1,4}分院)?$"
    r"|(?:陸軍|海軍|空軍|憲兵|後備|國防部).{0,10}(?:指揮|司令)部$"
)

DEFAULT_INDIVIDUAL_THRESHOLD = 100_000


def normalize(name: str) -> str:
    """清冊上的寫法 → 顯示的名稱：去掉看不見的字元與附註、全形英數標點換成一般寫法、空白併成一個。"""
    name = unicodedata.normalize("NFKC", INVISIBLE_RE.sub("", name or ""))
    name = NOTE_RE.sub("", name)
    name = UBN_NOTE_RE.sub("", name)
    name = TRAILING_PUNCT_RE.sub("", " ".join(name.split()))
    return name


def identity_key(name: str) -> str:
    """判斷是不是同一位（只用來比對，不拿來顯示）：台當臺、不看空白、(股) 當股份有限公司、英文不分大小寫。"""
    key = normalize(name).replace("台", "臺").replace(" ", "")
    return SHARE_RE.sub("股份有限公司", key).casefold()


def is_masked(name: str) -> bool:
    """名稱是不是被遮住、認不出是誰（「華○工業有限公司」「甲OO乙股份有限公司」）。要列出捐款人的地方用這支（LK-322）。
    匯入清冊時另有各自的規則（annual_donors、relief、worldvision、corporate_gifts），那裡決定的是收不收、算不算匿名。"""
    return bool(MASKED_RE.search(MASK_UBN_TAIL_RE.sub("", normalize(name).translate(MASK_LOOKALIKE))))


def is_collected(name: str) -> bool:
    """名稱寫明是替顧客、民眾收的捐款，不是這家自己出的錢。員工、師生、信徒是自己捐的，不算（LK-325）。"""
    return bool(COLLECTED_RE.search(normalize(name)))


def is_agency(name: str) -> bool:
    """名稱是不是政府機關。好幾個單位用「、」聯名的不算（LK-328）。
    年度清冊匯入另有比較寬的 `annual_donors.is_government`，那裡決定的是收不收、會動到已經匯入的資料，兩套不要合併。"""
    n = normalize(name).replace(" ", "")
    return "、" not in n and bool(AGENCY_RE.search(n))


def classify(name: str) -> str:
    n = normalize(name)
    if not n or ANON_RE.search(n):
        return ANONYMOUS
    if COMPANY_RE.search(n) or COMPANY_EN_RE.search(n):
        return COMPANY
    if PERSON_LIKE_TEMPLE_RE.match(n):
        return INDIVIDUAL  # 「翁靜禪」「莊銘堂」「宮全喜」：姓氏開頭的三個字，是人名不是寺廟（LK-133）
    if GROUP_RE.search(n) or GROUP_EN_RE.search(n) or GROUP_SUFFIX_RE.search(n):
        return GROUP
    # 其餘（個人姓名、英文名、夫妻並列、沒寫公司的店名）一律先當個人：隱私上比較保守
    return INDIVIDUAL


@dataclass
class DonorRow:
    receipt_no: str
    donated_on: str | None
    name: str
    amount: int
    purpose: str


_NS_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_NS_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_ROW = f"{{{_NS_TABLE}}}table-row"
_CELL = f"{{{_NS_TABLE}}}table-cell"
_REPEAT = f"{{{_NS_TABLE}}}number-columns-repeated"
_P = f"{{{_NS_TEXT}}}p"

HEADERS = {
    "收據編號": "receipt_no",
    "捐贈日期": "date",
    "捐贈者名稱或姓名": "name",
    "捐贈金額": "amount",
    "捐贈用途": "purpose",
}


def _cells(row) -> list[str]:
    out: list[str] = []
    for cell in row.iter(_CELL):
        text = "\n".join("".join(p.itertext()) for p in cell.iter(_P)).strip()
        repeat = int(cell.get(_REPEAT, "1"))
        out.extend([text] * min(repeat, 50))  # 行尾常有上千個重複空格，只取前面
    return out


def parse_ods(data: bytes) -> Iterator[DonorRow]:
    """逐列串流解析，十幾萬列的清冊也不會一次載入整份 XML。"""
    with zipfile.ZipFile(BytesIO(data)) as zf, zf.open("content.xml") as fh:
        index: dict[str, int] | None = None
        for _event, elem in iterparse(fh, events=("end",)):
            if elem.tag != _ROW:
                continue
            cells = _cells(elem)
            elem.clear()
            if index is None:
                found = {HEADERS[c]: i for i, c in enumerate(cells) if c in HEADERS}
                if "name" in found and "amount" in found:
                    index = found
                continue
            def get(key: str) -> str:
                i = index.get(key)
                return cells[i] if i is not None and i < len(cells) else ""
            name = get("name")
            amount = money(get("amount"))
            if not name and amount is None:
                continue
            d = roc_date(get("date"))
            yield DonorRow(get("receipt_no"), d.isoformat() if d else None, name, amount or 0, get("purpose"))


def summarize(rows: Iterator[DonorRow], threshold: int = DEFAULT_INDIVIDUAL_THRESHOLD) -> dict:
    """把一份清冊整理成：要保留的逐筆（企業、團體、大額個人）＋摘要（小額個人、匿名只留數字）。"""
    kept: list[dict] = []
    individuals: dict[str, list[dict]] = defaultdict(list)  # 同一個人的不同寫法合起來算門檻（identity_key）
    summary = {
        "total_rows": 0,
        "total_amount": 0,
        "small_individual_count": 0,
        "small_individual_amount": 0,
        "anonymous_rows": 0,
        "anonymous_amount": 0,
        "threshold": threshold,
    }
    for r in rows:
        summary["total_rows"] += 1
        summary["total_amount"] += r.amount
        name = normalize(r.name)
        kind = classify(name)
        row = {"receipt_no": r.receipt_no, "donated_on": r.donated_on, "name": name, "kind": kind,
               "amount": r.amount, "purpose": r.purpose[:200]}
        if kind == ANONYMOUS:
            summary["anonymous_rows"] += 1
            summary["anonymous_amount"] += r.amount
        elif kind == INDIVIDUAL:
            individuals[identity_key(name)].append(row)
        else:
            kept.append(row)
    for name, rs in individuals.items():
        total = sum(x["amount"] for x in rs)
        if total >= threshold:
            kept.extend(rs)
        else:
            summary["small_individual_count"] += 1
            summary["small_individual_amount"] += total
    return {"summary": summary, "rows": kept}
