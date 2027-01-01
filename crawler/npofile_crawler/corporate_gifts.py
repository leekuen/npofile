"""企業依法公開的捐贈（LK-49）：哪家公司捐了多少給哪個組織。

1. 公開資訊觀測站重大訊息（上市＋上櫃）：董事會通過對關係人的捐贈、對非關係人的重大捐贈要發重大訊息，
   內容是固定格式「1.事實發生日 2.捐贈原由 3.捐贈金額 4.受贈對象 5.與公司關係…」。
   `ajax_t05st02` 依日期列出當天所有公司的重大訊息（含全文），逐日讀、挑出捐贈公告。
   查太快會回「查詢過於頻繁」：每次間隔幾秒，被擋就等一分鐘再試。
2. 保險業公開資訊觀測站「捐贈情形表」（`Info4-21.aspx?UID=<統編>`）：人身／財產保險業辦理資訊公開管理辦法
   第 8 條第 1 項第 16 款，每家保險公司逐筆公開對政黨、利害關係人及公益團體的捐贈（類別、受贈團體、日期、金額、備註）。
   公司清單從同一站「保險資訊公開查詢」的下拉選單讀（壽險、產險），不用自己維護網址。

受贈對象只有名稱：用組織名冊（`orgs`）對統編，規則同政府補助（名稱正規化後完全相同且唯一）。
對不到的、捐給政黨的照樣回傳（統編空白），後端放進審核清單只給管理員看，前台不出現。
金額寫成範圍或讀不出數字的，金額留空、原文放 amount_text（前台照原文顯示、不算進加總）。
捐款者只帶名稱與代號／統編，後端再對到上市櫃公司全名與統編、建成企業捐款人。
3. 國營與公股事業的補（捐）助明細（LK-109）：照政府補（捐）助的規定按季或按年在政府資料開放平臺公開，
   表的寫法跟政府補（捐）助季報幾乎一樣，讀表沿用 `grants.dataset_tables`；捐款者是那家事業（名稱與統編寫在 `SOE_SPECS`）。
   受款者是個人（或看不出是團體）的列在這裡就丟掉，不存、不進審核清單。
"""

from __future__ import annotations

import hashlib
import html
import re
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from . import grants
from .grants import OrgMatcher, normalize
from .http import PoliteClient
from .items import Item, roc_date

MOPS_SOURCE_NAME = "公開資訊觀測站重大訊息（企業捐贈）"
MOPS_URL = "https://mopsov.twse.com.tw/mops/web/ajax_t05st02"
MOPS_PAGE = "https://mops.twse.com.tw/mops/#/web/t05st02"
INS_SOURCE_NAME = "保險業公開資訊觀測站（捐贈情形表）"
INS_INDEX = "https://ins-info.ib.gov.tw/customer/announceinfo.aspx"
INS_PAGE = "https://ins-info.ib.gov.tw/customer/Info4-21.aspx?UID={uid}"

MOPS_INTERVAL = 5.0  # 秒；抽樣時 3 秒一次，31 天裡有 3 天被擋
THROTTLE_WAIT = 60.0
THROTTLE_TRIES = 3
THROTTLED_RE = re.compile(r"查詢過於頻繁|查詢過量|請稍後再查詢")


# ---- 金額 ----

_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "壹": 1, "二": 2, "貳": 2, "兩": 2, "三": 3, "參": 3, "叁": 3, "四": 4, "肆": 4,
              "五": 5, "伍": 5, "六": 6, "陸": 6, "七": 7, "柒": 7, "八": 8, "捌": 8, "九": 9, "玖": 9}
