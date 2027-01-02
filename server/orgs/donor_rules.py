"""捐款人的可見規則只寫在這裡（口徑見 tickets/LK-06）：組織頁、捐款企業排行與內頁都讀這支。

- 企業、團體：未隱藏就公開，有跨組織頁面。
- 個人：姓名任何地方都不對外輸出（LK-281）——組織頁只給「個人捐款 N 人次、合計 X 元」，明細不列那幾筆；
  資料庫照存、後台查得到。名稱裡夾著個人的企業或團體（「某公司+王某某先生」「某公司-王某某」）也當個人，見 PERSON_IN_NAME；
  整串就是姓名、只因為帶了「宮、堂、局」這些字而被分成團體的，見 WHOLE_PERSON；好幾個人的姓名連寫的，見 PEOPLE_RUN（LK-356）。
- 政府機關（`donors.is_agency`，LK-335）：不算捐款人，沒有捐款人頁、不進排行與搜尋；組織頁排行下面另寫「政府機關 N 筆，合計 X 元」，
  逐筆明細照列機關名稱、不給連結。站上的「政府補助」是另一份資料，這裡的錢不併過去。
- 名稱裡帶銀行帳號的（「不具名捐贈(某某銀行000/帳號)」，LK-286）：不公開捐款人頁、不進排行，逐筆明細寫「匿名」。
- 名稱被清冊遮住的企業與團體（「甲OO乙公司」，LK-332）：認不出是誰，不公開捐款人頁、不進排行；逐筆明細那一列寫「名稱被遮住」，
  組織頁另外給筆數與合計（masked_donations）。看資料庫欄位 Donor.name_masked；同時夾著個人的算個人。
- 被隱藏的捐款人：哪裡都不出現，金額併入匿名摘要。
- 收據編號：不出現在任何公開輸出。
- 企業與基金會夥伴（LK-115）：只有企業、團體，沒下架、捐款人沒被隱藏、年度在近 5 年（年度不明的算在內）才公開；
  AI 整理、直接公開並標示（照 LK-61）。有公開捐款人頁（public_donors）的才給連結。
- 捐款用途（LK-139）：來源寫「無」「NA」「-」這類沒意義的值，輸出一律當空值（前台顯示「—」）；資料庫照存原文。
"""

from __future__ import annotations

import re
import unicodedata

from django.db.models import Count, F, IntegerField, Max, Min, Q, QuerySet, Sum
from django.db.models.functions import Coalesce, ExtractYear
from npofile_crawler import relief
from npofile_crawler.donors import AGENCY_RE, COMMON_SURNAMES, is_masked

from . import period, policy_funding, scoring
from .models import DisasterDonation, Donation, Donor, DonorListSummary, Organization, OrgPartner, Penalty

RANKING_SIZE = 20

# 名稱裡夾著個人（LK-281、LK-324）。式子由 PostgreSQL、SQLite 與 Python 共用，只用三邊都認得的寫法（不用前瞻、\b、\d）。
# 認法：名稱裡有一段像完整姓名（常見姓氏開頭的三個字，可以是遮過的、可以多人連寫），左右都是邊界——
# 開頭結尾、符號、空白、括號、組織或部門字樣、職稱。例子見 tests/test_person_names.py。
# 式子越長，資料庫比對越慢，也每條連線都要重新編譯：姓名那一段（_PERSON）只放一次，改之前先用正式站資料量過。


def _han_except(chars: str) -> str:
    """「這些字以外的漢字」（U+4E00～U+9FFF）的字元範圍，放在 [ ] 裡用。"""
    out, start = [], 0x4E00
    for code in sorted({ord(c) for c in chars}):
        if code > start:
            out.append(f"{chr(start)}-{chr(code - 1)}")
        start = code + 1
    return "".join(out) + f"{chr(start)}-\u9fff"


_MASK = "○〇◯●O*"  # 遮過的姓名也是姓名：「王○明」
_RARE = "\u3400-\u4dbf\uf900-\ufaff\U00020000-\U0003ffff" + _MASK  # 罕用字與遮字
_SIGNS = r"/+&_~|;•‧·・.,:、—–─\-"  # 名稱入庫前已轉半形（donors.normalize）；「-」要跳脫，不然會變成範圍
_GAPS = _SIGNS + r" ()\[\]"
# 比爬蟲的常見姓氏多認幾個；不加進 COMMON_SURNAMES，那會連分類一起改
_SURNAMES = COMMON_SURNAMES + "黄桑司才商凌刁栗覃郝叢惲仝仇卞晏閻甄臧穆鈕岑"
# 這些姓後面接這些字是別的詞，不是人名：高一、高雄、董事、金門、全家、商行、萬華…
_NOT_A_NAME = {
    "高向石": "一二三雄級日牌",
    "麥康董夏馬金關顧管方花司才": "味當是乃事令拉門融廟懷係客問理委樂法案塊程蓮機儀藝能",
    "全商": "家聯國民體校球省方年班員行號品店業務場標城",
    "萬文華": "聖華山化教人",
}
# 姓名的最後一個字不會是這些：擋掉「金山店」「林口區」「高年級」「關聖帝」
_NEVER_LAST = "店廠班團系社會路區部寺廟宮殿祠庵府爺神佛公帝歲箱局處所校組隊站館縣市街級號款費券戶案院課室司"
# 姓名可以直接接在這些字樣後面：「範例公司王測試」「三年甲班王測試」「負責人王測試」
_BEFORE = (
    "[0-9]|公司|商號|[行社室所局會校班處部課組科院店廠隊堂長寺宮廟]|[企實]業|國[小中]|高中|[大小中]學|兒園|中心"
    "|負責人|代表人|主任|宮主|住持|弟子|子女|信[徒女男士眾]|爐下|土地公|顧問|經理|總監|採購|導師|迴向"
    "|[一二三四五六七八九][甲乙丙丁戊己庚辛]|[及暨和之即]"
)
# 姓名後面可以接這些稱呼：「範例事務所王測試律師」
_TITLE = (
    "副?(董事長|總經理|執行長|理事長|會長|校長|院長|社長|主任|經理|理事|委員)|老師|教授|[律醫牧藥]師|會計師|建築師"
    "|[住主]持|大德|居士|師[兄姐姊]|[獅社]友|[姐姊]妹|弟兄|家屬|[全闔合]家(福|一同)?|老闆|還願"
)
_TITLE_LAST = "長理事任員師授持德士兄姐姊友妹屬家福同闆願"  # 上面每個稱呼的最後一個字
_OTHER_SURNAMES = "".join(c for c in _SURNAMES if c not in "".join(_NOT_A_NAME))
_PERSON = (
    "("
    + "|".join(
        f"[{surnames}][{_han_except(words + '商')}{_RARE}]"
        for surnames, words in ((_OTHER_SURNAMES, ""), *_NOT_A_NAME.items())
    )
    + f")[{_han_except(_NEVER_LAST)}{_RARE}]"
)
# 姓名後面的邊界；括號或空白後面是「(股)」「有限公司」的不算，那是公司名稱
_AFTER = rf"[{_SIGNS})\]及暨與等]| ?[(\[]([^股有]|股[^)份]|有[^)限])| ([^ 有股(\[]|有[^限]|股[^份])"
# 兩個字的姓名太像一般詞，只認下面第二條的三種寫法；真的有人名字最後一字是「區」「市」，也在這裡認
_SHORT_PERSON = f"[{COMMON_SURNAMES}黄][一-鿿{_MASK}][區市]?"
PERSON_IN_NAME = "|".join((
    # 一、帶稱謂：稱謂在結尾，或後面接分隔（「蔡棋清先生教育基金會」是基金會名稱，不算）
    rf"(先生|小姐|女士|夫婦|伉儷)($|[{_GAPS}])",
    # 二、兩個字的姓名：用 / + & 串著，或後面直接括號寫銀行帳號
    rf"^{_SHORT_PERSON} ?[/+&]",
    rf"[/+&] ?{_SHORT_PERSON}($|[/+&(])",
    rf"^{_SHORT_PERSON} ?\([^()]*銀行",
    # 三、三個字的姓名，左右都是邊界
    rf"(^|[{_GAPS}]|{_BEFORE})({_PERSON})+($|({_TITLE})?({_AFTER})|({_TITLE})($|[之和]))",
))
# 上面那條很貴，先用這條便宜的篩掉八成名稱；兩條都符合才算夾著個人。
# 整串剛好三個字的也在這裡放行：分不出是人名還是品牌，由分類（donors.classify）與 WHOLE_PERSON 決定。
# 改上面任何一段都要確認這條仍然放得過，不然會漏。
MAYBE_PERSON = rf"[{_GAPS}]|...[及暨與等]|...[^{_NEVER_LAST}]$|[{_TITLE_LAST}][之和]|帳[號戶]"

