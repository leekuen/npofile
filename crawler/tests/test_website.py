"""官網網址整理（LK-121）。"""

import unittest

from npofile_crawler.website import clean, email_domain


class CleanTests(unittest.TestCase):
    def test_empty_and_placeholders(self):
        for raw in ("", None, "無", "http://null", "http://NA", "http://尚無", "-", "http://"):
            self.assertEqual(clean(raw), "", raw)

    def test_email_is_not_a_website(self):
        for raw in ("service@twfms.org", "http://care.cat2018@gmail.com", "mailto:a@b.org.tw"):
            self.assertEqual(clean(raw), "", raw)

    def test_fixes_scheme_and_slashes(self):
        self.assertEqual(clean("www.abc.org.tw"), "http://www.abc.org.tw")
        self.assertEqual(clean("http:///www.rjrc.org.tw"), "http://www.rjrc.org.tw")
        self.assertEqual(clean("https:/www.abc.org/x"), "https://www.abc.org/x")

    def test_keeps_full_urls_untouched(self):
        for raw in ("https://中文.tw/", "https://a.org/?q=@x", "http://www.redheart.org.tw/"):
            self.assertEqual(clean(raw), raw)

    def test_first_url_out_of_free_text(self):
        self.assertEqual(clean('http://www.sala.org.tw/ ->"關於我們"往下拉'), "http://www.sala.org.tw/")


    def test_several_urls_in_one_cell_keeps_the_first(self):
        # LK-169：蘭恩文教基金會的官網欄整格長這樣
        raw = "http://www.lanan.org.tw/donator、https://www.facebook.com/lanan.org、LINE捐款(未來預計新增，目前尚未)"
        self.assertEqual(clean(raw), "http://www.lanan.org.tw/donator")
        for sep in ("，", "；", ";", ",", " ", "　", "\n"):
            self.assertEqual(clean(f"https://a.org.tw/x{sep}https://b.org.tw/"), "https://a.org.tw/x", sep)
        self.assertEqual(clean("https://中文.tw/?a=1&b=2、https://b.org.tw/"), "https://中文.tw/?a=1&b=2")
        self.assertEqual(clean("http:// www.abc.org.tw"), "http://www.abc.org.tw")

    def test_url_with_query_string_is_unchanged(self):
        raw = "https://www.abc.org.tw/index.php?option=com_content&view=article&id=12#about"
        self.assertEqual(clean(raw), raw)

    def test_third_party_directory_is_not_a_website(self):
        for raw in ("https://org.twincn.com/item.aspx?no=18253168", "org.twincn.com/item.aspx?no=1",
                    "HTTP://ORG.TWINCN.COM/", "https://org.twincn.com/a、https://abc.org.tw/"):
            self.assertEqual(clean(raw), "", raw)
        self.assertEqual(clean("https://nottwincn.com.tw/"), "https://nottwincn.com.tw/")


class EmailDomainTests(unittest.TestCase):
    def test_own_domain_only(self):
        self.assertEqual(email_domain("service@twfms.org"), "twfms.org")
        self.assertEqual(email_domain("a@gmail.com"), "")
        self.assertEqual(email_domain("x@msa.hinet.net"), "")
        self.assertEqual(email_domain("沒有"), "")
