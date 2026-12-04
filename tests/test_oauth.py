"""水鱼 OAuth 客户端的最小单元测试。"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))
if str(PLUGIN_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT.parent))

os.environ.setdefault("ASTRBOT_ROOT", str(PLUGIN_ROOT / "tests" / "_out" / "oauth" / "astrbot_root"))

from astrbot_plugin_maimai_b50.b50.divingfish_oauth import DivingFishOAuth, _decode_jwt_sub  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    form = {}

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8")
        Handler.form = {k: v[0] for k, v in parse_qs(body).items()}
        payload = json.dumps({"access_token": "oauth-token", "token_type": "Bearer", "expires_in": 300}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class OAuthTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    async def test_token_for_subject_uses_on_behalf_of(self):
        oauth = DivingFishOAuth(
            auth_base=f"http://127.0.0.1:{self.port}",
            client_id="cid",
            client_secret="secret",
        )
        try:
            token = await oauth.token_for_subject("sub:900001")
        finally:
            await oauth.close()
        self.assertEqual(token, "oauth-token")
        self.assertEqual(Handler.form.get("grant_type"), "urn:diving-fish:params:oauth:grant-type:on-behalf-of")
        self.assertEqual(Handler.form.get("subject"), "sub:900001")
        self.assertEqual(Handler.form.get("client_id"), "cid")
        self.assertEqual(Handler.form.get("client_secret"), "secret")
        self.assertIn("prober.records.write", Handler.form.get("scope", ""))

    def test_decode_jwt_sub(self):
        payload = base64.urlsafe_b64encode(json.dumps({"sub": "900001"}).encode()).rstrip(b"=").decode()
        token = f"header.{payload}.signature"
        self.assertEqual(_decode_jwt_sub(token), "900001")
        self.assertEqual(_decode_jwt_sub("not-a-jwt"), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
