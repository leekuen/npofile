from django.core.management.base import BaseCommand
from django.db import transaction
from npofile_crawler.donors import ANONYMOUS, INDIVIDUAL, classify

from orgs.models import Donor

HIDE, REVIEW = "hide", "review"
LABELS = {**dict(Donor.Kind.choices), HIDE: "隱藏"}


def decide(name: str, kind: str, hidden: bool, kind_manual: bool) -> str | None:
    """這一位要怎麼處理：回新的類型、HIDE（隱藏）、REVIEW（只列出、不改），或 None（不用動）。

    只有目前是個人的才會改。名稱規則回「個人」多半只是認不出來，不是「這是人」的證據；企業與團體的類型是匯入時
    靠稅籍名冊、官網夥伴比對、公開資訊觀測站公告決定的，照名稱重判會把真公司改成個人（LK-339）。"""
    if kind_manual:
        return None
    new = classify(name)
    if new == ANONYMOUS:
        if hidden:
            return None
        return HIDE if kind == INDIVIDUAL else REVIEW
    if new == kind:
        return None
    return new if kind == INDIVIDUAL else REVIEW


class Command(BaseCommand):
    help = ("分類規則改了之後，列出哪些捐款人會改類型。預設只列出；加 --apply 才寫入，正式站要先把名單給使用者看過同意。"
            "只會改目前是個人的：看得出是企業或團體就改類型，匿名或平台彙總的改成隱藏（金額併入匿名）。"
            "企業與團體不動，規則看法不同的列在「待人工確認」；管理員指定過類型的不動也不列")

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="真的寫入（不加只列出）")

    def handle(self, *args, apply, **opts):
        changes, review = [], []
        rows = Donor.objects.order_by("pk").values_list("pk", "name", "kind", "hidden", "kind_manual")
        for pk, name, kind, hidden, manual in rows.iterator():
            action = decide(name, kind, hidden, manual)
            if action == REVIEW:
                review.append((pk, name, kind))
            elif action:
                changes.append((pk, name, action))

        for pk, name, action in changes:
            self.stdout.write(f"個人 → {LABELS[action]}\t{pk}\t{name}")
        if review:
            self.stdout.write(f"待人工確認 {len(review)} 位（名稱規則看法不同，這支指令不會改；真的分錯就到後台改類型）：")
            for pk, name, kind in review:
                self.stdout.write(f"{LABELS.get(kind, kind)}\t{pk}\t{name}")

        hide = sum(action == HIDE for _pk, _name, action in changes)
        counts = f"{len(changes) - hide} 位改類型、{hide} 位隱藏"
        if not apply:
            self.stdout.write(f"（試算，沒有寫入）會有 {counts}；加 --apply 才寫入")
            return
        done = 0
        with transaction.atomic():
            for pk, _name, action in changes:
                # 列名單到寫入之間，管理員可能剛好在後台改了：只寫還是「個人、沒有人工指定」的
                still = Donor.objects.filter(pk=pk, kind=INDIVIDUAL, kind_manual=False)
                done += still.update(**({"hidden": True} if action == HIDE else {"kind": action}))
        self.stdout.write(f"已寫入 {done} 位（預計 {counts}）")
