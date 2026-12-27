"""LK-175：開放資料下載。個人捐款人不進檔、組織筆數對得上、失敗時舊檔照舊、公開服務。"""

import csv
import io
import json
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from orgs import open_data
from orgs.models import Donation, Donor, Grant, Organization, Penalty, Project


def read_csv(path: Path) -> list[dict]:
    raw = path.read_bytes()
    assert raw[:3] == b"\xef\xbb\xbf", "CSV 要有 BOM"
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


class OpenDataTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.org = Organization.objects.create(ubn="20000001", name="有資料基金會")
        Organization.objects.create(ubn="20000002", name="只有名冊協會")
        year = date.today().year
        co = Donor.objects.create(name="某某股份有限公司", kind=Donor.Kind.COMPANY, ubn="12345675")
        person = Donor.objects.create(name="王大明", kind=Donor.Kind.INDIVIDUAL)
        hidden = Donor.objects.create(name="被隱藏公司", kind=Donor.Kind.COMPANY, hidden=True)
        kw = dict(organization=self.org, donated_on=date(year, 1, 5), source_url="https://x/1")
        Donation.objects.create(donor=co, amount=500000, purpose="無", **kw)
        Donation.objects.create(donor=person, amount=900000, **kw)
        Donation.objects.create(donor=hidden, amount=100, **kw)
        Donation.objects.create(donor=co, amount=300, is_anonymous=True, **kw)
        Donation.objects.create(donor=None, donor_name="手動輸入個人", amount=777, **kw)
        Penalty.objects.create(organization=self.org, content="未經許可募款", category="fundraising", decided_on=date(2015, 1, 1))
        Penalty.objects.create(organization=self.org, content="加徵滯納金：勞工退休金條例第19條第1項", category="labor", decided_on=date(year, 1, 1))
        Project.objects.create(organization=self.org, name=f"{year - 1911} 年活動", start_date=date(year, 2, 1), target=10, raised=5, permit_no="衛部救字第1號")
        Grant.objects.create(organization=self.org, external_id="g1", year=year - 1911, agency="衛福部", recipient="有資料基金會", purpose="計畫", amount=1000, source_name="s")

    def build(self):
        return open_data.build(self.root, today=date(2026, 12, 2))

    def release(self) -> Path:
        return open_data.current_dir(self.root)

    def test_organizations_all_rows_and_bom(self):
        self.build()
        rows = read_csv(self.release() / "organizations.csv")
        self.assertEqual(len(rows), Organization.objects.count())
        data = json.loads((self.release() / "organizations.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), Organization.objects.count())

    def test_no_donation_datasets(self):
        """LK-256：企業與團體捐款明細、捐款企業不再整批匯出；任何一份檔都不帶捐款人名字。"""
        m = self.build()
        self.assertEqual([d["name"] for d in m["datasets"]], ["organizations", "fundraising", "penalties", "grants", "taxonomy"])
        files = {p.name for p in self.release().iterdir()}
        for gone in ("donations.csv", "donations.json", "donors.csv", "donors.json"):
            self.assertNotIn(gone, files)
        readme = (self.release() / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("donations", readme)
        self.assertNotIn("### donors", readme)
        self.assertIn("不提供整批下載", readme)
        self.assertIn("不含刑事案件與法院判決", readme)  # LK-348
        with zipfile.ZipFile(self.release() / m["zip"]["name"]) as z:
            blob = b"".join(z.read(n) for n in z.namelist()).decode("utf-8-sig", errors="ignore")
        for secret in ("某某股份有限公司", "王大明", "手動輸入個人", "被隱藏公司"):
            self.assertNotIn(secret, blob)

    def test_penalties_only_shown_ones(self):
        self.build()
        rows = read_csv(self.release() / "penalties.csv")
        self.assertEqual(len(rows), 1)  # 重大（任何時期）；輕微的滯納金不放
        self.assertEqual(rows[0]["level"], "重大")

    def test_zip_has_readme_datapackage_and_all_datasets(self):
        m = self.build()
        with zipfile.ZipFile(self.release() / m["zip"]["name"]) as z:
            names = set(z.namelist())
        self.assertEqual(m["zip"]["name"], "npofile-open-data-20261202.zip")
        self.assertIn("README.md", names)
        self.assertIn("datapackage.json", names)
        for ds in open_data.DATASETS:
            self.assertIn(f"{ds.name}.csv", names)
            self.assertIn(f"{ds.name}.json", names)
        self.assertEqual(len(open_data.DATASETS), 5)
        self.assertEqual(len(names), 12)

    def test_failed_export_keeps_old_files(self):
        self.build()
        old = self.release()
        before = (old / "organizations.csv").read_bytes()
        with mock.patch.object(open_data, "grants_rows", side_effect=RuntimeError("壞了")):
            ds = open_data.BY_NAME["grants"]
            with mock.patch.object(open_data, "DATASETS", tuple(
                d if d.name != "grants" else open_data.Dataset(ds.name, ds.title, ds.about, ds.anchor, ds.fields, open_data.grants_rows)
                for d in open_data.DATASETS
            )):
                with self.assertRaises(RuntimeError):
                    open_data.build(self.root, today=date(2026, 12, 3))
        self.assertEqual(self.release(), old)
        self.assertEqual((old / "organizations.csv").read_bytes(), before)
        self.assertEqual(len(list((self.root / "releases").iterdir())), 1)  # 半成品清掉了

    def test_command_failure_exit_and_if_missing(self):
        with override_settings(OPEN_DATA_DIR=self.root):
            call_command("export_open_data", "--if-missing", stdout=io.StringIO())
            first = self.release()
            self.assertIsNotNone(first)
            call_command("export_open_data", "--if-missing", stdout=io.StringIO())
            self.assertEqual(self.release(), first)


@override_settings()
class OpenDataServingTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.override = override_settings(OPEN_DATA_DIR=Path(self.tmp.name))
        self.override.enable()
        self.addCleanup(self.override.disable)
        Organization.objects.create(ubn="20000001", name="A")

    def test_not_available_before_first_export(self):
        self.assertEqual(self.client.get("/api/open-data").json(), {"available": False})
        self.assertEqual(self.client.get("/api/open-data/files/organizations.csv").status_code, 404)

    def test_serves_files_with_cache_header_and_rejects_unknown(self):
        m = open_data.build(today=date(2026, 12, 2))
        self.assertEqual(self.client.get("/api/open-data").json()["data_date"], "2026-12-02")
        r = self.client.get("/api/open-data/files/organizations.csv")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "public, max-age=3600")
        self.assertTrue(b"".join(r.streaming_content).startswith(b"\xef\xbb\xbf"))
        alias = self.client.get("/api/open-data/files/npofile-open-data.zip")
        self.assertEqual(alias.status_code, 200)
        self.assertIn(m["zip"]["name"], alias["Content-Disposition"])
        for bad in ("manifest.json", "..%2Fsettings.py", "CURRENT", "nope.csv", "donations.csv", "donors.csv", "donations.json", "donors.json"):
            self.assertEqual(self.client.get(f"/api/open-data/files/{bad}").status_code, 404, bad)

    def test_not_rate_limited(self):
        open_data.build(today=date(2026, 12, 2))
        codes = set()
        for _ in range(130):
            r = self.client.get("/api/open-data/files/taxonomy.csv")
            codes.add(r.status_code)
            self.assertEqual(codes, {200})
