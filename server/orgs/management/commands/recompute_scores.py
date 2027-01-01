from django.core.management.base import BaseCommand

from orgs import annual_lists, donor_rules, scoring
from orgs.models import Donor


class Command(BaseCommand):
    help = "重算所有組織的揭露層級與近 5 年公開募款（「近五年」會隨日期移動，建議每天跑一次）"

    def handle(self, *args, **opts):
        self.stdout.write(f"捐款人名稱是不是被遮住：改了 {donor_rules.refresh_name_masked(Donor)} 位（LK-332）")
        self.stdout.write(f"年度清冊與每月徵信去重：共 {annual_lists.mark_all_duplicates()} 筆標成重複（LK-133）")
        self.stdout.write(f"已更新 {scoring.recompute()} 個組織的揭露層級")
