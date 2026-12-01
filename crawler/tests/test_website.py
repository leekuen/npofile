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


class EmailDomainTests(unittest.TestCase):
    def test_own_domain_only(self):
        self.assertEqual(email_domain("service@twfms.org"), "twfms.org")
        self.assertEqual(email_domain("a@gmail.com"), "")
        self.assertEqual(email_domain("x@msa.hinet.net"), "")
        self.assertEqual(email_domain("沒有"), "")
