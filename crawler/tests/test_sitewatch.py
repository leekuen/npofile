"""官網換人的判斷規則（LK-317）：案例的標題與字樣取自 2026-12-25 掃到的真實網站。不連網。"""

import socket
import ssl
import unittest
from unittest import mock

import httpcore
import httpx

from npofile_crawler import sitewatch as w

FILL = "這裡是一段足夠長的中文內文，用來代表首頁上一般的介紹文字，介紹產品與服務的內容，歡迎大家參考使用。"


def page(title="", body=FILL, status=200, final="https://npo.org.tw/", extra=""):
    return w.Page(status, final, f"<html><head><title>{title}</title>{extra}</head><body>{body}</body></html>")


def judge(p, name="社團法人台灣愛田關懷協會", aliases=(), site="https://npo.org.tw/"):
    return w.judge(p, site, name, aliases)


class JudgeTests(unittest.TestCase):
    def test_gambling_site(self):
        v = judge(page("富華娛樂城資訊指南", "娛樂城 百家樂 老虎機 " + FILL))
        self.assertEqual(v.kind, w.SUSPECT)
        self.assertIn("娛樂城", v.reason)

    def test_parked_and_blocked_pages(self):
        for p in (page("baby-center.org.tw", "Buy this domain. baby-center.org.tw may be for sale"),
                  page("此網域已經遭到封鎖", "This Domain Has Been Suspended", status=404),
                  page("", '<script>window.location.href="/lander"</script>')):
            self.assertEqual(judge(p).kind, w.SUSPECT, p.html)

    def test_other_content_is_review(self):
        self.assertEqual(judge(page("喜力昂產品資訊｜規格、包裝與常見問題")).kind, w.REVIEW)
        self.assertEqual(judge(page("年度報告", FILL + "会员注册")).kind, w.REVIEW, "只出現一次不算")

    def test_foreign_gambling_words(self):
        for title, body in (("6686体育 - 球迷互动", "一起看球"), ("首页-天富注册", "天富注册 登录"), ("KASKUSTOTO | Platform", "situs KASKUSTOTO")):
            self.assertEqual(judge(page(title, FILL + body)).kind, w.SUSPECT, title)
        # 有組織名稱的簡體版頁面不受影響
        self.assertEqual(judge(page("臺灣愛田關懷協會", FILL + "体育 注册 " * 20)).kind, w.OK)

    def test_keyword_alone_is_not_enough(self):
        """都市改革組織在談博弈政策：有名稱，字樣 5 次不列；被植入廣告的（承霖）次數多很多，列為待看。"""
        name = "社團法人中華民國專業者都市改革組織"
        self.assertEqual(judge(page("OURs都市改革組織", FILL + "博弈" * 5), name).kind, w.OK)
        v = judge(page("財團法人承霖慈善基金會", FILL + " casino" * 12), "財團法人承霖慈善基金會")
        self.assertEqual((v.kind, v.named), (w.REVIEW, True))

    def test_name_written_differently(self):
        """樂扶、香園：登記名多了「慈善事業」，官網寫簡稱；頁面有一次博弈字樣也不能判成換人。"""
        for name, title in (("財團法人台南市樂扶社會福利慈善事業基金會", "財團法人台南市樂扶社會福利基金會"),
                            ("財團法人香園社會福利基金會", "香園基金會")):
            self.assertEqual(judge(page(title, FILL + "博弈"), name).kind, w.OK, name)

    def test_name_in_alt_alias_and_tai(self):
        self.assertEqual(judge(page("", FILL + '<img alt="臺灣愛田關懷協會">')).kind, w.OK)
        self.assertEqual(judge(page("YMCA Changhua"), "社團法人彰化縣基督教青年會", ["YMCA"]).kind, w.OK)
        # 英文縮寫只看畫面上的字，出現在程式碼裡不算
        self.assertEqual(judge(page("x", FILL + "<script>var ymca=1</script>"), "社團法人彰化縣基督教青年會", ["YMCA"]).kind, w.REVIEW)

    def test_footer_words_do_not_park_a_normal_site(self):
        self.assertEqual(judge(page("好產品", FILL * 80 + "this domain is registered")).kind, w.REVIEW)

    def test_unreadable(self):
        for p in (page("Not Found", status=404), page("娛樂城 百家樂", status=403), page("", "Loading"),
                  page("正在確認你是不是機器人！"), page("CrowdSec Challenge"), page("Making sure you're not a bot!"), w.Page(error=w.UNREADABLE, note="逾時")):
            self.assertEqual(judge(p).kind, w.UNREADABLE, p.html)

    def test_moved_is_noted(self):
        self.assertIn("other.com", judge(page("別的網站", final="https://www.other.com/")).reason)


class NameNotFoundTests(unittest.TestCase):
    def error(self, errno, host="npo.org.tw"):
        try:
            try:
                raise socket.gaierror(errno, "x")
            except socket.gaierror as e:
                raise httpcore.ConnectError("找不到主機") from e
        except httpcore.ConnectError as e:
            err = httpx.ConnectError("找不到主機", request=httpx.Request("GET", f"https://{host}/"))
            err.__cause__ = e
            return err

    def test_only_missing_name_counts(self):
        site = "https://npo.org.tw/"
        self.assertTrue(w.name_not_found(self.error(socket.EAI_NONAME), site))
        self.assertFalse(w.name_not_found(self.error(getattr(socket, "EAI_AGAIN", -3)), site))
        self.assertFalse(w.name_not_found(self.error(socket.EAI_NONAME, "elsewhere.com"), site), "轉去的網域不存在不算")
        self.assertFalse(w.name_not_found(httpx.ConnectTimeout("逾時"), site))


class ReadTests(unittest.TestCase):
    def test_bad_certificate_is_read_again_without_verifying(self):
        """封鎖頁常用自簽憑證：第一次讀不到，改用不驗證憑證的連線再讀。"""
        made = []

        class Client:
            def __init__(self, verify_tls=True, **kw):
                self.verify = verify_tls
                made.append(verify_tls)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def get(self, url, **kw):
                if self.verify:
                    raise httpx.ConnectError("x") from ssl.SSLCertVerificationError("self-signed")
                return httpx.Response(200, html="<title>此網域已經遭到封鎖</title>", request=httpx.Request("GET", url))

        with mock.patch.object(w, "PoliteClient", Client):
            [(url, p)] = w.read_all(["https://npo.org.tw/"])
        self.assertEqual((made, judge(p).kind), ([True, False], w.SUSPECT))

    def test_decode_meta_big5(self):
        html = '<meta charset="big5"><title>台北市醫師公會</title>'.encode("big5")
        self.assertIn("醫師公會", w._decode(httpx.Response(200, content=html, headers={"content-type": "text/html"})))

    def test_error_page_body_is_read(self):
        class Client:
            def get(self, url, **kw):
                req = httpx.Request("GET", url)
                resp = httpx.Response(404, text="<title>此網域已經遭到封鎖</title>", headers={"content-type": "text/html"}, request=req)
                raise httpx.HTTPStatusError("404", request=req, response=resp)

        p = w.read_home(Client(), "https://npo.org.tw/")
        self.assertEqual((p.status, p.error), (404, ""))
        self.assertEqual(judge(p).kind, w.SUSPECT)
