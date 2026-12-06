"""政治人物名冊的同步與查詢（LK-227）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import replace

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from npofile_crawler import politicians as pc

from .models import Politician


@transaction.atomic
def store(people: Iterable[pc.Person]) -> Counter:
    """寫入這次抓到的名冊：新的建立、舊的更新政黨、身分狀態與時間；這次沒抓到、原本在名冊上的標成不在名冊上（不刪）。

    抓到的人數是 0 時什麼都不改（來源壞掉不該把整份名冊清空）。
    LK-231：政治獻金申報建的人（from_funds）剛好跟名冊上這筆同身分、同屆、同地區、同名時，轉成名冊這筆
    （from_funds、label 清掉，稱呼改照身分算），不另建一筆。
    """
    now = timezone.now()
    stats: Counter = Counter()
    seen: set[int] = set()
    people = list({(p.role, p.term, p.area, p.name): p for p in people}.values())
    if not people:
        stats["skipped_empty"] = 1
        return stats
    for p in people:
        obj, created = Politician.objects.get_or_create(
            role=p.role, term=p.term, area=p.area, name=p.name,
            defaults={"party": p.party, "source_url": p.source_url, "last_seen": now, "standing": p.standing},
        )
        if not created:
            stats["from_funds_merged"] += obj.from_funds
            obj.party, obj.source_url, obj.last_seen, obj.in_office = p.party, p.source_url, now, True
            obj.standing, obj.from_funds, obj.label = p.standing, False, ""
            obj.save(update_fields=["party", "source_url", "last_seen", "in_office", "standing", "from_funds", "label"])
        seen.add(obj.pk)
        stats["created" if created else "updated"] += 1
        stats[p.role] += 1
        stats[p.standing] += 1
    stats["left"] = Politician.objects.filter(in_office=True, from_funds=False).exclude(pk__in=seen).update(in_office=False)
    return stats


def roster() -> dict[str, list[tuple[int, pc.Person]]]:
    """新聞比對用：姓名 → [(名冊 id, Person)]；沒隱藏的人。

    LK-231 起含前任與參選人；LK-237 起也含政治獻金申報建檔的人（from_funds，不在名冊上）。
    建檔的人排最後：同一個人（同名、同身分、同縣市）名冊上也有時，新聞一律連到名冊那筆
    （pc.best 依身分狀態排，空字串排在現任、前任、參選人之後）。同名不同人照 pc.pick 的規則，分不出就不收。
    """
    out: dict[str, list[tuple[int, pc.Person]]] = defaultdict(list)
    qs = Politician.objects.filter(Q(in_office=True, from_funds=False) | Q(from_funds=True), hidden=False)
    for obj in qs:
        p = person(obj)
        out[obj.name].append((obj.pk, replace(p, standing="") if obj.from_funds else p))
    return dict(out)


def person(obj: Politician) -> pc.Person:
    return pc.Person(obj.name, obj.role, obj.area, obj.party, obj.term, obj.source_url, obj.standing)


def public(politician: Politician) -> dict:
    """前台用的基本資料（組織頁連結、政治人物頁）。"""
    return {"id": politician.pk, "name": politician.name, "title": politician.title, "role": politician.role,
            "area": politician.area, "party": politician.party,
            # LK-231：現任／前任／參選人；政治獻金申報建檔的人不在名冊上，沒有這個狀態
            "standing": "" if politician.from_funds else politician.standing}