_CN_UNITS = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
_CN_BIG = {"萬": 10_000, "億": 100_000_000}
# 一段金額：阿拉伯數字（可含千分位、小數）與中文數字、單位混寫都算，例「2億7仟5佰萬」「1,250,000」「壹佰萬」
_AMOUNT_RE = re.compile(r"[0-9,.零〇一壹二貳兩三參叁四肆五伍六陸七柒八捌九玖十拾百佰千仟萬億]*[0-9零〇一壹二貳兩三參叁四肆五伍六陸七柒八捌九玖十拾百佰千仟萬億]")
# 範圍：「20-30萬」「20～30萬」「壹佰萬至貳佰萬區間」「最高 30 萬」「不超過…」「以內」「為上限」
_N = "0-9零〇一壹二貳兩三參叁四肆五伍六陸七柒八捌九玖十拾百佰千仟萬億"
_RANGE_RE = re.compile(rf"[{_N}]\s*[-－~～〜至到]\s*[{_N}]|區間|上限|以內|不超過|最高|最多|預估|約")
# 不是新台幣的：照原文顯示、不換算
_FOREIGN_RE = re.compile(r"人民幣|美元|美金|US\$|USD|日圓|日幣|港幣|歐元|RMB", re.I)


def _number(token: str) -> int | None:
    """「2億7仟5佰萬」→ 275000000；「9仟4佰萬」→ 94000000；「1,250,000」→ 1250000；「1.5億」→ 150000000。"""
    total, section, num, digits = 0.0, 0.0, 0.0, ""
    for ch in token.replace(",", "") + "|":
        if ch.isdigit() or ch == ".":
            digits += ch
            continue
        if digits:
            try:
                num = float(digits)
            except ValueError:
                return None
            digits = ""
        if ch in _CN_DIGITS:
            num = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            section += (num or 1) * _CN_UNITS[ch]
            num = 0
        elif ch in _CN_BIG:
            total += (section + num) * _CN_BIG[ch]
            section = num = 0
    value = int(round(total + section + num))
    return value or None


def parse_amount(text: str, need_yuan: bool = False) -> int | None:
    """「新台幣130萬元」→ 1300000；「新臺幣 4,870,204 元」→ 4870204；「新台幣9仟4佰萬元」→ 94000000。
    範圍、上限、約略的（「20-30萬元」「最高 30 萬」）、外幣與讀不出數字的回 None。
    need_yuan：一定要寫到「…元」或「…萬」「…億」才算（重大訊息的金額欄有時只寫年度或日期，例「依115年度預算」）。"""
    text = (text or "").translate(str.maketrans("０１２３４５６７８９，．", "0123456789,."))
    text = text.replace("新臺幣", "").replace("新台幣", "").replace("NT$", "")
    if not text or _RANGE_RE.search(text) or _FOREIGN_RE.search(text):
        return None
    for m in _AMOUNT_RE.finditer(text):
        if need_yuan and not (re.match(r"\s*元", text[m.end():]) or m.group(0)[-1] in "萬億"):
            continue
        value = _number(m.group(0))
        if value:
            return value
    return None


# ---- 共用 ----

def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip(" 　。．.;；")


def gift_id(prefix: str, *parts: str) -> str:
    return prefix + hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:20]


PARTY_RE = re.compile(r"(民主進步|國民|時代力量|民眾|親民|台灣基進|綠|社會民主|新)黨")


def is_party(name: str, category: str = "") -> bool:
    return "政黨" in (category or "") or bool(PARTY_RE.search(name or ""))


def _gift_item(matcher: OrgMatcher, *, recipient: str, external_id: str, source_url: str, data: dict) -> Item:
    party = is_party(recipient, data.get("category", ""))
    hit = None if party else matcher.match(recipient)
    return Item(
        "gift", hit[0] if hit else "",
        {"recipient": recipient[:300], "party": party, **data},
        source_url=source_url, external_id=external_id,
    )


# ---- 公開資訊觀測站重大訊息 ----