# 整串就是一個人的姓名（LK-330）：分類（donors.classify）看到「宮、寺、禪、堂、局、部、國中」就當成團體，
# 名字裡剛好有這些字的人因此公開。只收「登記名冊上的宮廟與組織一家都不會中」的寫法，改之前要拿名冊重比；
# 分不出是人名還是宮廟、店名的不寫規則，由管理員在後台把類型改成「個人」。例子見 tests/test_person_names.py。
# 不在這裡改分類：那只管新匯入的，而且小額個人重新匯入後不再逐筆存。
_PLACE_SURNAMES = (  # 也常拿來當宮廟、地名、單位名稱開頭的姓：「龍某宮」「文某部」不算人名
    "古方石馬金白龍武文關萬華康雷安官成包全高藍田池伍甘花梅紀章史丁利樊管程孔辛辜陶段韋葛褚殷麥賀莫向丘裴房佘左鄞宮夏童毛于饒"
)
_FAMILY = "".join(c for c in COMMON_SURNAMES + "黄" if c not in _PLACE_SURNAMES)
_TEMPLE_WORDS = (  # 登記的宮廟名稱「姓＋這個字＋宮、寺、廟」用過的字，加上「府、王、聖」這類神明用字
    "三丹仁佛侯保元兌公剛功勝千南受台同吒和唐善嚴四城壽天奉威娘媽子孚安宏家寧寶山岩峯峰巖帝年府廣德忠恩惠慈慶應放文旨昌明星春林"
    "正武殊母水池沙河泉法洋洲海淨湖潭澍澤濟熙營爺玄王珠田當皇盟碧碼磘礁祠福穩聖興英華蓮藏虎虛虹衡西覺角賢軍郡醫鎮鑾門陽隆隍隱"
    "雄雲霄霖露靈青靜鞍音順香馬鳳鶴龍衣仙氏祖太將真"
)
_ANY = f"[{_han_except('')}{_RARE}]"
_LAST = f"[{_han_except(_NEVER_LAST + '主燈保科館廳堂團隊麵餐飲屋坊家族人教')}{_RARE}]"  # 姓名的最後一個字
# 常見姓氏表以外的姓（LK-356）：只用在「整串就是姓名」的寫法，不加進 COMMON_SURNAMES，那會連分類一起改
_RARE_SURNAMES = (
    "岳項喬祝牟苗車屠柴滕冉鞏閻聶桑凌刁栗覃郝叢惲仇卞晏甄臧穆岑茅龐舒屈藺席季婁郭盛霍柏竇鮑奚郎費廉薄卜祁喻狄單諸翁荀邰鄂蒲"
)
_NOT_TEMPLE = f"[{_han_except(_TEMPLE_WORDS)}]"  # 遮過的不算：「顏○宮」看不出是人還是宮廟
WHOLE_PERSON = "|".join((
    # 遮過的姓名，結尾是「堂、禪」；沒遮的在分類時就當個人了（donors.PERSON_LIKE_TEMPLE_RE）
    rf"^[{COMMON_SURNAMES}黄] ?[{_MASK}] ?[堂禪]$",
    # 「宮、寺、禪」在中間，可以冠夫姓
    rf"^[{_FAMILY}]{{1,2}} ?[宮寺禪] ?{_LAST}$",
    # 「宮、寺、禪」在結尾
    rf"^[{_FAMILY}]{{1,2}} ?{_NOT_TEMPLE} ?[宮寺]$",
    rf"^[{_FAMILY}]{{2}}{_ANY}禪$",
    # 姓宮的；「宮古」是地名
    rf"^宮( ?[{_han_except('古廟主')}{_RARE}])? ?{_LAST}$",
    rf"^宮[{_MASK}]{_ANY}{_LAST}$",
    # 「局、部」在結尾；排除「書局、分局、業務部、小吃部」這類單位
    rf"^[{_FAMILY}] ?[{_han_except('藥葯書郵分總支務業產政管警化門裝餐吃品香樂銷')}{_RARE}] ?[局部]$",
    # 名字是「國中、中學」；姓高、名字「中○」
    rf"^[{_FAMILY}](國中|中學)$",
    rf"^高中[{_han_except(_NEVER_LAST + '一二三甲乙丙丁戊職組長生主燈保科館廳堂團隊麵餐飲屋坊家族人教')}]$",
    # 日本姓名、複姓「南宮」
    rf"^(宮[本崎川井城瀨齊]|寺[井園]|二宮|小寺){_ANY}{{0,2}}{_LAST}$",
    rf"^南宮{_ANY}?{_LAST}$",
    # 單獨的法號；「某某寺釋○○」照列（使用者 2026-12-25 決定）
    rf"^釋[{_han_except('迦')}{_RARE}]{_ANY}(法師)?$",
))
# 上面那條單獨比全部名稱要 330 毫秒，先用這條篩過剩 46 毫秒（2026-12-25 正式站）；改 WHOLE_PERSON 要確認這條仍然放得過。
MAYBE_WHOLE = "[宮寺禪]|[堂局部]$|國中$|中學$|^高中|^釋"

