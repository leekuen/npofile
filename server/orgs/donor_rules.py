"""捐款人的可見規則只寫在這裡（口徑見 tickets/LK-06）：組織頁、捐款企業排行與內頁都讀這支。

- 企業、團體：未隱藏就公開，有跨組織頁面。
- 個人：姓名任何地方都不對外輸出（LK-281）——組織頁只給「個人捐款 N 人次、合計 X 元」，明細不列那幾筆；
  資料庫照存、後台查得到。名稱裡夾著個人的企業或團體（「某公司+王某某先生」）也當個人，見 PERSON_IN_NAME。
- 名稱裡帶銀行帳號的（「不具名捐贈(某某銀行000/帳號)」，LK-286）：不公開捐款人頁、不進排行，逐筆明細寫「匿名」。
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
from npofile_crawler.donors import COMMON_SURNAMES

from . import period, policy_funding, scoring
from .models import DisasterDonation, Donation, Donor, DonorListSummary, Organization, OrgPartner, Penalty

RANKING_SIZE = 20

# 名稱裡夾著個人（LK-281）。這條式子資料庫（PostgreSQL、SQLite）與 Python 共用，只用兩邊都認得的寫法。
# 一、帶稱謂：稱謂在結尾，或後面接空白、括號、分隔符號（「蔡棋清先生教育基金會」是基金會名稱，不算）
# 二、用 / + & 串著一段人名（常見姓氏開頭的 2～3 個中文字）：「王某某/大明股份有限公司」
_PERSON_PART = f"[{COMMON_SURNAMES}][一-鿿]{{1,2}}"
PERSON_IN_NAME = (
    r"(先生|小姐|女士|夫婦|伉儷)($|[ ()/+&、,])"
    f"|^{_PERSON_PART} ?[/+&]"
    f"|[/+&] ?{_PERSON_PART}($|[/+&(])"
    # 三、人名後面直接括號寫銀行帳號：「王某某(某某銀行000/…)」
    rf"|^{_PERSON_PART} ?\([^()]*銀行"
)
_PERSON_IN_NAME_RE = re.compile(PERSON_IN_NAME)


def names_a_person(name: str) -> bool:
    return bool(_PERSON_IN_NAME_RE.search(name or ""))


# 名稱裡帶銀行帳號（LK-286）：「銀行代碼 3 碼/帳號 10 碼以上」，或「帳號、帳戶」後面接 8 碼以上
ACCOUNT_IN_NAME = r"[0-9]{3}/[0-9]{10,}|(帳號|帳戶)[^0-9]{0,4}[0-9]{8,}"
_ACCOUNT_IN_NAME_RE = re.compile(ACCOUNT_IN_NAME)


def has_account_number(name: str) -> bool:
    return bool(_ACCOUNT_IN_NAME_RE.search(name or ""))


# 名稱不能對外寫出來的：夾著個人，或帶銀行帳號
HIDDEN_NAME = f"{PERSON_IN_NAME}|{ACCOUNT_IN_NAME}"


def public_donations(qs: QuerySet[Donation]) -> QuerySet[Donation]:
    """可以寫出捐款人名稱的逐筆：企業與團體，且名稱裡沒有夾著個人（LK-281）、沒有銀行帳號（LK-286）。"""
    return qs.filter(donor__kind__in=Donor.PUBLIC_KINDS).exclude(donor__name__regex=HIDDEN_NAME)


def _person_donation_q() -> Q:
    """個人的捐款：捐款人是個人、名稱夾著個人，或管理員手動輸入、沒連到捐款人但有填名字的。"""
    return (
        Q(donor__kind=Donor.Kind.INDIVIDUAL)
        | Q(donor__name__regex=PERSON_IN_NAME)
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


def public_donors(include_policy: bool = False, with_pages: bool = False) -> QuerySet[Donor]:
    """公開的企業與團體，標上近 5 年的總額、筆數、組織數、支持年數、最近一次。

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
    qs = Donor.objects.filter(kind__in=Donor.PUBLIC_KINDS, hidden=False).exclude(name__regex=HIDDEN_NAME).annotate(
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
            .exclude(donor__kind=Donor.Kind.INDIVIDUAL).exclude(donor__name__regex=HIDDEN_NAME)
            .exclude(name__regex=HIDDEN_NAME).exclude(display_name__regex=HIDDEN_NAME)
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