_FORM_RE = re.compile(r"<form\b[^>]*>(.*?)</form>", re.S | re.I)
_HIDDEN_RE = re.compile(r"<input type='hidden' name='(h\d+)' value='([^']*)'", re.S)
_TYPEK_RE = re.compile(r'TYPEK\.value="(\w+)"')
_FIELD_RE = re.compile(r"(?:^|\n)\s*\d+\s*[.．、]\s*([^:：\n]{2,20})[:：]\s*(.*?)(?=\n\s*\d+\s*[.．、]\s*[^:：\n]{2,20}[:：]|\Z)", re.S)
# 母公司代子公司發的公告（LK-357）。主旨每 30 字左右會硬換行，比對前先拿掉中文旁邊的空白。
# 1.「代子公司〇〇公告」「代重要子公司〇〇董事會通過…」「代本公司之子公司〇〇公告其董事會…」「代本公司重要子公司〇〇公告…」
_SUB_NAMED_RE = re.compile(r"代(?:本公司)?之?(?:重要)?之?子公司(.+?)(?:補?公告|(?:經)?董事會|捐贈)")
# 2. 沒寫「子公司」的：「〇〇金控代〇〇銀行公告」「本公司代〇〇公司公告」。「代」前面要是公司（「新代科技」的代不算），
#    後面不能是代理、代表、代收這些詞；名稱要長得像公司（_COMPANY_END_RE）
_SUB_PARENT_RE = re.compile(r"^(?:本公司|[^代]{1,15}?(?:金控|控股|投控|公司))代(?![理表收付墊辦銷售工號為替母])(.+?)(?:補?公告|(?:經)?董事會|捐贈)")
_COMPANY_END_RE = re.compile(r"(?:公司|合夥|銀行|人壽|產險|證券|票券|投信|投顧|期貨|保代|保經|創投|租賃)$")
_ALIAS_NOTE_RE = re.compile(r"[(（]\s*(?:以下|下稱|簡稱)[^)）]*[)）]")
# 兩家以上一起寫的（「永豐銀行與永豐金證券」）：看不出各捐多少，不拆
_SEVERAL_RE = re.compile(r"[、]|(?:公司|銀行|人壽|產險|證券|票券|投信)[及與和暨]")
_CJK_SPACE_RE = re.compile(r"(?<=[^\x00-\x7f])\s+|\s+(?=[^\x00-\x7f])")


def subsidiary_name(subject: str) -> str:
    """公告主旨 → 實際捐款的子公司名稱；不是代子公司發的、或看不出是哪一家的回空字串（照舊算在發公告的公司）。"""
    text = _ALIAS_NOTE_RE.sub("", _CJK_SPACE_RE.sub("", _clean(subject)))
    m = _SUB_NAMED_RE.search(text)
    if m is None:
        m = _SUB_PARENT_RE.search(text)
        if m is not None and not _COMPANY_END_RE.search(m.group(1).strip("「」『』 ")):
            m = None
    if m is None:
        return ""
    name = _clean(m.group(1)).strip("「」『』 ")
    return "" if not name or name.startswith("公告") or _SEVERAL_RE.search(name) else name


def detail_fields(text: str) -> dict[str, str]:
    """「1.事實發生日:114/11/20\n2.捐贈原由:…」→ {"事實發生日": "114/11/20", "捐贈原由": "…"}。"""
    out: dict[str, str] = {}
    for m in _FIELD_RE.finditer(html.unescape(text or "").replace("\r", "")):
        out.setdefault(re.sub(r"\s+", "", m.group(1)), m.group(2).strip())
    return out


def parse_mops_day(page: str) -> tuple[int, list[dict]]:
    """一天的重大訊息頁 →（公告總數, 捐贈公告）。每則公告是一個表單，隱藏欄位依序是
    公司簡稱、代號、發言日期、時間、主旨、序號、條款、事實發生日、說明。"""
    total = 0
    gifts: list[dict] = []
    for form in _FORM_RE.findall(page):
        values = [html.unescape(v) for _, v in _HIDDEN_RE.findall(form)]
        if len(values) < 9:
            continue
        total += 1
        short, code, spoke, _, subject, _, clause, _, detail = values[-9:]
        fields = detail_fields(detail)
        if not (fields.get("捐贈金額") is not None and fields.get("受贈對象") is not None):
            continue
        m = _TYPEK_RE.search(form)
        gifts.append({
            "company_code": code.strip(), "company_short": short.strip(), "market": m.group(1) if m else "",
            "subsidiary": subsidiary_name(subject),
            "subject": _clean(subject), "spoke_on": spoke.strip(), "clause": clause.strip(),
            "fact_on": fields.get("事實發生日", ""), "purpose": _clean(fields.get("捐贈原由", "")),
            "amount_text": _clean(fields.get("捐贈金額", "")), "recipient": _clean(fields.get("受贈對象", "")),
            "relation": _clean(fields.get("與公司關係", "")),
        })
    return total, gifts