# 整串就是姓名的其他寫法（LK-356）。另外放一條、用長度先篩：併進上面那條，資料庫要多花兩倍時間。
WHOLE_PERSON_MORE = "|".join((
    # 宮廟、地名常用的姓，「宮、寺、禪」在中間的仍是人名：登記的宮廟沒有這種寫法
    rf"^[{_PLACE_SURNAMES}] ?[宮寺禪] ?{_LAST}$",
    rf"^[{_RARE_SURNAMES}] ?[宮寺禪] ?{_LAST}$",
    rf"^[{_RARE_SURNAMES}] ?{_ANY} ?禪$",
    rf"^[{COMMON_SURNAMES}黄{_RARE_SURNAMES}] ?廟[{_han_except(_NEVER_LAST + '口公前後邊旁埕會婆東西南北美主燈保科館廳堂團隊麵餐飲屋坊家族人教')}{_RARE}]$",
    # 名字是校名、團體名稱用的兩個字，或單名「堂」
    rf"^[{COMMON_SURNAMES}黄{_RARE_SURNAMES}](國中|高中|中學|大學|小學|高工|高商|學會|公會|教會|堂)$",
    rf"^[{_FAMILY}]{{2}}[{_han_except('佛食書學講祠草茶澡藥葯靈善禪宗公')}]堂$",
    rf"^阮氏{_ANY}{{0,1}}[宮寺廟禪堂]$",
))
MAYBE_WHOLE_MORE = "^.{2,5}$"

# 夾在宮廟名稱裡的另外幾種寫法（LK-356）：後面接冠夫姓的四字姓名（「範例宮陳林測試」，不含「金龍太子」這種神明稱號）、
# 姓名後面接「還願…」「代某某宮捐款」。不併進 PERSON_IN_NAME：那條一變長，資料庫要多花三倍時間。
PERSON_AT_TEMPLE = (
    rf"[宮寺廟] ?[{_FAMILY}]{{2}}([{_han_except('太王童')}{_RARE}]子|{_ANY}[{_han_except(_NEVER_LAST + '子帥軍母尊師人仙歲薩王祖將聖女童君后妃')}{_RARE}])$"
    rf"|(^|[{_GAPS}]){_PERSON}(還願|代.+捐)"
)
MAYBE_AT_TEMPLE = "[宮寺廟] ?....$|...(還願|代.+捐)"

# 好幾個人的姓名連寫、中間沒有分隔（LK-356）：分類看到其中一個字（「禪」「宮」）就當成團體，姓名那一段左右又沒有邊界，上面都認不出來。
# 一般的組織名稱也會碰巧有兩三段「像姓名」的字（「中華全人健康關懷協會」），所以名稱帶組織字樣的不算；
# 兩段的更容易碰巧，只認開頭就是，而且也不能有宮廟、神明用字。改之前要拿登記名冊重比。
# 連續五段以上不可能碰巧，就不看有沒有組織字樣（姓名裡也會有「村、會」）。
PEOPLE_CROWD = f"({_PERSON}){{5}}"
PEOPLE_RUN = f"({_PERSON}){{3}}"
PEOPLE_PAIR = f"^({_PERSON}){{2}}|^{_PERSON}禪{_ANY}{_LAST}$"
NOT_PEOPLE_RUN = "會|法人|公業|嘗|基金|公司|商行|企業|工作室|事務所|診所|藥局|銀行|幼兒園|學校|國小|國民|醫院|中心|獎學|獎助|紀念|[市縣局鄉村]"
NOT_PEOPLE_PAIR = "[宮寺廟殿府堂院爺帝娘媽神佛社店部班團隊系科室館所園祠]|國中|高中|大學|中學|小學"
# 字數先篩：上面的寫法每一位三個字，五位至少 15 個字、兩位至少 6 個字
MAYBE_CROWD = ".{15}"
MAYBE_RUN = ".{6}"
# 上面三種（夾在宮廟名稱、五人以上、兩三人連寫）共用的便宜篩選：公司、協會佔了公開名稱的大半，先整批略過
MAYBE_NEW = "^[^司會]*$"
_PERSON_IN_NAME_RE = re.compile(PERSON_IN_NAME)
_MAYBE_PERSON_RE = re.compile(MAYBE_PERSON)
_WHOLE_PERSON_RE = re.compile(WHOLE_PERSON)
_MAYBE_WHOLE_RE = re.compile(MAYBE_WHOLE)
_AT_TEMPLE_RE = re.compile(PERSON_AT_TEMPLE)
_MAYBE_AT_TEMPLE_RE = re.compile(MAYBE_AT_TEMPLE)
_MAYBE_NEW_RE = re.compile(MAYBE_NEW)
_MAYBE_CROWD_RE = re.compile(MAYBE_CROWD)
_MAYBE_RUN_RE = re.compile(MAYBE_RUN)
_PEOPLE_CROWD_RE = re.compile(PEOPLE_CROWD)
_PEOPLE_RUN_RE = re.compile(PEOPLE_RUN)
_PEOPLE_PAIR_RE = re.compile(PEOPLE_PAIR)
_NOT_PEOPLE_RUN_RE = re.compile(NOT_PEOPLE_RUN)
_NOT_PEOPLE_PAIR_RE = re.compile(NOT_PEOPLE_PAIR)
_WHOLE_PERSON_MORE_RE = re.compile(WHOLE_PERSON_MORE)
_MAYBE_WHOLE_MORE_RE = re.compile(MAYBE_WHOLE_MORE)


