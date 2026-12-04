"""組織官網標誌（LK-68）：挑選順序、太小的 favicon 不用、活動照片型 og:image 不用、縮圖。不連網。"""

import base64
import io
import random
import unittest

from PIL import Image

from npofile_crawler import logo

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
                raise RuntimeError("404")
            return FakeResponse(url, text=self.robots, ctype="text/plain")
        if url in self.pages:
            return FakeResponse(url, text=self.pages[url])
        if url in self.files:
            return FakeResponse(url, content=self.files[url])
        raise RuntimeError(f"404 {url}")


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

    def test_svg_skipped_and_default_favicon_when_none_declared(self):
        html = '<html><body><img class="logo" src="/logo.svg"></body></html>'
        got = [(c.method, c.url) for c in logo.candidates(html, SITE)]
        self.assertEqual(got, [("favicon", "https://npo.example.org/favicon.ico")])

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
