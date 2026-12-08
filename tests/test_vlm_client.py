"""เทสต์การจัดการ error ของ src/vlm_client.py ด้วยเซิร์ฟเวอร์ HTTP จำลองในเครื่อง (127.0.0.1) ไม่ต้องมี Ollama

    python -m unittest discover -s tests -v
"""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from vlm_client import BehaviorVLM  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    reply = (200, b"{}")

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        code, body = type(self).reply
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST

    def log_message(self, *a):
        pass


class AnalyzeErrorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.vlm = BehaviorVLM(host=f"http://127.0.0.1:{cls.srv.server_port}", timeout=5)
        cls.img = [Image.new("RGB", (32, 32))]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def ask(self, code, body):
        _Handler.reply = (code, body)
        return self.vlm.analyze(self.img)

    def test_http_500_keeps_ollama_message(self):
        res = self.ask(500, json.dumps({"error": "CUDA error: out of memory"}).encode())
        self.assertIsNotNone(res.error)
        self.assertIn("CUDA error", res.error)

    def test_error_key_in_200(self):
        res = self.ask(200, json.dumps({"error": "model runner has unexpectedly stopped"}).encode())
        self.assertIn("unexpectedly stopped", res.error)

    def test_non_json_body_is_error_not_exception(self):
        res = self.ask(200, b"<html>bad gateway</html>")
        self.assertIsNotNone(res.error)
        self.assertEqual(res.behavior, "unclear")

    def test_ok_response(self):
        content = json.dumps({"behavior": "passing", "confidence": 0.9, "reason": "walks by"})
        res = self.ask(200, json.dumps({"message": {"content": content}}).encode())
        self.assertIsNone(res.error)
        self.assertEqual(res.behavior, "passing")

    def test_is_ready_false_on_non_json(self):
        _Handler.reply = (200, b"not json")
        self.assertFalse(self.vlm.is_ready())


class ParseTest(unittest.TestCase):
    def test_percent_confidence_and_unknown_behavior(self):
        r = BehaviorVLM._parse(json.dumps({"behavior": "dancing", "confidence": 95, "reason": ""}), 0.1)
        self.assertEqual(r.behavior, "unclear")
        self.assertAlmostEqual(r.confidence, 0.95)

    def test_non_object_json(self):
        r = BehaviorVLM._parse('"passing"', 0.1)
        self.assertEqual(r.error, "parse_error")


if __name__ == "__main__":
    unittest.main()