def _people_or_temple(name: str) -> bool:
    """好幾個人的姓名連寫，或姓名夾在宮廟名稱裡。"""
    if not _MAYBE_NEW_RE.search(name):
        return False
    if _MAYBE_AT_TEMPLE_RE.search(name) and _AT_TEMPLE_RE.search(name):
        return True
    if _MAYBE_CROWD_RE.search(name) and _PEOPLE_CROWD_RE.search(name):
        return True
    if not _MAYBE_RUN_RE.search(name) or _NOT_PEOPLE_RUN_RE.search(name):
        return False
    return bool(_PEOPLE_RUN_RE.search(name) or (_PEOPLE_PAIR_RE.search(name) and not _NOT_PEOPLE_PAIR_RE.search(name)))


def names_a_person(name: str) -> bool:
    """名稱夾著個人，或整串就是個人姓名。"""
    name = name or ""
    return bool(
        (_MAYBE_WHOLE_RE.search(name) and _WHOLE_PERSON_RE.search(name))
        or (_MAYBE_WHOLE_MORE_RE.search(name) and _WHOLE_PERSON_MORE_RE.search(name))
        or (_MAYBE_PERSON_RE.search(name) and _PERSON_IN_NAME_RE.search(name))
        or _people_or_temple(name)
    )


# 付費名單（LK-354）只含企業與法人、不列個人捐款人：名稱要看得出是公司或法人才收（法人名稱本身可能含人名）。
# 事務所、診所、藥局、商行、工作室這些不是法人，名稱常是執業者或負責人的姓名，一律不收
# 清冊上常只寫簡稱的金融業（「○○人壽」「○○證券」）也收
_LEGAL_ENTITY_RE = re.compile(r"公司|基金會|法人|銀行|合作社|農會|漁會|(人壽|產險|證券|投信)$")
_PRACTICE_RE = re.compile(r"事務所|診所")
# 名稱裡有「公司」但其實是公司裡的社團、福利會，不是法人
_STAFF_GROUP_RE = re.compile(r"福利(委員)?會|福委會|愛心(社|會)$|工會|聯誼會|同仁|員工|全體|家長會|校友會")


# 名稱裡有「公司」還不夠：清冊常把人名跟公司寫在同一格（「某公司＋幾位姓名連寫」「姓名(某公司)」），
# 所以整串要就是一個公司或法人。寧可少列幾家，也不能把個人放進付費名單（LK-354，2027-01-01 逐筆核對 12/25 正式站資料）
_ENTITY_END_RE = re.compile(r"公司|基金會|銀行|合作社|農會|漁會|人壽|產險|證券|投信")
# 公司字樣後面可以接的單位：「某公司台北廠」「某銀行信託業務處」
_UNIT_END_RE = re.compile(r"(店|廠|工場|分行|郵局|[處部所課科]|門市|門市部|中心|機構|補習班|分班|團隊|專戶|基金|產物館|超市|專賣店)$")
# 「財團法人」「社團法人」後面沒有基金會字樣的，結尾要是組織
_BODY_END_RE = re.compile(r"([會寺宮廟堂院校學園社觀團庵殿]|中心|教區|聯盟|家庭|中會|精舍|道場|家園|支會|據點|[區] ?)$")
_TAIL_NOISE_RE = re.compile(r"統.?編(號碼|號)?|編號?|現金捐款收入|捐款收入|捐款|贈書?|[^一-鿿A-Za-z]+")
_LATIN_NAME_RE = re.compile(r"[A-Za-z]{3,}\W*$")
_NAME_ALONE_RE = re.compile(rf"^[{_SURNAMES}][一-鿿{_MASK}]{{1,3}}$")
_NAME_CHAIN_RE = re.compile(rf"([{_SURNAMES}][一-鿿]{{2}}){{3,}}")
# 結尾括號裡只有兩三個字，多半是聯絡人的名字：「某公司(美美)」
_SHORT_PAREN_RE = re.compile(r"[(（][一-鿿]{2,3}[)）]?\s*$")
# 英文姓名接公司：「Amy Wang-某公司」
_LATIN_FIRST_RE = re.compile(r"^[A-Za-z]+ [A-Za-z]+\s*[-－、,，/／]")
# 姓名直接接著公司簡稱：「王測試範例公司」。寫全名「有限公司」的多半是公司用負責人取名，照收
_NAME_THEN_SHORT_RE = re.compile(rf"^[{_SURNAMES}][一-鿿]{{4,}}(?<![限份股有分])公司$")


def _is_one_entity(name: str) -> bool:
    """整串就是一個公司或法人，前後、括號裡都沒有另外接著人名。"""
    name = re.sub(r"[(（](股份?|有限?)[)）]", r"\1", name)
    if _SHORT_PAREN_RE.search(name) or _LATIN_FIRST_RE.match(name):
        return False
    for inside in re.findall(r"[(（]([^()（）]*)(?![)）](?:股份|有限|商業))", name):
        if _NAME_ALONE_RE.match(inside.strip()):
            return False
    name = re.sub(r"[(（][^()（）]*([)）]|$)", "", name).strip()
    name = re.sub(r"(?<=[一-鿿]) (?=(股份|有限|公司|基金會))", "", name)
    ends = list(_ENTITY_END_RE.finditer(name))
    body = re.search(r"法人", name)
    if not ends and not body:  # 公司字樣只在括號裡：「姓名(某公司)」
        return False
    first = (ends[0] if ends else body).start()
    *before, _own = re.split(r"[\s、,，;；/／+＋&＆-]+", name[:first]) or [""]
    if any(_NAME_ALONE_RE.match(re.sub(r"[^一-鿿]", "", part)) for part in before):
        return False
    if _NAME_CHAIN_RE.search(re.sub(r"(股份)?有限公司", " ", name)) or _NAME_THEN_SHORT_RE.match(name):
        return False
    tail = name[(ends[-1] if ends else body).end():]
    if _LATIN_NAME_RE.search(tail):
        return False
    tail = _TAIL_NOISE_RE.sub("", tail)
    tail = re.sub(r"[A-Za-z]", "", tail)
    if not tail:
        return bool(ends) or len(name) > len("財團法人")
    return bool(_UNIT_END_RE.search(tail) or (body and _BODY_END_RE.search(tail)))


