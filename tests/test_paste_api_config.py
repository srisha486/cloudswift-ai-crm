"""Exercise the shared API URL, receipt contract and both frontend copies.

No real CRM database, API key, Gemini call or network deployment is needed.
Run from the repository root with python -m pytest -q tests/test_paste_api_config.py.
"""
import ast
from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import cloudswift_api as client


def load_file(name, file):
    spec = spec_from_file_location(name, file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def response(code, body):
    result = Mock(status_code=code)
    result.json.return_value = body
    return result


RECEIPT = {
    "state": "SAVED",
    "conversation_id": "CONV-ONE",
    "client_id": "CLT-ONE",
    "client_name": "Demo Person",
    "linked_deals": 1,
    "follow_up_tasks": 1,
}


class ConfigTests(unittest.TestCase):
    def test_env_default_and_precedence(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True):
            env = Path(temp) / ".env"
            self.assertEqual(client.get_api_url(env_file=env), client.DEFAULT_API_URL)
            env.write_text("GEMINI_API_KEY=not-a-real-key\nCLOUDSWIFT_API_URL=https://crm.example.test/api/\n")
            self.assertEqual(client.get_api_url(env_file=env), "https://crm.example.test/api")
            self.assertNotIn("GEMINI_API_KEY", os.environ)
            os.environ[client.URL_VAR] = "http://127.0.0.1:9000/"
            self.assertEqual(client.get_api_url(env_file=env), "http://127.0.0.1:9000")

    def test_invalid_explicit_url_fails_closed(self):
        for url in ("", "not-a-url", "ftp://server", "https://u:p@server",
                    "https://server?x=1", "https://server/#x", "http://server:bad",
                    "http://server:99999", "http://bad host", "http://server\\x"):
            with self.subTest(url=url), patch.dict(os.environ, {client.URL_VAR: url}):
                with self.assertRaises(ValueError):
                    client.get_api_url()


@patch.dict(os.environ, {"CLOUDSWIFT_API_KEY": "t"*43, "CLOUDSWIFT_API_URL": "https://crm.example.test"})
class HttpClientTests(unittest.TestCase):
    def test_health_uses_configured_url(self):
        with patch.object(client.requests, "get", return_value=response(200, {"status": "ready"})) as get:
            self.assertTrue(client.backend_ready("https://crm.example.test"))
            get.assert_called_once_with("https://crm.example.test/health", timeout=2, allow_redirects=False)
        with patch.object(client.requests, "get", return_value=response(503, {"status": "ready"})):
            self.assertFalse(client.backend_ready("https://crm.example.test"))

    def test_post_connects_only_to_configured_backend(self):
        with patch.object(client.requests, "post") as post:
            client.post_ingestion("https://crm.example.test", "/CONV-ONE/decision",
                                  {"confirm": True}, read_timeout=100)
            post.assert_called_once_with(
                "https://crm.example.test/api/v1/ingestions/CONV-ONE/decision",
                json={"confirm": True},
                timeout=(4, 100),
                allow_redirects=False, headers={"X-API-Key": "t"*43},
                headers={"X-API-Key": "test-key"},
            )
            

    def test_receipt_verified_on_configured_backend(self):
        with patch.object(client.requests, "get", return_value=response(200, RECEIPT)) as get:
            self.assertEqual(client.fetch_receipt("https://crm.example.test", "CONV-ONE"),
                             ("CLT-ONE", "Demo Person", 1, 1))
            get.assert_called_once_with(
                "https://crm.example.test/api/v1/ingestions/CONV-ONE/receipt",
                timeout=(4, 10), allow_redirects=False, headers={"X-API-Key": "t"*43},
            )

    def test_explicit_missing_receipt(self):
        with patch.object(client.requests, "get", return_value=response(
            404, {"detail": "Saved conversation not found."}
        )):
            self.assertIsNone(client.fetch_receipt("https://crm.example.test", "CONV-ONE"))

    def test_unavailable_or_invalid_receipts_are_not_success(self):
        for status, body in (
            (404, {"detail": "Not Found"}),
            (401, {}), (403, {}), (503, {}), (307, RECEIPT), (200, []),
            (200, dict(RECEIPT, conversation_id="CONV-OTHER")),
            (200, dict(RECEIPT, state="REVIEW")),
            (200, dict(RECEIPT, linked_deals=-1)),
            (200, dict(RECEIPT, follow_up_tasks=True)),
        ):
            with self.subTest(status=status, body=body), patch.object(
                client.requests, "get", return_value=response(status, body)
            ):
                with self.assertRaises(client.ReceiptUnavailable):
                    client.fetch_receipt("https://crm.example.test", "CONV-ONE")
        with patch.object(client.requests, "get", side_effect=requests.Timeout):
            with self.assertRaises(client.ReceiptUnavailable):
                client.fetch_receipt("https://crm.example.test", "CONV-ONE")


class ReceiptRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "test.db"
        self.db = load_file("_receipt_test_database", ROOT / "database.py")
        self.db.initialize_database(self.db_path)
        extraction = ModuleType("extraction")
        extraction.Conversation = SimpleNamespace
        main = ModuleType("main")
        main.preview = Mock()
        main.save_reviewed = Mock()
        # Import the real root FastAPI module with unrelated AI services
        # stubbed only during import. All receipt SQL uses the real schema.
        with patch.dict(sys.modules, {"database": self.db, "extraction": extraction, "main": main}):
            self.api = load_file("_receipt_test_api", ROOT / "api.py")
        self.api.get_connection = lambda: self.db.get_connection(self.db_path)
        env = patch.dict(os.environ, {"CLOUDSWIFT_API_KEY":"t"*43})
        env.start()
        self.addCleanup(env.stop)
        self.http = TestClient(self.api.app, headers={"X-API-Key":"t"*43})
        self.addCleanup(self.http.close)

    def seed(self):
        with closing(self.api.get_connection()) as db, db:
            db.execute("INSERT INTO clients(client_id,full_name) VALUES('CLT-ONE','Demo Person')")
            db.execute("INSERT INTO clients(client_id,full_name) VALUES('CLT-TWO','Other Demo')")
            db.execute("""INSERT INTO conversations
                (conversation_id,channel,raw_text,fingerprint,client_id,state)
                VALUES('CONV-ONE','Email','Synthetic text','fp1','CLT-ONE','LINKED')""")
            db.execute("""INSERT INTO conversations
                (conversation_id,channel,raw_text,fingerprint,state)
                VALUES('CONV-PENDING','Email','Pending text','fp2','PENDING')""")
            db.execute("""INSERT INTO conversations
                (conversation_id,channel,raw_text,fingerprint,client_id,state)
                VALUES('CONV-TWO','Email','Other text','fp3','CLT-TWO','LINKED')""")
            db.execute("INSERT INTO deals(deal_id,client_id) VALUES('DEAL-ONE','CLT-ONE')")
            db.execute("INSERT INTO deals(deal_id,client_id) VALUES('DEAL-TWO','CLT-TWO')")
            db.execute("INSERT INTO conversation_deals VALUES('CONV-ONE','DEAL-ONE','CLT-ONE')")
            db.execute("INSERT INTO conversation_deals VALUES('CONV-TWO','DEAL-TWO','CLT-TWO')")
            db.execute("""INSERT INTO tasks(task_id,conversation_id,client_id,
                deal_id,description,source_text,date_confidence)
                VALUES('TASK-ONE','CONV-ONE','CLT-ONE','DEAL-ONE','Demo task','Synthetic text','MISSING')""")

    def test_linked_receipt_exact_and_read_only(self):
        self.seed()
        before = self.db_path.read_bytes()
        result = self.http.get("/api/v1/ingestions/CONV-ONE/receipt")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json(), RECEIPT)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(self.db_path.read_bytes(), before)
        self.assertEqual(self.http.get("/api/v1/ingestions/CONV-TWO/receipt").json()["follow_up_tasks"], 0)

    def test_pending_unknown_and_unrelated_ids_are_not_saved(self):
        self.seed()
        for key in ("CONV-PENDING", "CONV-MISSING", "not-an-id", "CONV-ONE%27%20OR%201%3D1"):
            with self.subTest(key=key):
                result = self.http.get(f"/api/v1/ingestions/{key}/receipt")
                self.assertEqual(result.status_code, 404)
                self.assertEqual(result.json()["detail"], "Saved conversation not found.")
                self.assertEqual(result.headers["cache-control"], "no-store")

    def test_db_error_is_503(self):
        self.api.get_connection = Mock(side_effect=sqlite3.OperationalError("private path"))
        result = self.http.get("/api/v1/ingestions/CONV-ONE/receipt")
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private path", result.text)

    def test_existing_routes_retained(self):
        paths = self.http.get("/openapi.json").json()["paths"]
        for path, method in (
            ("/health", "get"), ("/api/v1/ingestions", "post"),
            ("/api/v1/ingestions/{ingest_id}/decision", "post"),
            ("/api/v1/ingestions/{conversation_id}/receipt", "get"),
        ):
            self.assertIn(method, paths[path])