def _western(spoke: str) -> date | None:
    try:
        return date(int(spoke[:4]), int(spoke[4:6]), int(spoke[6:8]))
    except (ValueError, IndexError):
        return None


def mops_items(gifts: Iterable[dict], matcher: OrgMatcher, day: date) -> Iterator[Item]:
    for g in gifts:
        if not g["recipient"]:
            continue
        on = roc_date(g["fact_on"]) or _western(g["spoke_on"]) or day
        amount = parse_amount(g["amount_text"], need_yuan=True)
        donor = g["subsidiary"] or g["company_short"].rstrip("*＊ ")  # 簡稱後的 * 是外國企業的標記
        yield _gift_item(
            matcher, recipient=g["recipient"],
            # 同一則重發（更正、上市上櫃各發一次、母子公司各發）：同公司、同日、同對象、同金額只留一筆
            external_id=gift_id("m", g["company_code"], g["subsidiary"], on.isoformat(), normalize(g["recipient"]),
                                str(amount if amount is not None else g["amount_text"])),
            source_url=MOPS_PAGE,
            data={
                "donor_name": donor[:200], "company_code": g["company_code"], "company_short": g["company_short"],
                "subsidiary": g["subsidiary"], "donor_ubn": "", "donated_on": on, "amount": amount,
                "amount_text": "" if amount is not None else g["amount_text"][:100],
                "purpose": g["purpose"][:200], "relation": g["relation"][:200], "subject": g["subject"][:300],
                "category": "", "note": "",
            },
        )


def window_start(since_roc: int | None) -> date:
    return date(since_roc + 1911, 1, 1) if since_roc else date.today() - timedelta(days=5 * 365)


def fetch_mops(client: PoliteClient, limit: int | None = None, *, since_roc: int | None = None,
               orgs: Iterable[tuple[str, str]] = (), since_date: date | None = None,
               listed: list[int] | None = None, today: date | None = None,
               sleep=time.sleep) -> Iterator[Item]:
    """從今天往回逐日讀到 since_date（上次讀完的日子往前推一段；沒有就讀到近 5 年的開頭）。
    limit 算的是天數。被擋超過 THROTTLE_TRIES 次的那天略過（下一輪整段重讀時會再試）。"""
    matcher = OrgMatcher(orgs, loose_prefix=True)  # 受贈名稱常省略「財團法人」（LK-58）
    today = today or date.today()
    floor = max(since_date, window_start(since_roc)) if since_date else window_start(since_roc)
    day, days = today, 0
    while day >= floor and (limit is None or days < limit):
        roc = day.year - 1911
        form = {"encodeURIComponent": "1", "step": "1", "step00": "0", "firstin": "1", "off": "1", "TYPEK": "all",
                "year": str(roc), "month": f"{day.month:02d}", "day": f"{day.day:02d}"}
        for _ in range(THROTTLE_TRIES):
            text = client.post(MOPS_URL, data=form).text
            if not THROTTLED_RE.search(text):
                total, gifts = parse_mops_day(text)
                if listed is not None:
                    listed[0] += total
                yield from mops_items(gifts, matcher, day)
                break
            sleep(THROTTLE_WAIT)
        sleep(max(0.0, MOPS_INTERVAL - getattr(client, "min_interval", 0.0)))  # client 本身已經隔了 min_interval
        days += 1
        day -= timedelta(days=1)


