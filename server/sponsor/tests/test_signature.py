"""驗簽要通過 Portaly 正式簽章器產生的向量（LK-295）：正向、反向、拒收案例都照技能的 check_callback_vectors.mjs。"""

import json
from pathlib import Path

from django.test import SimpleTestCase

from sponsor import signature

FIXTURE = json.loads((Path(__file__).parent / "callback-signature-v1-vectors.json").read_text(encoding="utf-8"))


def _tamper(payload):
    copy = json.loads(json.dumps(payload))
    key = next(iter(copy))
    value = copy[key]
    if isinstance(value, bool):
        copy[key] = not value
    elif isinstance(value, int):
        copy[key] = value + 1
    elif isinstance(value, str):
        copy[key] = value + "-tampered"
    else:
        copy[key] = "tampered"
    return copy


class VectorTests(SimpleTestCase):
    def test_production_vectors_verify(self):
        self.assertGreater(len(FIXTURE["vectors"]), 0)
        for v in FIXTURE["vectors"]:
            with self.subTest(v["id"]):
                self.assertEqual(signature.stable_json(v["payload"]), v["stableJson"])
                self.assertTrue(signature.verify_callback(v["secret"], v["payload"], v["timestamp"], v["signature"]))

    def test_negative_cases_rejected(self):
        for v in FIXTURE["vectors"]:
            cases = [
                (v["secret"] + "_wrong", v["payload"], v["timestamp"], v["signature"]),
                (v["secret"], _tamper(v["payload"]), v["timestamp"], v["signature"]),
                (v["secret"], v["payload"], v["timestamp"] + "-wrong", v["signature"]),
                (v["secret"], v["payload"], v["timestamp"], v["signature"].upper()),
                (v["secret"], v["payload"], v["timestamp"], v["signature"][:-1]),
            ]
            for i, case in enumerate(cases):
                with self.subTest(v["id"], case=i):
                    self.assertFalse(signature.verify_callback(*case))

    def test_unsupported_payloads_fail_closed(self):
        v = FIXTURE["vectors"][0]
        for payload in (
            {"hyphen-key": "value"},
            {"metadata": {"unknown-metadata-key": "value"}},
            {"metadata": {"userId": "u_1", "cartId": "c_1"}},
            {"metadata": {"tracking": {"utm_source": "newsletter"}}},
            {"amount": 1.25},
            {"amount": 9_007_199_254_740_992},
        ):
            with self.subTest(payload=payload), self.assertRaises(signature.UnsupportedV1Payload):
                signature.verify_callback(v["secret"], payload, v["timestamp"], v["signature"])