class FrontendTests(unittest.TestCase):
    """Test the actual submit functions without loading Streamlit or its UI."""
    def copies(self):
        for file, timeout in (
            (ROOT / "frontend.py", 300),
            (ROOT / "Paste-to- record" / "frontend.py", 100),
        ):
            tree = ast.parse(file.read_text(encoding="utf8"))
            imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
            for node in imports:
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
                self.assertFalse(set(names) & {"sqlite3", "database"})
            fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "submit")
            env = {
                "API": "https://crm.example.test", "requests": requests,
                "ReceiptUnavailable": client.ReceiptUnavailable,
                "post_ingestion": Mock(), "fetch_receipt": Mock(),
                "state": SimpleNamespace(pending={"ingest_id": "CONV-ONE"}),
                "st": Mock(), "finish": Mock(),
            }
            exec(compile(ast.Module(body=[fn], type_ignores=[]), str(file), "exec"), env)
            yield env, timeout

    def test_success_and_preview_keep_original_contract(self):
        for env, timeout in self.copies():
            env["post_ingestion"].return_value = response(200, {"state": "REVIEW", "ingest_id": "CONV-ONE"})
            self.assertEqual(env["submit"]("", {"text": "demo"})["state"], "REVIEW")
            env["post_ingestion"].assert_called_once_with(env["API"], "", {"text": "demo"}, read_timeout=timeout)
            env["fetch_receipt"].assert_not_called()

    def test_timeout_or_expired_decision_recovers_persisted_record(self):
        for env, _ in self.copies():
            for lost in (True, False):
                with self.subTest(lost=lost):
                    env["post_ingestion"].side_effect = requests.Timeout if lost else None
                    env["post_ingestion"].return_value = response(404, {})
                    env["fetch_receipt"].return_value = ("CLT-ONE", "Demo Person", 1, 1)
                    self.assertEqual(env["submit"]("/CONV-ONE/decision", {"confirm": True}),
                                     {"state": "SAVED", "conversation_id": "CONV-ONE"})
                    env["fetch_receipt"].assert_called_with(env["API"], "CONV-ONE")
                    env["finish"].assert_not_called()

    def test_receipt_outage_does_not_clear_review_or_claim_success(self):
        for env, _ in self.copies():
            env["post_ingestion"].return_value = response(404, {})
            env["fetch_receipt"].side_effect = client.ReceiptUnavailable
            self.assertEqual(env["submit"]("/CONV-ONE/decision", {"confirm": True}), {})
            env["st"].error.assert_called_once()
            env["finish"].assert_not_called()
            self.assertEqual(env["state"].pending, {"ingest_id": "CONV-ONE"})

    def test_cancel_does_not_use_receipt_when_confirmed(self):
        for env, _ in self.copies():
            env["post_ingestion"].return_value = response(200, {"state": "CANCELLED"})
            self.assertEqual(env["submit"]("/CONV-ONE/decision", {"confirm": False}),
                             {"state": "CANCELLED"})
            env["fetch_receipt"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