def is_sellable_name(name: str) -> bool:
    """能不能放進付費名單。遮字、政府機關在 public_donations 就擋掉了，這裡只多收窄到企業與法人。"""
    name = name or ""
    return bool(_LEGAL_ENTITY_RE.search(name)) and _is_one_entity(name) and not (
        _PRACTICE_RE.search(name) or _STAFF_GROUP_RE.search(name) or names_a_person(name)
    )


def _whole_name_q(field: str) -> Q:
    """整串就是姓名、好幾個人的姓名連寫，或夾在宮廟名稱裡：這幾條各有便宜的篩選，不經過 MAYBE_PERSON。"""
    r = f"{field}__regex"
    people = Q(**{r: PEOPLE_RUN}) | (Q(**{r: PEOPLE_PAIR}) & ~Q(**{r: NOT_PEOPLE_PAIR}))
    return (
        (Q(**{r: MAYBE_WHOLE}) & Q(**{r: WHOLE_PERSON}))
        | (Q(**{r: MAYBE_WHOLE_MORE}) & Q(**{r: WHOLE_PERSON_MORE}))
        | (
            Q(**{r: MAYBE_NEW})
            & (
                (Q(**{r: MAYBE_AT_TEMPLE}) & Q(**{r: PERSON_AT_TEMPLE}))
                | (Q(**{r: MAYBE_CROWD}) & Q(**{r: PEOPLE_CROWD}))
                | (Q(**{r: MAYBE_RUN}) & ~Q(**{r: NOT_PEOPLE_RUN}) & people)
            )
        )
    )


def person_name_q(field: str) -> Q:
    """名稱夾著個人或整串就是姓名的查詢條件，同 names_a_person；field 是名稱欄位（「name」「donor__name」）。"""
    return _whole_name_q(field) | (
        Q(**{f"{field}__regex": MAYBE_PERSON}) & Q(**{f"{field}__regex": PERSON_IN_NAME})
    )


# 名稱裡帶銀行帳號（LK-286）：「銀行代碼 3 碼/帳號 10 碼以上」，或「帳號、帳戶」後面接 8 碼以上
ACCOUNT_IN_NAME = r"[0-9]{3}/[0-9]{10,}|(帳號|帳戶)[^0-9]{0,4}[0-9]{8,}"
_ACCOUNT_IN_NAME_RE = re.compile(ACCOUNT_IN_NAME)


def has_account_number(name: str) -> bool:
    return bool(_ACCOUNT_IN_NAME_RE.search(name or ""))


def hidden_name_q(field: str) -> Q:
    """名稱不能對外寫出來的：夾著個人、整串就是姓名，或帶銀行帳號。帳號的兩種寫法 MAYBE_PERSON 都放得過，一起先篩。"""
    return _whole_name_q(field) | (
        Q(**{f"{field}__regex": MAYBE_PERSON})
        & (Q(**{f"{field}__regex": PERSON_IN_NAME}) | Q(**{f"{field}__regex": ACCOUNT_IN_NAME}))
    )


# 先用這條便宜的篩掉大部分名稱，剩下的才比 AGENCY_RE；AGENCY_RE 多了別的結尾，這裡要跟著加
_MAYBE_AGENCY = "[部署局處院府會所室隊站]$"


def agency_q(field: str) -> Q:
    """名稱是政府機關的查詢條件，同爬蟲的 is_agency（LK-335）。
    field 是「比對用名稱」（「name_key」「donor__name_key」），不是顯示的名稱：它沒有空白，跟 is_agency 比的一樣。"""
    return (
        Q(**{f"{field}__regex": _MAYBE_AGENCY})
        & Q(**{f"{field}__regex": AGENCY_RE.pattern})
        & Q(**{f"{field}__regex": "^[^、]*$"})  # 好幾個單位聯名的不算
    )


