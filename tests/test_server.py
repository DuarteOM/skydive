"""Testes do servidor HTTP (arranca numa porta efémera, sem rede externa)."""

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from skydive.instructor import Instructor
from skydive.server import make_handler
from tests.test_instructor import GOOD_STATS


class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Sem chave: o debriefing usa o instrutor local (determinístico).
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Instructor(api_key="")))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
            return r.status, r.read().decode("utf-8"), r.headers

    def _post(self, path, body: bytes):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_index_is_served(self):
        status, body, headers = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("Skydive", body)
        self.assertIn("Content-Security-Policy", headers)

    def test_health(self):
        status, body, _ = self._get("/api/health")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["ai_enabled"])

    def test_path_traversal_is_blocked(self):
        for path in ("/../.env", "/..%2f.env", "/skydive/server.py", "/.env"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._get(path)
            self.assertEqual(ctx.exception.code, 404, path)

    def test_debrief_round_trip(self):
        status, payload = self._post("/api/debrief", json.dumps(GOOD_STATS).encode())
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "local")
        self.assertTrue(payload["text"])

    def test_debrief_rejects_invalid_json(self):
        status, _ = self._post("/api/debrief", b"{nao-json")
        self.assertEqual(status, 400)

    def test_debrief_rejects_invalid_stats(self):
        status, _ = self._post("/api/debrief", json.dumps({"score": "mil"}).encode())
        self.assertEqual(status, 400)

    def test_debrief_rejects_oversized_body(self):
        status, _ = self._post("/api/debrief", b"x" * (17 * 1024))
        self.assertEqual(status, 413)

    def test_unknown_post_route(self):
        status, _ = self._post("/api/nao-existe", b"{}")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
