"""裁罰類型的名稱只有一套（LK-350）：加類型時漏改對外 API、開放資料說明或排序就會失敗（LK-172 漏過）。"""

from django.test import SimpleTestCase

from orgs import open_data
from orgs.api_v1 import openapi, summary
from orgs.models import Penalty
from orgs.scoring import PENALTY_CATEGORY_ORDER


class CategoryLabelTests(SimpleTestCase):
    def test_all_places_cover_every_category(self):
        labels = dict(Penalty.Category.choices)
        self.assertEqual(summary.PENALTY_CATEGORY_LABELS, labels)
        self.assertEqual(set(PENALTY_CATEGORY_ORDER), set(labels))
        self.assertEqual(set(openapi.SCHEMAS["Penalty"]["properties"]["category"]["enum"]), set(labels))
        source = open(open_data.__file__, encoding="utf-8").read()
        for label in labels.values():
            self.assertIn(label, source)