# ---- 保險業捐贈情形表 ----

_OPTION_RE = re.compile(r'<option[^>]*value="(\d{8})"[^>]*>(.*?)</option>', re.S)
_ASPNET_RE = re.compile(r'<input type="hidden" name="(__[A-Z]+)" id="[^"]*" value="([^"]*)"')
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL_RE = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")


def insurers(client: PoliteClient) -> list[tuple[str, str]]:
    """（統編, 公司名稱）：保險資訊公開查詢的公司下拉選單，壽險＋產險。"""
    page = client.get(INS_INDEX).text
    out: dict[str, str] = {}
    for kind in ("1", "2"):  # 1 壽險、2 產險
        form = {k: html.unescape(v) for k, v in _ASPNET_RE.findall(page)}
        form.update({"__EVENTTARGET": "ctl00$MainContent$ddlComapnyType", "ctl00$MainContent$ddlComapnyType": kind})
        result = client.post(INS_INDEX, data=form).text
        m = re.search(r'id="ctl00_MainContent_ddlComapnyName"[^>]*>(.*?)</select>', result, re.S)
        for uid, name in _OPTION_RE.findall(m.group(1) if m else ""):
            out.setdefault(uid, _clean(name))
    return sorted(out.items())


def _date_any(text: str) -> date | None:
    """2026-10-06、2026/10/06、115/10/06、115.10.06 → date。"""
    text = (text or "").strip()
    m = re.match(r"^(\d{2,4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    if y < 1911:
        y += 1911
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def parse_insurer_table(page: str) -> list[dict]:
    """捐贈情形表 → [{category, recipient, donated_on, amount, amount_text, note}]。
    欄位依表頭認（捐贈對象類別、受捐贈團體名稱、捐贈日期、捐贈金額、備註），金額 0 的（多半是捐物品）金額留空、備註當原文。"""
    rows = [[_clean(_TAG_RE.sub("", c)) for c in _CELL_RE.findall(r)] for r in _ROW_RE.findall(page)]
    cols: dict[str, int] | None = None
    out: list[dict] = []
    for cells in rows:
        if cols is None:
            joined = "|".join(cells)
            if "受捐贈" in joined or ("受贈" in joined and "金額" in joined):
                def find(*keys):  # 依序試：表頭第一格常夾著「資料日期：…」，先找完整的欄名
                    return next((i for k in keys for i, c in enumerate(cells) if k in c), None)
                cols = {"category": find("捐贈對象類別", "類別"), "recipient": find("受捐贈", "受贈單位", "受贈", "團體名稱"),
                        "date": find("捐贈日期", "日期"), "amount": find("捐贈金額", "金額"), "note": find("備註", "說明")}
            continue
        def cell(key):
            i = cols.get(key)
            return cells[i] if i is not None and i < len(cells) else ""
        recipient = cell("recipient")
        on = _date_any(cell("date"))
        if not recipient or on is None:
            continue
        raw = cell("amount")
        amount = parse_amount(raw.replace("$", ""))
        note = cell("note")
        out.append({"category": cell("category"), "recipient": recipient, "donated_on": on, "amount": amount,
                    "amount_text": "" if amount else (note or raw or "未列金額")[:100], "note": note[:200]})
    return out


def fetch_insurers(client: PoliteClient, limit: int | None = None, *, since_roc: int | None = None,
                   orgs: Iterable[tuple[str, str]] = ()) -> Iterator[Item]:
    """每家保險公司一頁；近 5 年的列才收。limit 算的是公司數。"""
    matcher = OrgMatcher(orgs, loose_prefix=True)  # 受贈名稱常省略「財團法人」（LK-58）
    floor = window_start(since_roc)
    for n, (uid, company) in enumerate(insurers(client)):
        if limit is not None and n >= limit:
            break
        url = INS_PAGE.format(uid=uid)
        seen: dict[str, int] = {}
        for row in parse_insurer_table(client.get(url).text):
            if row["donated_on"] < floor:
                continue
            base = gift_id("i", uid, row["donated_on"].isoformat(), normalize(row["recipient"]),
                           str(row["amount"] if row["amount"] is not None else row["amount_text"]))
            seen[base] = seen.get(base, 0) + 1  # 同一天同一對象同金額列兩次＝兩筆真的捐款，不互相蓋掉
            yield _gift_item(
                matcher, recipient=row["recipient"],
                external_id=base if seen[base] == 1 else f"{base}-{seen[base]}", source_url=url,
                data={"donor_name": company[:200], "company_code": "", "company_short": "", "subsidiary": "",
                      "donor_ubn": uid, "donated_on": row["donated_on"], "amount": row["amount"],
                      "amount_text": row["amount_text"], "purpose": row["note"], "relation": "",
                      "subject": "", "category": row["category"][:50], "note": row["note"]},
            )


# ---- 國營與公股事業的補（捐）助明細（LK-109）----

@dataclass(frozen=True)
class SoeSpec:
    key: str
    donor_name: str      # 捐款者：事業全名（財政部稅籍登記的寫法）
    donor_ubn: str       # 事業的統一編號（財政部全國營業（稅籍）登記資料，2026-12-01 查）
    dataset: grants.DatasetSpec
    swapped: bool = False  # 有幾年「事項」「對象」兩欄寫反（臺灣金控）：對象沒有法人字樣、事項有，就對調


SOE_SOURCE_NAME = "國營與公股事業補(捐)助明細（{name}）"
SOE_SPECS: tuple[SoeSpec, ...] = (
    # 中油：一份 CSV、104 年起每月累加；只有年、月，沒有日期
    SoeSpec("cpc_donations", "台灣中油股份有限公司", "03707901", grants.DatasetSpec(
        30134, "台灣中油公司捐助支出", whole="CSV",
        columns=(("年度", "year"), ("月份", "month"), ("受補捐助單位名稱", "recipient"), ("計畫名稱", "purpose"),
                 ("補捐助金額元", "amount"), ("所屬縣市", "county")))),
    # 臺灣銀行：每年第 4 季一份＋今年最新一季（「(115Q2)」）；檔案放在 bot.com.tw，下載到網頁（機器人驗證）就略過
    SoeSpec("bot_donations", "臺灣銀行股份有限公司", "03557311", grants.DatasetSpec(40261, "臺灣銀行補(捐)助")),
    # 臺灣金控：每年一份；單位有「新臺幣元」也有「新臺幣千元」；112 年起有幾列「事項」「對象」兩欄寫反
    SoeSpec("twfhc_donations", "臺灣金融控股股份有限公司", "28428379", grants.DatasetSpec(
        41363, "臺灣金融控股股份有限公司對民間團體補(捐)助",
        columns=(("民國年", "year"), ("單位", "unit"), ("事項", "purpose"), ("對象", "recipient"), ("所屬縣市", "county"),
                 ("補捐助對象金額-累積", "amount"))), swapped=True),
    # 臺灣菸酒：每年每季一份「截至第 N 季止」累計表（季數寫國字）
    SoeSpec("ttl_donations", "臺灣菸酒股份有限公司", "03787101", grants.DatasetSpec(45057, "臺灣菸酒股份有限公司補(捐)助執行情形")),
    # 中國輸出入銀行：每年一份
    SoeSpec("eximbank_donations", "中國輸出入銀行", "12211183", grants.DatasetSpec(42528, "中國輸出入銀行補(捐)助執行情形")),
    # 臺灣土地銀行：每季一份累計表
    SoeSpec("landbank_donations", "臺灣土地銀行股份有限公司", "03700301", grants.DatasetSpec(
        20033, "臺灣土地銀行捐助民間團體支出明細",
        columns=(("對象名稱", "recipient"), ("所屬直轄市或縣市", "county")))),
    # 台灣自來水：一份 CSV（只有「申請金額」欄，當捐助金額用）
    SoeSpec("water_donations", "台灣自來水股份有限公司", "52242444", grants.DatasetSpec(
        95120, "台灣自來水公司對民間團體及個人之補（捐）助經費表", whole="CSV",
        columns=(("申請單位", "recipient"), ("活動摘要", "purpose"), ("申請金額元", "amount"), ("活動縣市", "county")))),
)

# 團體的名稱一定帶這些字；都沒有的（「王小明」「陳○華」「個人」）當成自然人，不收
_ORG_HINT_RE = re.compile(
    r"會|社|院|校|學|所|館|團|隊|局|處|署|部|府|中心|基金|法人|公司|教會|寺|宮|廟|堂|殿|壇|里|村|園|站|台|臺|室|班|組|盟|廠|廳|行|店|坊|苑|協|聯|專戶"
)
_MASKED_RE = re.compile(r"[○◯〇●＊*Ｏ]|^[一-鿿]O[一-鿿]")  # 「王O明」
_NONE_NAMES = {"無", "-", "－", "個人", "退休人員"}
_LEGAL_HINT_RE = re.compile(r"法人|基金會|協會|學會|總會|聯合會|公會|工會|促進會")


def is_person(name: str) -> bool:
    """看起來是自然人（或看不出是團體）的受款者：遮了名字的、2～4 個字又沒有團體字樣的。"""
    name = re.sub(r"\s+", "", name or "")
    if not name or name in _NONE_NAMES or _MASKED_RE.search(name):
        return True
    return len(name) <= 4 and not _ORG_HINT_RE.search(name)


def soe_items(spec: SoeSpec, f: grants.GrantFile, rows: Iterable[dict], matcher: OrgMatcher) -> Iterator[Item]:
    seen: dict[str, int] = {}
    for row in rows:
        recipient, purpose = row["recipient"], row["purpose"]
        if spec.swapped and not _LEGAL_HINT_RE.search(recipient) and _LEGAL_HINT_RE.search(purpose):
            recipient, purpose = purpose, recipient
        recipient = " ".join(recipient.split())
        if is_person(recipient) or not row["amount"]:
            continue
        year = row.get("year") or f.year
        on = row["approved_on"]
        if on is None and year and row.get("month"):
            on = date(year + 1911, row["month"], 1)  # 中油只有年月：記成那個月的 1 日
        base = gift_id("s", spec.donor_ubn, on.isoformat() if on else str(year), normalize(recipient), str(row["amount"]))
        seen[base] = seen.get(base, 0) + 1  # 同一份表上同一天、同一對象、同金額列兩次＝兩筆
        yield _gift_item(
            matcher, recipient=recipient,
            external_id=base if seen[base] == 1 else f"{base}-{seen[base]}",
            source_url=grants.DATASET_PAGE.format(id=spec.dataset.id),
            data={"donor_name": spec.donor_name, "company_code": "", "company_short": "", "subsidiary": "",
                  "donor_ubn": spec.donor_ubn, "donated_on": on, "year": year, "amount": row["amount"], "amount_text": "",
                  "purpose": " ".join(purpose.split())[:200], "relation": "", "subject": "", "category": "",
                  "note": row.get("county", "")},
        )


def soe_fetcher(spec: SoeSpec):
    """給來源登記表用：一家事業一個來源。limit 算的是筆數；讀不到的檔（網頁、機器人驗證）略過、原因寫進 skipped。"""
    def run(client: PoliteClient, limit: int | None = None, *, since_roc: int | None = None,
            orgs: Iterable[tuple[str, str]] = (), skipped: list[str] | None = None) -> Iterator[Item]:
        matcher = OrgMatcher(orgs, loose_prefix=True)  # 受贈名稱常省略「財團法人」（LK-58）
        count = 0
        for f, rows in grants.dataset_tables(client, spec.dataset, since_roc, skipped):
            for item in soe_items(spec, f, rows, matcher):
                if limit is not None and count >= limit:
                    return
                count += 1
                yield item
    return run

