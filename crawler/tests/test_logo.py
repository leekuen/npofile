"""組織官網標誌（LK-68）：挑選順序、太小的 favicon 不用、活動照片型 og:image 不用、縮圖。不連網。"""

import base64
import io
import random
import unittest

from PIL import Image

from npofile_crawler import logo

from http_fakes import http_error

SITE = "https://npo.example.org/"


def png(w, h, color=(20, 90, 160, 255), mode="RGBA"):
    img = Image.new(mode, (w, h), color if mode == "RGBA" else color[:3])
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def photo(w, h, seed=1):
    """顏色很多的圖（模擬活動照片）"""
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h))
    img.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(w * h)])
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


def illustration(w=256, h=256, n=70):
    """顏色不多但也不少的平塗插畫（模擬主視覺）：n 種顏色的色塊"""
    img = Image.new("RGB", (w, h))
    side = 32
    for i in range((w // side) * (h // side)):
        c = i % n
        color = ((c * 37) % 256 & 0xF0, (c * 91) % 256 & 0xF0, (c * 53) % 256 & 0xF0)
        img.paste(color, ((i % (w // side)) * side, (i // (w // side)) * side, (i % (w // side) + 1) * side, (i // (w // side) + 1) * side))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def ico(size):
    buf = io.BytesIO()
    Image.new("RGBA", (size, size), (200, 30, 30, 255)).save(buf, "ICO", sizes=[(size, size)])
    return buf.getvalue()


class FakeResponse:
    def __init__(self, url, content=b"", text="", ctype=""):
        self.url = url
        self.content = content
        self.text = text
        self.headers = {"content-type": ctype or ("text/html" if text else "image/png")}


class FakeClient:
    def __init__(self, pages=None, files=None, robots=""):
        self.pages = pages or {}
        self.files = files or {}
        self.robots = robots
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        if url.endswith("/robots.txt"):
            if not self.robots:
                raise http_error(url)
            return FakeResponse(url, text=self.robots, ctype="text/plain")
        if url in self.pages:
            return FakeResponse(url, text=self.pages[url])
        if url in self.files:
            return FakeResponse(url, content=self.files[url])
        raise http_error(url)


HOME = """<html><head>
<link rel="icon" href="/favicon.ico">
<link rel="apple-touch-icon" href="/apple-icon.png">
<meta property="og:image" content="https://npo.example.org/og.jpg">
</head><body>
<header><a class="navbar-brand" href="/"><img src="/img/site-logo.png" alt="首頁"></a></header>
<div class="banner"><img src="/img/banner-2026.jpg" alt="年度活動"></div>
<div class="partner"><img src="/img/sponsor-logo.png" alt="贊助單位 logo"></div>
<img src="/img/kids.jpg" alt="課輔班孩子合照">
</body></html>"""


class CandidateTests(unittest.TestCase):
    def test_order_logo_then_apple_then_og_then_favicon(self):
        got = [(c.method, c.url) for c in logo.candidates(HOME, SITE)]
        self.assertEqual(got, [
            ("logo_img", "https://npo.example.org/img/site-logo.png"),
            ("apple_touch_icon", "https://npo.example.org/apple-icon.png"),
            ("og_image", "https://npo.example.org/og.jpg"),
            ("favicon", "https://npo.example.org/favicon.ico"),
        ])

    def test_banner_activity_and_sponsor_images_are_not_logos(self):
        urls = [c.url for c in logo.candidates(HOME, SITE)]
        self.assertFalse(any("banner" in u or "sponsor" in u or "kids" in u for u in urls))

    def test_alt_with_org_name_counts_as_logo(self):
        html = '<html><body><div><img src="/a.png" alt="伊甸社會福利基金會"></div><img src="/b.png" alt="活動照片"></body></html>'
        got = [c.url for c in logo.candidates(html, SITE, "財團法人伊甸社會福利基金會") if c.method == "logo_alt"]
        self.assertEqual(got, ["https://npo.example.org/a.png"])

    def test_long_alt_starting_with_org_name_is_not_logo(self):
        # LK-129：雅文的捐款海報 alt 以全名開頭、後面是一長串圖片描述
        html = ('<html><body><div><img src="/poster.jpg" alt="財團法人雅文兒童聽語文教基金會「聽損早療助學捐款專案」'
                '海報：一名佩戴助聽輔具的幼童"></div><img src="/b.png" alt="雅文基金會 logo"></body></html>')
        got = [(c.method, c.url) for c in logo.candidates(html, SITE, "財團法人雅文兒童聽語文教基金會") if c.method.startswith("logo")]
        self.assertEqual(got, [("logo_img", "https://npo.example.org/b.png")])

    def test_alt_name_with_short_suffix_still_counts(self):
        html = '<html><body><img src="/a.png" alt="伊甸社會福利基金會標準字"></body></html>'
        got = [c.method for c in logo.candidates(html, SITE, "財團法人伊甸社會福利基金會")]
        self.assertEqual(got[0], "logo_alt")

    def test_barcode_named_in_encoded_path_is_not_logo(self):
        html = '<html><body><div class="logo"><img src="/%E6%84%9B%E5%BF%83%E7%A2%BC3344.jpg"></div></body></html>'
        self.assertEqual([c.method for c in logo.candidates(html, SITE)], ["favicon"])

    def test_header_logo_before_footer_logo(self):
        html = ('<html><body><footer><img src="/f-logo.png"></footer>'
                '<header><img class="logo" src="/h.png"></header></body></html>')
        got = [c.url for c in logo.candidates(html, SITE) if c.method == "logo_img"]
        self.assertEqual(got, ["https://npo.example.org/h.png", "https://npo.example.org/f-logo.png"])

    def test_svg_is_candidate_and_default_favicon_when_none_declared(self):
        # LK-291：SVG 標誌也列進候選（以前整批跳過，慈濟因此沒有標誌）
        html = '<html><body><img class="logo" src="/logo.svg"></body></html>'
        got = [(c.method, c.url) for c in logo.candidates(html, SITE)]
        self.assertEqual(got, [("logo_img", "https://npo.example.org/logo.svg"),
                               ("favicon", "https://npo.example.org/favicon.ico")])

    def test_lazy_loaded_src(self):
        html = '<html><body><img class="logo" src="data:image/gif;base64,R0lGOD" data-src="/real-logo.png"></body></html>'
        self.assertEqual(logo.candidates(html, SITE)[0].url, "https://npo.example.org/real-logo.png")


OEN_SITE = "https://twsea420.oen.tw/"
OEN_HOME = """<html><head>
<link rel="apple-touch-icon" href="/touch-icon.png">
<meta property="og:image" content="https://static-assets.oen.tw/images/cover.jpg">
</head><body>
<img src="https://maps.googleapis.com/maps/api/staticmap?size=668x238" alt="社團法人台灣綠草安全教育協會">
<script>self.__next_f.push([1,"[\\"isOfferGoods\\",true,\\"avatarUrl\\",\\"https://static-assets.oen.tw/images/avatar.jpg\\",\\"title\\"]"])</script>
</body></html>"""


class PlatformTests(unittest.TestCase):
    """LK-177：架站／募款平台自己的圖不是組織的標誌（oen 應援的閃電圖示）。"""

    def test_oen_page_uses_avatar_not_platform_icons_or_map(self):
        got = [(c.method, c.url) for c in logo.candidates(OEN_HOME, OEN_SITE, "社團法人台灣綠草安全教育協會")]
        self.assertEqual(got, [("platform_avatar", "https://static-assets.oen.tw/images/avatar.jpg")])

    def test_oen_page_without_avatar_has_no_candidate(self):
        html = OEN_HOME.replace("https://static-assets.oen.tw/images/avatar.jpg", "")
        self.assertEqual(logo.candidates(html, OEN_SITE, "社團法人台灣綠草安全教育協會"), [])

    def test_known_platform_assets_skipped(self):
        for url in ("https://www.wix.com/favicon.ico",
                    "https://www.gstatic.com/images/branding/productlogos/sites_2026/v3/ico/sites_2026_64dp.ico",
                    "https://static-assets.strikinglycdn.com/images/ecommerce/ecommerce-footer-logo.png",
                    "https://s0.wp.com/i/blank.jpg",
                    "https://karma.eoffering.org.tw/assets/views_ugiving/images/favicon/apple-touch-icon-144x144.png?v=0"):
            html = f'<html><head><link rel="apple-touch-icon" href="{url}"></head><body><img class="logo" src="{url}"></body></html>'
            self.assertEqual([c.url for c in logo.candidates(html, SITE) if c.url == url], [], url)

    def test_own_upload_on_platform_cdn_still_ok(self):
        url = "https://static.wixstatic.com/media/abc~mv2.png"
        html = f'<html><body><img class="logo" src="{url}"></body></html>'
        self.assertEqual(logo.candidates(html, "https://npo.wixsite.com/home")[0].url, url)

    def test_avatar_photo_rejected_and_stored_as_logo_img(self):
        img = logo.open_image(photo(300, 300))
        self.assertIn("照片", logo.rejection(img, "platform_avatar"))
        client = FakeClient(pages={OEN_SITE: OEN_HOME},
                            files={"https://static-assets.oen.tw/images/avatar.jpg": png(400, 400)})
        got = logo.pick(client, OEN_SITE, "社團法人台灣綠草安全教育協會")
        self.assertEqual((got.method, got.image_url), ("logo_img", "https://static-assets.oen.tw/images/avatar.jpg"))


class RejectionTests(unittest.TestCase):
    def open(self, data):
        return logo.open_image(data)

    def test_small_favicon_rejected(self):
        self.assertIn("太小", logo.rejection(self.open(ico(32)), "favicon"))

    def test_big_favicon_ok(self):
        self.assertIsNone(logo.rejection(self.open(ico(128)), "favicon"))

    def test_photo_og_image_rejected(self):
        self.assertIn("照片", logo.rejection(self.open(photo(200, 200)), "og_image"))

    def test_wide_og_image_rejected(self):
        self.assertIn("不是方形", logo.rejection(self.open(png(1200, 630)), "og_image"))

    def test_flat_square_og_image_ok(self):
        self.assertIsNone(logo.rejection(self.open(png(400, 400)), "og_image"))

    def test_too_wide_banner_rejected_even_if_named_logo(self):
        self.assertIn("太扁", logo.rejection(self.open(png(800, 100)), "logo_img"))

    def test_illustration_og_image_rejected_unless_url_says_logo(self):
        img = self.open(illustration())
        self.assertGreater(logo.color_count(img), logo.OG_FLAT_COLORS)
        self.assertIn("插畫", logo.rejection(img, "og_image", "https://npo.example.org/uploads/166主視覺.jpg"))
        self.assertIsNone(logo.rejection(img, "og_image", "https://npo.example.org/uploads/site-logo-square.png"))

    def test_white_logo_on_transparent_rejected(self):
        img = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
        img.paste((255, 255, 255, 255), (20, 20, 280, 80))
        self.assertIn("看不到", logo.rejection(img, "logo_img"))
        dark = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
        dark.paste((30, 60, 120, 255), (20, 20, 280, 80))
        self.assertIsNone(logo.rejection(dark, "logo_img"))

    def test_white_square_with_own_background_ok(self):
        self.assertIsNone(logo.rejection(self.open(png(180, 180, (250, 250, 250, 255))), "apple_touch_icon"))

    def test_typical_wide_header_logo_ok(self):
        self.assertIsNone(logo.rejection(self.open(png(720, 140)), "logo_img"))

    def test_logo_img_photo_like_is_still_ok(self):
        # 標成 logo 的圖相信它（照片判斷只用在 og:image）
        self.assertIsNone(logo.rejection(self.open(photo(120, 120)), "logo_img"))

    def test_alt_only_match_photo_rejected(self):
        # 只靠 alt 寫組織名稱對上的圖，看起來是照片就不用（LK-129）
        self.assertIn("照片", logo.rejection(self.open(photo(120, 120)), "logo_alt"))
        self.assertIsNone(logo.rejection(self.open(png(120, 120)), "logo_alt"))


class ThumbnailTests(unittest.TestCase):
    def test_longest_side_256_webp_keeps_ratio(self):
        data, w, h = logo.thumbnail(logo.open_image(png(1024, 512)))
        self.assertEqual((w, h), (256, 128))
        self.assertEqual(Image.open(io.BytesIO(data)).format, "WEBP")

    def test_small_image_not_enlarged(self):
        _, w, h = logo.thumbnail(logo.open_image(png(100, 80)))
        self.assertEqual((w, h), (100, 80))


class PickTests(unittest.TestCase):
    def test_falls_through_to_next_candidate(self):
        client = FakeClient(
            pages={SITE: HOME},
            files={
                "https://npo.example.org/img/site-logo.png": png(900, 90),  # 太扁
                "https://npo.example.org/apple-icon.png": png(180, 180),
            },
        )
        got = logo.pick(client, SITE)
        self.assertEqual((got.method, got.image_url, got.width), ("apple_touch_icon", "https://npo.example.org/apple-icon.png", 180))

    def test_photo_og_and_tiny_favicon_gives_nothing(self):
        html = ('<html><head><meta property="og:image" content="/og.jpg"><link rel="icon" href="/favicon.ico"></head>'
                '<body></body></html>')
        client = FakeClient(pages={SITE: html}, files={
            "https://npo.example.org/og.jpg": photo(300, 300),
            "https://npo.example.org/favicon.ico": ico(32),
        })
        self.assertIsNone(logo.pick(client, SITE))

    def test_robots_disallow_respected(self):
        client = FakeClient(pages={SITE: HOME}, files={"https://npo.example.org/img/site-logo.png": png(200, 200)},
                            robots="User-agent: *\nDisallow: /img/\n")
        got = logo.pick(client, SITE)
        self.assertNotIn("https://npo.example.org/img/site-logo.png", client.requested)
        self.assertIsNone(got)  # 其他候選都沒有檔案

    def test_fetch_item_and_limit(self):
        client = FakeClient(pages={SITE: HOME}, files={"https://npo.example.org/img/site-logo.png": png(300, 300)})
        targets = [("11111111", "某基金會", SITE), ("22222222", "臉書", "https://www.facebook.com/x"),
                   ("33333333", "另一家", SITE)]
        items = list(logo.fetch(client, limit=1, logo_targets=targets))
        self.assertEqual(len(items), 1)
        d = items[0].data
        self.assertEqual((items[0].kind, items[0].ubn, d["method"], d["width"]), ("logo", "11111111", "logo_img", 256))
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(d["image_b64"]))).format, "WEBP")

    def test_site_down_does_not_stop_others(self):
        client = FakeClient(pages={SITE: HOME}, files={"https://npo.example.org/img/site-logo.png": png(300, 300)})
        targets = [("11111111", "掛掉", "https://down.example.org/"), ("22222222", "好的", SITE)]
        self.assertEqual([i.ubn for i in logo.fetch(client, logo_targets=targets)], ["22222222"])


class SocialIconTests(unittest.TestCase):
    """LK-317：社群圖示不是標誌；只看檔名，短字要有 icon 之類的字才算。"""

    def test_social_icons(self):
        for f in ("icon_threads.svg", "threads.png", "twitter-logo.svg", "logo-tiktok.png", "icon-x.svg", "btn_mail.png", "ig-icon.png"):
            self.assertTrue(logo.is_social_icon(SITE + "img/" + f), f)

    def test_normal_logos(self):
        for f in ("logo.svg", "logo-x2.png", "twlogo.png", "mailogo.png", "logo_icon.png", "telephone-hope-logo.png", "ytlogo.png",
                  "logo.png?share=twitter", "twitter/logo.png", "phoenix-logo.png"):
            self.assertFalse(logo.is_social_icon(SITE + "img/" + f), f)


if __name__ == "__main__":
    unittest.main()


class ParallelFetchTests(unittest.TestCase):
    """LK-121：同時找好幾個網站；每個網站自己一個連線（各自每秒一個請求），結果跟一個一個找一樣。"""

    def targets(self, n=12):
        return [(f"{i:08d}", f"組織{i}", f"https://site{i}.example.org/") for i in range(n)]

    def run_fetch(self, workers, n=12, limit=None):
        import threading
        from unittest import mock

        seen_clients, threads = set(), set()

        def fake_pick(client, website, name, robots=None):
            seen_clients.add(id(client))
            threads.add(threading.current_thread().name)
            i = int(website.split("site")[1].split(".")[0])
            if i % 3 == 0:  # 每三家有一家沒標誌
                return None
            if i == 4:
                raise RuntimeError("網站掛了")
            return logo.Logo(b"x", 10, 10, "logo_img", website + "logo.png", website)

        with mock.patch.object(logo, "pick", side_effect=fake_pick):
            client = logo.PoliteClient(min_interval=0)
            try:
                items = list(logo.fetch(client, limit, logo_targets=self.targets(n), workers=workers))
            finally:
                client.close()
        return sorted(i.ubn for i in items), seen_clients, threads

    def test_same_result_as_sequential(self):
        seq, seq_clients, _ = self.run_fetch(1)
        par, par_clients, threads = self.run_fetch(4)
        self.assertEqual(par, seq)
        self.assertEqual(len(seq), 7)  # 12 家：4 家沒標誌、1 家掛掉
        self.assertEqual(len(seq_clients), 1)
        self.assertEqual(len(par_clients), 12)  # 每個網站一個自己的連線
        self.assertGreater(len(threads), 1)

    def test_limit_counts_orgs(self):
        par, _, _ = self.run_fetch(4, limit=5)
        self.assertEqual(par, ["00000001", "00000002"])  # 前 5 家：0、3 沒標誌、4 掛掉

    def test_fake_client_stays_sequential(self):
        from unittest import mock

        with mock.patch.object(logo, "pick", return_value=None) as pick:
            list(logo.fetch(mock.Mock(), logo_targets=self.targets(3), workers=8))
        self.assertEqual(pick.call_count, 3)


# ---- LK-291：SVG 標誌 ----

def svg(body='<rect width="100" height="100" fill="#1a5fa0"/>', size='width="100" height="100"', head=""):
    return f'{head}<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" {size}>{body}</svg>'


def data_png(w=20, h=20, color=(200, 30, 30, 255)):
    return "data:image/png;base64," + base64.b64encode(png(w, h, color)).decode("ascii")


class SvgTests(unittest.TestCase):
    def setUp(self):
        import resvg_py  # noqa: F401 沒裝的話這裡就失敗——不讓下面「回 None」的測試因為沒裝而空過

    def opaque(self, img):
        return sum(img.getchannel("A").histogram()[1:])

    def ok(self, text):
        img, vector, why = logo.svg_image(text.encode("utf-8"))
        self.assertIsNotNone(img, why)
        return img, vector

    def bad(self, text):
        img, _, why = logo.svg_image(text.encode("utf-8") if isinstance(text, str) else text)
        self.assertIsNone(img)
        return why

    def test_plain_svg_renders_at_thumb_width(self):
        img, vector = self.ok(svg(size='width="191" height="53"', body='<rect width="191" height="53" fill="#1a5fa0"/>'))
        self.assertEqual(img.size, (256, 72))
        self.assertTrue(vector)
        self.assertIsNone(logo.rejection(img, "logo_img", "https://npo.example.org/logo.svg", vector=vector))

    def test_viewbox_only_is_not_too_small(self):
        img, _ = self.ok(svg(size='viewBox="0 0 10 10"', body='<circle cx="5" cy="5" r="5" fill="#c33"/>'))
        self.assertEqual(img.size, (256, 256))

    def test_tall_svg_rendered_by_height(self):
        img, _ = self.ok(svg(size='viewBox="0 0 50 100"', body='<rect width="50" height="100" fill="#333"/>'))
        self.assertEqual(img.size, (128, 256))

    def test_white_on_transparent_and_wide_banner_still_rejected(self):
        white, v = self.ok(svg(body='<circle cx="50" cy="50" r="40" fill="#fff"/>'))
        self.assertIn("白色", logo.rejection(white, "logo_img", vector=v))
        wide, v = self.ok(svg(size='viewBox="0 0 800 50"', body='<rect width="800" height="50" fill="#333"/>'))
        self.assertIn("太扁", logo.rejection(wide, "logo_img", vector=v))

    def test_colorful_vector_not_treated_as_photo(self):
        # 顏色很多的純向量圖（32×32 格、每格不同色）：一般圖會被當成照片，純向量 SVG 不會
        cells = "".join(f'<rect x="{i % 32}" y="{i // 32}" width="1" height="1" fill="#{(i % 16) * 16:02x}{(i // 16 % 16) * 16:02x}{(i // 256) * 64:02x}"/>'
                        for i in range(32 * 32))
        img, vector = self.ok(svg(size='viewBox="0 0 32 32"', body=cells))
        self.assertTrue(vector)
        self.assertGreater(logo.color_count(img), logo.PHOTO_COLORS)
        self.assertIn("照片", logo.rejection(img, "logo_alt"))
        self.assertIsNone(logo.rejection(img, "logo_alt", vector=True))

    def test_embedded_png_is_drawn_and_not_pure_vector(self):
        # 對照組：內嵌點陣圖真的會被畫出來（證明下面「擋掉」的測試不是因為 <image> 本來就畫不出來）
        img, vector = self.ok(svg(body=f'<image href="{data_png()}" width="100" height="100"/>'))
        self.assertFalse(vector)
        self.assertEqual(self.opaque(img), 256 * 256)

    def test_local_file_href_rejected(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "secret.png")
            with open(path, "wb") as f:
                f.write(png(20, 20))
            for href in (path, path.replace("\\", "/"), "secret.png", "file:///" + path.replace("\\", "/")):
                for attr in ("href", "xlink:href", "foo:href"):
                    with self.subTest(href=href, attr=attr):
                        self.assertIn("外部資源", self.bad(svg(body=f'<image {attr}="{href}" width="100" height="100"/>')))

    def test_remote_and_nested_svg_href_rejected(self):
        nested = "data:image/svg+xml;base64," + base64.b64encode(svg().encode()).decode()
        for href in ("https://evil.example/a.png", "//evil.example/a.png", nested, "DATA:image/svg+xml,<svg/>"):
            with self.subTest(href=href):
                self.assertIsNotNone(self.bad(svg(body=f'<image href="{href}" width="10" height="10"/>')))
        self.assertIsNotNone(self.bad(svg(body='<filter id="f"><feImage href="https://evil.example/x.png"/></filter>')))
        self.assertIsNotNone(self.bad('<?xml-stylesheet href="https://evil.example/s.css"?>' + svg()))

    def test_css_external_url_rejected_but_fragment_ok(self):
        self.assertIn("外部資源", self.bad(svg(body='<style>rect{fill:url(https://evil.example/x)}</style><rect width="100" height="100"/>')))
        self.assertIsNotNone(self.bad(svg(body='<style>@import "x.css";</style><rect width="100" height="100"/>')))
        self.ok(svg(body='<defs><linearGradient id="g"><stop offset="0" stop-color="#123"/></linearGradient></defs>'
                         '<rect width="100" height="100" style="fill: url( \'#g\' )"/>'))

    def test_entities_rejected(self):
        bomb = '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
        self.assertIn("DOCTYPE", self.bad(svg(body='<rect width="100" height="100" fill="#333"/>', head=bomb)))
        rect = '<rect width="100" height="100" fill="#333"/>'
        for head in ('<!DOCTYPE svg SYSTEM "file:///etc/passwd">',
                     '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" [<!ENTITY x "y">]>',
                     '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "https://evil.example/x.dtd">'):
            with self.subTest(head=head):
                self.assertIsNotNone(self.bad(svg(body=rect, head=head)))
        # 對照組：Illustrator 匯出常見的標準宣告可以轉
        self.ok(svg(body=rect, head='<?xml version="1.0" encoding="utf-8"?>\n<!-- Generator: Adobe Illustrator -->\n'
                                    '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n'))
        self.ok(svg(body='<rect width="100" height="100" fill="#333"/>', head='<?xml version="1.0"?>'))  # 對照組

    def test_text_pattern_filter_foreign_object_rejected(self):
        for body in ('<text x="0" y="50">慈濟</text>', '<pattern id="p" width="1" height="1"/>',
                     '<filter id="f"><feGaussianBlur stdDeviation="9"/></filter>',
                     '<foreignObject width="10" height="10"><div xmlns="http://www.w3.org/1999/xhtml">x</div></foreignObject>'):
            with self.subTest(body=body):
                self.assertIsNotNone(self.bad(svg(body=body + '<rect width="100" height="100" fill="#333"/>')))

    def test_too_many_elements_rejected(self):
        many = '<rect width="1" height="1"/>' * (logo.MAX_SVG_ELEMENTS + 1)
        self.assertIn("元素太多", self.bad(svg(body=many)))
        self.ok(svg(body='<rect width="1" height="1" fill="#333"/>' * 100 + '<rect width="100" height="100" fill="#333"/>'))

    def test_size_limits_and_gzip_bomb(self):
        import gzip

        self.assertIsNotNone(self.bad(svg(body="<!--" + "x" * logo.MAX_SVG_BYTES + "-->")))
        bomb = gzip.compress(svg(body="<!--" + " " * (logo.MAX_SVG_BYTES * 4) + "-->").encode())
        self.assertLess(len(bomb), logo.MAX_SVG_BYTES)
        self.assertIsNotNone(self.bad(bomb))
        img, _, why = logo.svg_image(gzip.compress(svg().encode()))  # 對照組：正常的 svgz
        self.assertIsNotNone(img, why)

    def test_looks_like_svg(self):
        self.assertTrue(logo.looks_like_svg("https://x/a.svg?v=2", "", b""))
        self.assertTrue(logo.looks_like_svg("https://x/a", "image/svg+xml", b""))
        self.assertTrue(logo.looks_like_svg("https://x/a", "text/plain", b'  <?xml version="1.0"?>\n<svg>'))
        self.assertFalse(logo.looks_like_svg("https://x/a.png", "image/png", png(10, 10)))

    def test_pick_uses_header_svg_logo(self):
        home = ('<html><head><link rel="icon" href="/favicon.ico"></head><body>'
                '<header><img src="/images/header/logo.svg" alt="慈濟logo"></header></body></html>')
        client = FakeClient(pages={SITE: home}, files={
            "https://npo.example.org/images/header/logo.svg": svg(size='width="191" height="53"',
                                                                 body='<rect width="191" height="53" fill="#1a5fa0"/>').encode(),
            "https://npo.example.org/favicon.ico": ico(16),
        })
        got = logo.pick(client, SITE, "財團法人中華民國佛教慈濟慈善事業基金會")
        self.assertIsNotNone(got)
        self.assertEqual((got.method, got.image_url), ("logo_img", "https://npo.example.org/images/header/logo.svg"))
        self.assertEqual((got.width, got.height), (256, 72))

    def test_pick_skips_unsafe_svg_and_falls_back(self):
        home = ('<html><head><link rel="apple-touch-icon" href="/apple.png"></head><body>'
                '<header><img class="logo" src="/logo.svg"></header></body></html>')
        client = FakeClient(pages={SITE: home}, files={
            "https://npo.example.org/logo.svg": svg(body='<image href="/etc/passwd"/>').encode(),
            "https://npo.example.org/apple.png": png(180, 180),
        })
        got = logo.pick(client, SITE)
        self.assertEqual(got.method, "apple_touch_icon")

    def test_reference_amplification_does_not_hang(self):
        # 實測：十萬個頂點的路徑配 marker 會讓 resvg 跑很久 → 子程序逾時就當讀不到（測試把逾時縮成 2 秒）
        import time
        from unittest import mock

        pts = " ".join(f"L{i % 100} {(i * 7) % 100}" for i in range(100000))
        marker = '<marker id="m" markerWidth="10" markerHeight="10">' + '<path d="M0 0L5 5L0 10z" fill="#c00"/>' * 40 + '</marker>'
        slow = svg(body=f'<defs>{marker}</defs><path d="M0 0 {pts}" stroke="#000" marker-mid="url(#m)"/>')
        self.assertIsNone(logo.svg_problem(slow))  # 內容檢查擋不到，靠逾時
        with mock.patch.object(logo, "SVG_TIMEOUT", 2.0):
            t = time.monotonic()
            self.assertIn("秒", self.bad(slow))
            self.assertLess(time.monotonic() - t, 8)
        # 一層層 <use> 展開（約 10^8 個節點）：resvg 自己就拒絕，很快回來
        parts = ['<defs><rect id="a0" width="1" height="1" fill="#333"/>']
        parts += [f'<g id="a{i}">' + f'<use href="#a{i - 1}"/>' * 10 + '</g>' for i in range(1, 9)]
        t = time.monotonic()
        self.bad(svg(body="".join(parts) + '</defs><use href="#a8"/>'))
        self.assertLess(time.monotonic() - t, logo.SVG_TIMEOUT)
        # 對照組：同樣的 marker 用在短路徑上轉得出來
        self.ok(svg(body=f'<defs>{marker}</defs><path d="M0 0 L50 50 L100 0" stroke="#000" marker-mid="url(#m)"/>'))
