# my_compiler/playground/test_contract.py
"""
ردود الخدمة مقابل عقد الواجهة كما كتبه وكيل الموقع (docs/playground-api.md في مستودع الموقع، قُرئ ولم يُعدَّل):

  * الطلب POST بجسم {"code": ...} وContent-Type: application/json، يسبقه OPTIONS (CORS)، بلا ملفات تعريف.
  * الرد 200 JSON: stdout نص، stderr نص، exit_code عدد أو null، duration_ms عدد، truncated منطقي، status (اختياري)
    من ran وrejected وtimeout وoutput_limit وerror، وreason (اختياري) نص.
  * رد ليس 2xx تعرضه الصفحة «الملعب غير متاح»؛ ومهلة الصفحة 15 ثانية.

    MEEM_PG_URL=https://play.meemlang.org python3 -m unittest my_compiler.playground.test_contract   (خدمة قائمة)
    python3 -m unittest my_compiler.playground.test_contract                                          (تُشغَّل محلياً)
"""

import http.client
import json
import os
import threading
import time
import unittest
import urllib.parse

from . import server
from .test_abuse import podman_ready

ORIGIN = os.environ.get("MEEM_PG_TEST_ORIGIN", "https://meemlang.org")
STATUSES = {"ran", "rejected", "timeout", "output_limit", "error"}
FIELDS = {"stdout": str, "stderr": str, "exit_code": (int, type(None)), "duration_ms": int, "truncated": bool}


@unittest.skipUnless(os.environ.get("MEEM_PG_URL") or podman_ready(), "لا خدمة ولا podman")
class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = os.environ.get("MEEM_PG_URL")
        cls.srv = None
        if url:
            parsed = urllib.parse.urlparse(url)
            cls.https = parsed.scheme == "https"
            cls.host, cls.port = parsed.hostname, parsed.port or (443 if cls.https else 80)
        else:
            settings = server.Settings()
            settings.port, settings.burst, settings.per_minute = 0, 1e6, 1e6
            cls.log = open(os.devnull, "w")
            cls.srv = server.make_server(settings, cls.log)
            threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
            cls.https, cls.host, cls.port = False, "127.0.0.1", cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        if cls.srv:
            cls.srv.shutdown()
            cls.srv.server_close()
            cls.log.close()

    def request(self, method, path, body=None, headers=None):
        conn = (http.client.HTTPSConnection if self.https else http.client.HTTPConnection)(self.host, self.port,
                                                                                         timeout=15)
        start = time.monotonic()
        conn.request(method, path, body, headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp, data, time.monotonic() - start

    def run_code(self, code):
        """كما ترسل الصفحة: Content-Type JSON وOrigin، بلا ملفات تعريف ولا مُحيل."""
        resp, data, seconds = self.request("POST", "/run", json.dumps({"code": code}),
                                           {"Content-Type": "application/json", "Origin": ORIGIN})
        self.assertLess(seconds, 15, "مهلة الصفحة 15 ثانية")
        self.assertEqual(resp.status, 200, data)
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), ORIGIN)
        self.assertTrue(resp.getheader("Content-Type").startswith("application/json"))
        body = json.loads(data.decode("utf-8"))
        self.check_shape(body)
        return body

    def check_shape(self, body):
        for field, kind in FIELDS.items():
            self.assertIn(field, body)
            self.assertIsInstance(body[field], kind, field)
            if kind is int:
                self.assertNotIsInstance(body[field], bool, field)
        if "status" in body:
            self.assertIn(body["status"], STATUSES)
        if "reason" in body:
            self.assertIsInstance(body["reason"], str)
        if body["exit_code"] is not None:
            self.assertIn(body["exit_code"], (0, 2, 3))
        self.assertLessEqual(len(body["stdout"].encode("utf-8")), 64 * 1024)
        self.assertLessEqual(len(body["stderr"].encode("utf-8")), 64 * 1024)

    def test_preflight_allows_the_site_origin_only(self):
        resp, _, _ = self.request("OPTIONS", "/run", None, {
            "Origin": ORIGIN, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        self.assertIn(resp.status, (200, 204))
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), ORIGIN)
        self.assertIn("POST", resp.getheader("Access-Control-Allow-Methods"))
        self.assertIn("content-type", resp.getheader("Access-Control-Allow-Headers").lower())
        self.assertIsNone(resp.getheader("Access-Control-Allow-Credentials"))     # الصفحة بلا ملفات تعريف
        resp, data, _ = self.request("OPTIONS", "/run", None, {"Origin": "https://other.example",
                                                                "Access-Control-Request-Method": "POST"})
        self.assertNotEqual(resp.status // 100, 2)
        self.assertIsNone(resp.getheader("Access-Control-Allow-Origin"))

    def test_each_status_the_page_displays(self):
        cases = {
            "انتهى": ('print("مرحبا")\n', "ran", 0),
            "خطأ ترجمة": ('print(\n', "ran", 2),
            "خطأ تشغيل": ('x = 0\nprint(1 / x)\n', "ran", 3),
            "تجاوز الزمن": ('while true:\n    x = 1\n', "timeout", None),
            "الخرج مقطوع": ('for z in range(0, 1000000):\n    print("خرج كثير ", z)\n', "output_limit", None),
        }
        for name, (code, status, exit_code) in cases.items():
            with self.subTest(case=name):
                body = self.run_code(code)
                self.assertEqual(body["status"], status, body)
                self.assertEqual(body["exit_code"], exit_code)
                if status == "output_limit":
                    self.assertTrue(body["truncated"])
                if status in ("timeout", "output_limit"):
                    self.assertTrue(body.get("reason"))

    def test_rejected_has_a_reason(self):
        body = self.run_code("#" * (65 * 1024))
        self.assertEqual(body["status"], "rejected")
        self.assertTrue(body["reason"])

    def test_stderr_carries_the_debug_mem_report_and_text_is_unicode(self):
        body = self.run_code('n = "مرحبا " + str(1)\nprint(n)\n')
        self.assertEqual(body["stdout"], "مرحبا 1\n")
        self.assertIn("[ذاكرة]", body["stderr"])

    def test_non_2xx_are_json_with_cors(self):
        resp, data, _ = self.request("POST", "/run", b"{bad", {"Content-Type": "application/json", "Origin": ORIGIN})
        self.assertEqual(resp.status, 400)
        self.assertEqual(json.loads(data)["error"], "bad_json")
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), ORIGIN)   # تقرؤه الصفحة إن شاءت


if __name__ == "__main__":
    unittest.main()
