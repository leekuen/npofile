"""政治人物名冊的同步與查詢（LK-227）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable

from django.db import transaction
from django.utils import timezone
from npofile_crawler import politicians as pc

from .models import Politician


@transaction.atomic
def store(people: Iterable[pc.Person]) -> Counter:
    """寫入這次抓到的名冊：新的建立、舊的更新政黨與時間；這次沒抓到、原本在名冊上的標成不在名冊上（不刪）。

    抓到的人數是 0 時什麼都不改（來源壞掉不該把整份名冊清空）。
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
            defaults={"party": p.party, "source_url": p.source_url, "last_seen": now},
        )
        if not created:
            obj.party, obj.source_url, obj.last_seen, obj.in_office = p.party, p.source_url, now, True
            obj.save(update_fields=["party", "source_url", "last_seen", "in_office"])
        seen.add(obj.pk)
        stats["created" if created else "updated"] += 1
        stats[p.role] += 1
    stats["left"] = Politician.objects.filter(in_office=True).exclude(pk__in=seen).update(in_office=False)
    return stats


def roster() -> dict[str, list[tuple[int, pc.Person]]]:
    """新聞比對用：姓名 → [(名冊 id, Person)]；只有在名冊上、沒隱藏的人。"""
    out: dict[str, list[tuple[int, pc.Person]]] = defaultdict(list)
    for obj in Politician.objects.filter(in_office=True, hidden=False):
        out[obj.name].append((obj.pk, pc.Person(obj.name, obj.role, obj.area, obj.party, obj.term, obj.source_url)))
    return dict(out)


def public(politician: Politician) -> dict:
    """前台用的基本資料（組織頁連結、政治人物頁）。"""
    return {"id": politician.pk, "name": politician.name, "title": politician.title, "role": politician.role,
            "area": politician.area, "party": politician.party}
