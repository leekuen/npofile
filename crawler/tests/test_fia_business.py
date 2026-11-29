"""財政部營業(稅籍)登記裡的財團法人、社團法人（LK-62）。"""

import io
import unittest
import zipfile

from npofile_crawler import fia_business as fb

HEADER = "營業地址,統一編號,總機構統一編號,營業人名稱,資本額,設立日期,組織別名稱,使用統一發票,行業代號,名稱"


def line(ubn, name, hq="", kind="其他", addr="臺北市信義區基隆路一段３３３號"):
    return f'"{addr}",{ubn},{hq},"{name}",1000,0900329,{kind},Y,889900,其他'


ROWS = [
    line("17147788", "財團法人國巨基金會", addr="新北市新店區寶橋路２３３―１號"),
    line("57940171", "財團法人中鋼集團教育基金會", addr="高雄市小港區中鋼路１號"),
    line("11111111", "國巨股份有限公司"),                                   # 不是法人
    line("22222222", "財團法人國巨基金會台中分處", hq="17147788"),            # 分支
    line("33333333", "社團法人某某協進會會員王小明（２０）", kind="獨資"),     # 個人獨資
    line("44444444", "安泰長照社團法人附設南投縣私立朝日社區長照機構"),        # 附設單位
    line("55555555", "財團法人保康基金會營業部"),                            # 營業部（上層不在站上）
    line("66666666", "財團法人喜憨兒社會福利基金會中山店"),                  # 門市（上層在站上）
    line("77777777", "財團法人喜憨兒社會福利基金會"),                        # 同一個組織的另一個統編
    line("88888888", "財團法人已收錄基金會"),                                # 統編已在站上
    line("99999999", "財團法人中國兒童福利社"),                              # 名稱剛好以「福利社」結尾的組織要收
]
SITE = [("12345678", "財團法人喜憨兒社會福利基金會"), ("88888888", "財團法人已收錄基金會")]


def zipped(lines) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("BGMOPEN1.csv", ("﻿" + "\n".join([HEADER, "29-NOV-26,,,,,,,,,", *lines]) + "\n").encode("utf-8"))
    return buf.getvalue()


class FiaBusinessTests(unittest.TestCase):
    def items(self, orgs=SITE):
        return list(fb.to_items(fb.csv_rows(zipped(ROWS)), orgs))

    def test_keeps_only_standalone_foundations_and_associations(self):
        got = {i.ubn: i.data["name"] for i in self.items()}
        self.assertEqual(got, {
            "17147788": "財團法人國巨基金會",
            "57940171": "財團法人中鋼集團教育基金會",
            "99999999": "財團法人中國兒童福利社",
        })

    def test_city_from_address(self):
        cities = {i.ubn: i.data["city"] for i in self.items()}
        self.assertEqual((cities["17147788"], cities["57940171"]), ("新北市", "高雄市"))
        self.assertEqual(fb.city_of("臺北縣板橋市文化路"), "新北市")

    def test_branch_of_another_new_org_is_skipped(self):
        rows = [line("17147788", "財團法人國巨基金會"), line("10000001", "財團法人國巨基金會高雄辦事處")]
        got = [i.ubn for i in fb.to_items(fb.csv_rows(zipped(rows)), [])]
        self.assertEqual(got, ["17147788"])

    def test_limit(self):
        self.assertEqual(len(list(fb.to_items(fb.csv_rows(zipped(ROWS)), SITE, limit=1))), 1)


if __name__ == "__main__":
    unittest.main()