def _named_donations(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """名稱可以寫出來的逐筆：企業與團體，且名稱裡沒有夾著個人（LK-281）、沒有銀行帳號（LK-286）。
    還含政府機關與名稱被遮住的；要列在排行上的用 public_donations。"""
    return qs.filter(donor__kind__in=Donor.PUBLIC_KINDS).exclude(hidden_name_q("donor__name"))


def refresh_name_masked(donor_model) -> int:
    """重新核對每位捐款人的 name_masked，只改不一致的，回傳改了幾位。
    資料庫更新檔與每天的 recompute_scores 共用，所以只用傳進來的 model，不依賴 Donor.save()。"""
    wrong: dict[bool, list[int]] = {True: [], False: []}
    for pk, name, stored in donor_model.objects.values_list("pk", "name", "name_masked").iterator(chunk_size=5000):
        if (masked := is_masked(name)) != stored:
            wrong[masked].append(pk)
    for masked, pks in wrong.items():
        for i in range(0, len(pks), 900):
            donor_model.objects.filter(pk__in=pks[i : i + 900]).update(name_masked=masked)
    return sum(map(len, wrong.values()))


def public_donations(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """公開的企業與團體捐款人的逐筆：排行、領域頁、首頁、同類名單都從這裡算。
    名稱被遮住的不列（LK-332），政府機關不算捐款人（LK-335）。"""
    return _named_donations(qs).filter(donor__name_masked=False).exclude(agency_q("donor__name_key"))


def _person_donation_q() -> Q:
    """個人的捐款：捐款人是個人、名稱夾著個人，或管理員手動輸入、沒連到捐款人但有填名字的。"""
    return (
        Q(donor__kind=Donor.Kind.INDIVIDUAL)
        | person_name_q("donor__name")
        | (Q(donor__isnull=True) & ~Q(donor_name=""))
    )

# 整格只有這些字（全形半形、大小寫不拘）才算沒填；「無指定用途」「無障礙設施」這種有內容的不動
_BLANK_PURPOSE = re.compile(r"無|n/?a|n\.a\.?|none|null|[-－—–─/／.]*", re.IGNORECASE)


def clean_purpose(value: str | None) -> str:
    """捐款明細的「用途」：沒意義的佔位值回空字串，其餘去頭尾空白照原文。"""
    text = (value or "").strip()
    if _BLANK_PURPOSE.fullmatch(unicodedata.normalize("NFKC", text).replace(" ", "")):
        return ""
    return text


def visible_donations(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """前台看得到的逐筆：只算近 5 年；被隱藏的捐款人整筆拿掉；標匿名的照列，名稱顯示「匿名」。"""
    return qs.filter(period.donation_q()).exclude(donor__hidden=True)


def listed_donations(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """組織頁逐筆明細列得出來的：企業與團體、匿名。個人的整筆不列（LK-281），只算進 individual_donations。"""
    visible = visible_donations(qs)
    return visible.exclude(pk__in=visible.filter(_person_donation_q(), is_anonymous=False).values("pk"))


def ranked_donations(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """排行只算具名：匿名不進排行。"""
    return visible_donations(qs).filter(is_anonymous=False)


def recent_first(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """逐筆明細的順序：年度新的在前（年度清冊沒有日期，用清冊年度），同年度再依日期、金額。
    日期空值一律排最後：PostgreSQL 與 SQLite 預設不同（LK-48）。"""
    return qs.annotate(_y=roc_year()).order_by(
        F("_y").desc(nulls_last=True), F("donated_on").desc(nulls_last=True), "-amount", "id"
    )


def corporate_ranking(org: Organization, size: int = RANKING_SIZE) -> list[dict]:
    rows = (
        ranked_donations(public_donations(org.donations.all()))
        .values("donor_id", "donor__name", "donor__kind", "donor__ubn")
        .annotate(total=Sum("amount"), count=Count("id"))
        .order_by("-total", "donor__name")[:size]
    )
    labels = dict(Donor.Kind.choices)
    rows = list(rows)
    # 每位捐款人的金額來自哪幾種清冊（衛福部勸募清冊、財團法人年度清冊…），前台每筆標出處（LK-48）
    sources: dict[int, list[str]] = {}
    pairs = (
        ranked_donations(org.donations.filter(donor_id__in=[r["donor_id"] for r in rows]))
        .order_by().values_list("donor_id", "source_name").distinct()
    )
    for donor_id, name in sorted(pairs, key=lambda p: (p[0], p[1] or "")):
        if name:
            sources.setdefault(donor_id, []).append(name)
    return [
        {
            "donor_id": r["donor_id"], "name": r["donor__name"], "kind": r["donor__kind"],
            "kind_label": labels[r["donor__kind"]], "ubn": r["donor__ubn"], "total": r["total"], "count": r["count"],
            "sources": sources.get(r["donor_id"], []),
        }
        for r in rows
    ]


def org_summary(org: Organization) -> dict | None:
    summaries = DonorListSummary.objects.filter(period.project_q("project__"), project__organization=org)
    agg = summaries.aggregate(
        lists=Count("id"),
        total_rows=Sum("total_rows"),
        total_amount=Sum("total_amount"),
        small_individual_count=Sum("small_individual_count"),
        small_individual_amount=Sum("small_individual_amount"),
        anonymous_rows=Sum("anonymous_rows"),
        anonymous_amount=Sum("anonymous_amount"),
    )
    if not agg["lists"]:
        return None
    hidden = org.donations.filter(period.donation_q(), donor__hidden=True).aggregate(n=Count("id"), amount=Sum("amount"))
    threshold = summaries.values_list("threshold", flat=True).first()
    return {
        "lists": agg["lists"],
        "total_rows": agg["total_rows"] or 0,
        "total_amount": agg["total_amount"] or 0,
        "small_individual_count": agg["small_individual_count"] or 0,
        "small_individual_amount": agg["small_individual_amount"] or 0,
        "anonymous_rows": (agg["anonymous_rows"] or 0) + hidden["n"],
        "anonymous_amount": (agg["anonymous_amount"] or 0) + (hidden["amount"] or 0),
        "threshold": threshold or 0,
    }


def individual_donations(org: Organization, summary: dict | None) -> dict | None:
    """「個人捐款 N 人次，合計 X 元」（LK-281）：清冊上的小額個人（summary 只有數字）加上資料庫裡逐筆存的個人。
    人次跟小額個人同一個算法：同一位在同一份清冊（勸募活動或年度清冊）算一次。被隱藏的併在匿名那一格，不算這裡。"""
    rows = visible_donations(org.donations.all()).filter(_person_donation_q(), is_anonymous=False)
    people: set[tuple] = set()
    amount = 0
    for donor_id, name, project_id, list_id, year, value in rows.values_list(
        "donor_id", "donor_name", "project_id", "annual_list_id", "year", "amount"
    ):
        people.add((donor_id or name.strip(), project_id, list_id, year))
        amount += value
    count = len(people) + (summary["small_individual_count"] if summary else 0)
    amount += summary["small_individual_amount"] if summary else 0
    return {"count": count, "amount": amount} if count else None


def agency_donations(org: Organization) -> dict | None:
    """「另有政府機關 N 筆，合計 X 元」（LK-335）：排行拿掉的那些。範圍同 corporate_ranking（近 5 年、具名、沒被隱藏）；
    名稱夾著個人的已經算在 individual_donations，不重複算；名稱被遮住的機關算在這裡，不算進 masked_donations。沒有是 None。"""
    agencies = org.donations.filter(agency_q("donor__name_key"))
    agg = ranked_donations(_named_donations(agencies)).aggregate(count=Count("id"), amount=Sum("amount"))
    return {"count": agg["count"], "amount": agg["amount"] or 0} if agg["count"] else None


def masked_donations(org: Organization) -> dict | None:
    """「另有名稱被遮住的企業與團體捐款 N 筆，合計 X 元」（LK-332）：近 5 年、具名，排行裡列不出名稱的那些。
    夾著個人的已算在 individual_donations、帶銀行帳號的寫「匿名」，政府機關算在 agency_donations（LK-335），都不重複算進來。"""
    agg = (
        ranked_donations(org.donations.filter(donor__kind__in=Donor.PUBLIC_KINDS, donor__name_masked=True))
        .exclude(hidden_name_q("donor__name")).exclude(agency_q("donor__name_key"))
        .aggregate(count=Count("id"), amount=Sum("amount"))
    )
    return agg if agg["count"] else None


def dated_q(prefix: str = "") -> Q:
    """畫進年度趨勢、算「持續幾年」「最近一次」的捐款（LK-38）：有日期、落在近 5 年的西元年、不晚於今天。
    日期在今天之後的多半是清冊打錯（本機看過 2028、2055 年），照算總額與排名，但不畫進年度、不當成最近一次。"""
    today = period.today()
    return Q(**{f"{prefix}donated_on__gte": period.window_start(), f"{prefix}donated_on__lte": today})


def year_q(prefix: str = "") -> Q:
    """算得出是哪一年的捐款：有日期的（dated_q），或財團法人年度清冊只有年度的（LK-48）。"""
    return dated_q(prefix) | Q(**{f"{prefix}year__isnull": False})


def roc_year(prefix: str = ""):
    """捐款的民國年度：年度清冊用清冊年度，其他用捐款日期。"""
    return Coalesce(F(f"{prefix}year"), ExtractYear(f"{prefix}donated_on") - 1911, output_field=IntegerField())


# 捐款企業頁給搜尋引擎收錄、列進網站地圖的門檻（LK-305）：近 5 年總額（public_donors 的 total，不含政策性捐助）
# 滿 5 萬元。未滿的頁照樣開放瀏覽與站內連結，只是 noindex 而且不進網站地圖。使用者 2026-12-20 決定。
INDEX_MIN_TOTAL = 50_000


def indexable_q() -> Q:
    """搭配 public_donors() 的 annotate（total）使用。"""
    return Q(total__gte=INDEX_MIN_TOTAL)


def is_indexable(donor: Donor) -> bool:
    """public_donors() 取出的一筆是否收錄；同 indexable_q。"""
    return (getattr(donor, "total", 0) or 0) >= INDEX_MIN_TOTAL


def public_kind_donors() -> QuerySet[Donor]:
    """名稱可以公開的企業與團體，不管有沒有捐款：不含個人、政府機關、隱藏的、名稱被遮住或夾著個人的。"""
    qs = Donor.objects.filter(kind__in=Donor.PUBLIC_KINDS, hidden=False, name_masked=False)
    return qs.exclude(hidden_name_q("name")).exclude(agency_q("name_key"))


def public_donors(include_policy: bool = False, with_pages: bool = False) -> QuerySet[Donor]:
    """公開的企業與團體（不含政府機關，LK-335），標上近 5 年的總額、筆數、組織數、支持年數、最近一次。

    政策性捐助（LK-144，見 policy_funding）預設不算進這些數字，只捐政策性捐助的也不在結果裡；
    include_policy=True（排行的「含政策性捐助」切換）才全部算。
    with_pages=True：有企業頁的全部捐款人——只捐政策性捐助的也有頁面（數字照樣不含政策性捐助）。
    policy_total、policy_count 一律標上：企業頁寫「不含政策性捐助 X 元」用。
    """
    in_window = period.donation_q("donations__")
    counted = in_window if include_policy else in_window & policy_funding.general_q("donations__")
    policy = in_window & policy_funding.q("donations__")
    dated = counted & dated_q("donations__")
    yeared = counted & year_q("donations__")
    qs = public_kind_donors().annotate(
        total=Coalesce(Sum("donations__amount", filter=counted), 0),
        donation_count=Count("donations", filter=counted, distinct=True),
        org_count=Count("donations__organization", filter=counted, distinct=True),
        active_year_count=Count(roc_year("donations__"), filter=yeared, distinct=True),
        last_donated_on=Max("donations__donated_on", filter=dated),
        policy_total=Coalesce(Sum("donations__amount", filter=policy), 0),
        policy_count=Count("donations", filter=policy, distinct=True),
    )
    if with_pages:
        return qs.filter(Q(donation_count__gt=0) | Q(policy_count__gt=0))
    return qs.filter(donation_count__gt=0)


def _counted(donor: Donor) -> QuerySet[Donation]:
    """企業頁的總額、概況、趨勢、領域都算這些：近 5 年、不含政策性捐助（LK-144）。"""
    return donor.donations.filter(period.donation_q()).filter(policy_funding.general_q())


def _dated(donor: Donor) -> QuerySet[Donation]:
    return _counted(donor).filter(dated_q())


def _yeared(donor: Donor) -> QuerySet[Donation]:
    """畫年度趨勢、算「持續幾年」用：有日期的加上年度清冊的，標上民國年度 y。"""
    return _counted(donor).filter(year_q()).annotate(y=roc_year())


def donor_rank(donor: Donor) -> dict:
    """同類（企業比企業、團體比團體）依近 5 年總額排名；同額同名次（比自己多的人數 + 1）。
    只捐政策性捐助的不在排行裡（LK-144）：rank 是 None。"""
    peers = public_donors().filter(kind=donor.kind)
    total = getattr(donor, "total", None)
    if total is None:
        total = _counted(donor).aggregate(t=Sum("amount"))["t"] or 0
    if not _counted(donor).exists():
        return {"rank": None, "rank_of": peers.count()}
    return {"rank": peers.filter(total__gt=total).count() + 1, "rank_of": peers.count()}


def donor_yearly(donor: Donor) -> list[dict]:
    """近 5 年每年（民國）捐款總額、捐給幾個組織、幾筆；沒有捐款的年度補 0。"""
    rows = {
        r["y"]: r
        for r in _yeared(donor)
        .values("y")
        .annotate(total=Sum("amount"), org_count=Count("organization", distinct=True), count=Count("id"))
    }
    this_year = period.today().year - 1911
    out = []
    for y in range(period.since_roc_year(), this_year + 1):
        r = rows.get(y)
        out.append(
            {"year": y, "total": r["total"] if r else 0, "org_count": r["org_count"] if r else 0, "count": r["count"] if r else 0}
        )
    return out


def donor_overview(donor: Donor) -> dict:
    agg = _dated(donor).aggregate(first=Min("donated_on"), last=Max("donated_on"))
    biggest = _counted(donor).aggregate(m=Max("amount"))["m"]
    years = sorted(set(_yeared(donor).values_list("y", flat=True)))
    return {
        **donor_rank(donor),
        "active_years": years,
        "first_donated_on": agg["first"],
        "last_donated_on": agg["last"],
        "max_donation": biggest or 0,
        "yearly": donor_yearly(donor),
    }


def donor_by_org(donor: Donor) -> list[dict]:
    """捐給哪些組織：政策性捐助的受贈單位也列（標 policy），排在一般捐款後面（LK-144）。"""
    rows = list(
        donor.donations.filter(period.donation_q())
        .values("organization_id", "organization__ubn", "organization__name", "organization__policy_funding")
        .annotate(total=Sum("amount"), count=Count("id"))
        .order_by("-total", "organization__name")
    )
    org_ids = [r["organization_id"] for r in rows]
    rows.sort(key=lambda r: r["organization__policy_funding"])  # 穩定排序：同一組內照金額
    years: dict[int, set[int]] = {}
    yeared = donor.donations.filter(period.donation_q()).filter(year_q()).annotate(y=roc_year())
    for org_id, y in yeared.values_list("organization_id", "y"):
        years.setdefault(org_id, set()).add(y)
    # 跟組織頁頁首同口徑（LK-57）：近 5 年一般＋任何時期重大，輕微不算
    # 重大的另外數（LK-284，同 scoring.with_penalty_count 的 penalty_major_count）：前台只有重大才用紅字
    penalties = {
        org_id: (n, major)
        for org_id, n, major in Penalty.objects.filter(scoring.penalty_shown_q(), organization_id__in=org_ids)
        .values("organization_id")
        .annotate(n=Count("id"), major=Count("id", filter=Q(level=Penalty.Level.MAJOR)))
        .values_list("organization_id", "n", "major")
    }
    return [
        {
            "ubn": r["organization__ubn"], "name": r["organization__name"], "total": r["total"], "count": r["count"],
            "years": sorted(years.get(r["organization_id"], ())),
            "penalty_count": penalties.get(r["organization_id"], (0, 0))[0],
            "penalty_major_count": penalties.get(r["organization_id"], (0, 0))[1],
            "policy": r["organization__policy_funding"],
        }
        for r in rows
    ]


def donor_disasters(donor: Donor) -> dict | None:
    """災害捐款（LK-113）：捐進政府賑災專戶的錢，受款方不是組織，所以跟上面的捐款總額、排名、年度趨勢分開算、分開列。
    只算近 5 年（有日期的；爬蟲已丟掉沒日期與 5 年以前的）。沒有就回 None。"""
    qs = DisasterDonation.objects.filter(donor=donor, donated_on__gte=period.window_start())
    agg = qs.aggregate(total=Sum("amount"), count=Count("id"))
    if not agg["count"]:
        return None
    campaigns = (
        qs.values("campaign", "recipient")
        .annotate(total=Sum("amount"), count=Count("id"), last_donated_on=Max("donated_on"))
        .order_by("-total", "campaign")
    )
    sources = [
        {"name": name, "url": relief.INDEX if name == relief.SOURCE_NAME else ""}
        for name in sorted(set(qs.values_list("source_name", flat=True)))
    ]
    return {"total": agg["total"] or 0, "count": agg["count"], "campaigns": list(campaigns), "sources": sources}


PARTNER_LABEL = "AI 從組織公開資料整理"


def visible_partners(qs: QuerySet[OrgPartner]) -> QuerySet[OrgPartner]:
    """企業與基金會夥伴前台看得到的（LK-115）：組織頁與捐款人頁都走這裡。"""
    return (qs.filter(hidden=False, kind__in=Donor.PUBLIC_KINDS).exclude(donor__hidden=True)
            .exclude(donor__kind=Donor.Kind.INDIVIDUAL).exclude(hidden_name_q("donor__name"))
            .exclude(hidden_name_q("name")).exclude(hidden_name_q("display_name"))
            .filter(Q(year__isnull=True) | Q(year__gte=period.since_roc_year())))


def _partner_rows(qs: QuerySet[OrgPartner]) -> list[OrgPartner]:
    return list(visible_partners(qs).select_related("organization", "donation")
                .order_by(F("year").desc(nulls_last=True), "display_name", "id"))


def org_partners(org: Organization) -> dict | None:
    """組織頁「誰捐給他」的「企業與基金會夥伴」：同一位夥伴併成一列（年度、出處合在一起）。
    counted＝有一筆算進捐款（有金額、有年度）；沒有金額的只是夥伴，不算捐款金額與筆數。"""
    rows = _partner_rows(org.partners.all())
    if not rows:
        return None
    pages = set(public_donors(with_pages=True).filter(id__in={p.donor_id for p in rows if p.donor_id}).values_list("id", flat=True))
    orgs = set(Organization.objects.filter(ubn__in={p.ubn for p in rows if p.kind == Donor.Kind.GROUP and p.ubn})
               .values_list("ubn", flat=True))
    labels, relations = dict(Donor.Kind.choices), dict(OrgPartner.Relation.choices)
    merged: dict[str, dict] = {}
    for p in rows:
        key = p.ubn or p.display_name
        m = merged.get(key)
        if m is None:
            m = merged[key] = {
                "name": p.display_name, "original_names": [], "kind": p.kind, "kind_label": labels[p.kind],
                "donor_id": p.donor_id if p.donor_id in pages else None,
                "org_ubn": p.ubn if p.ubn in orgs and p.ubn != org.ubn else None,
                "relations": [], "years": [], "amounts": [], "sources": [],
            }
        if p.name != p.display_name and p.name not in m["original_names"]:
            m["original_names"].append(p.name)
        if relations[p.relation] not in m["relations"]:
            m["relations"].append(relations[p.relation])
        if p.year and p.year not in m["years"]:
            m["years"].append(p.year)
        if p.amount_text:
            m["amounts"].append({"year": p.year, "amount": p.amount, "amount_text": p.amount_text,
                                 "counted": p.donation_id is not None, "same_as_other": p.same_as_other})
        src = {"url": p.source_url, "kind": p.source_kind, "title": p.source_title}
        if src not in m["sources"]:
            m["sources"].append(src)
    fetched = [p.fetched_on for p in rows if p.fetched_on]
    return {"label": PARTNER_LABEL, "partners": list(merged.values()),
            "fetched_on": max(fetched).isoformat() if fetched else None}


def donor_partner_orgs(donor: Donor) -> list[dict]:
    """捐款人頁「它支持的組織」（LK-115）：組織自己寫出的夥伴關係，每個組織一列。"""
    relations = dict(OrgPartner.Relation.choices)
    out: dict[int, dict] = {}
    for p in _partner_rows(donor.partnerships.all()):
        m = out.setdefault(p.organization_id, {"ubn": p.organization.ubn, "name": p.organization.name,
                                               "relations": [], "years": [], "sources": []})
        if relations[p.relation] not in m["relations"]:
            m["relations"].append(relations[p.relation])
        if p.year and p.year not in m["years"]:
            m["years"].append(p.year)
        if p.source_url not in m["sources"]:
            m["sources"].append(p.source_url)
    return [{**m, "label": PARTNER_LABEL} for m in out.values()]
