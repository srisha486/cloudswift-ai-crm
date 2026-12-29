"""Synthetic service authentication checks with no live credentials."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import cloudswift_api as client
import crm_auth
from security_limits import DemoLimits


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.key = "k" * 43
        env = patch.dict(os.environ, {crm_auth.NAME:self.key, client.URL_VAR:client.DEFAULT_API_URL})
        env.start()
        self.addCleanup(env.stop)
        app = FastAPI()
        app.add_middleware(DemoLimits, per_minute=1)
        app.add_middleware(crm_auth.ServiceKey, public_health=True)

        @app.get("/health")
        def health():
            return {"status":"ready"}

        @app.post("/memory/ask")
        def example():
            return {"ok":True}

        self.http = TestClient(app)
        self.addCleanup(self.http.close)

    def test_only_exact_health_is_public(self):
        self.assertEqual(self.http.get("/health").status_code, 200)
        for path in ["/health/", "/sync/health", "/docs", "/openapi.json",
                     "/scores", "/memory/clients", "/approvals", "/changes"]:
            with self.subTest(path=path):
                self.assertEqual(self.http.get(path).status_code,401)
        self.assertEqual(self.http.post("/health").status_code,401)

    def test_denied_before_request_limits(self):
        for headers in [{}, {"X-API-Key":"x"*43}, {"Authorization":"Bearer "+self.key},
                        [("X-API-Key", self.key), ("X-API-Key", self.key)]]:
            r = self.http.post("/memory/ask", headers=headers)
            self.assertEqual(r.status_code,401)
            self.assertNotIn(self.key, r.text)
            self.assertEqual(r.headers["cache-control"],"no-store")
        headers = {"X-API-Key":self.key}
        self.assertEqual(self.http.post("/memory/ask",headers=headers).status_code,200)
        self.assertEqual(self.http.post("/memory/ask",headers=headers).status_code,429)

    def test_missing_or_bad_configuration(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(crm_auth,"ENV_FILE",Path(folder)/".env"):
            del os.environ[crm_auth.NAME]
            for value in (None,"","short","a"*45+"\n"):
                if value is not None:
                    os.environ[crm_auth.NAME] = value
                with self.assertRaises(ValueError):
                    crm_auth.ServiceKey(None)

    def test_init_preserves_other_values_and_reuses_key(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(crm_auth,"ENV_FILE",Path(folder)/".env"):
            del os.environ[crm_auth.NAME]
            crm_auth.ENV_FILE.write_bytes(b"OTHER=unchanged")
            crm_auth.init_local()
            initial = crm_auth.ENV_FILE.read_bytes()
            self.assertTrue(initial.startswith(b"OTHER=unchanged\n"))
            self.assertEqual(len(crm_auth.service_key()),43)
            crm_auth.init_local()
            self.assertEqual(initial,crm_auth.ENV_FILE.read_bytes())

    def test_http_remote_and_untrusted_destinations_refused(self):
        with patch.object(client.requests,"request") as send:
            with self.assertRaises(client.ApiError):
                client.request_json("GET","/scores",api_url="https://other.example")
            os.environ[client.URL_VAR] = "http://remote.example"
            with self.assertRaises(client.ApiError):
                client.request_json("GET","/scores")
            send.assert_not_called()

    def test_unauthorized_message_safe(self):
        with patch.object(client.requests,"request") as send:
            send.return_value.status_code = 401
            with self.assertRaises(client.ApiError) as err:
                client.request_json("GET","/scores")
            self.assertNotIn(self.key,str(err.exception))
            self.assertEqual(err.exception.status_code,401)
            self.assertEqual(send.call_count,1)
