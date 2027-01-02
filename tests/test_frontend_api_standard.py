"""Regression tests for the common frontend client and read-only status panel."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import requests
import cloudswift_api as api
import crm_frontend as ui

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://example.test/crm"


def response(status=200, data=None):
    reply = Mock(status_code=status)
    reply.json.return_value = data
    return reply


def snapshot(**overrides):
    return {
        "status": "ready", "running": True, "latest_version": 7,
        "checkpoints": {"deals": 7, "memory": 7},
        "errors": {}, "interval_seconds": 5,
        "last_poll": datetime.now(timezone.utc).isoformat(),
        **overrides,
    }


@patch.dict("os.environ", {"CLOUDSWIFT_API_URL": BASE, "CLOUDSWIFT_API_KEY": "t"*43})
class CommonClientTests(unittest.TestCase):
    def test_local_configured_url_and_no_redirect(self):
        with patch.object(api.requests, "request", return_value=response(data={"scores": []})) as send:
            with patch.dict("os.environ", {"CLOUDSWIFT_API_URL": BASE}):
                self.assertEqual(api.request_json("GET", "/scores"), {"scores": []})
            send.assert_called_once_with("GET", BASE + "/scores", params=None,
                                         json=None, timeout=(4, 30), allow_redirects=False, headers={"X-API-Key": "t"*43})

    def test_post_json(self):
        with patch.object(api.requests, "request", return_value=response(data={"saved": True})) as send:
            api.request_json("POST", "/approvals/1/approve", api_url=BASE,
                             json_body={"reviewed_by": "Demo"})
            send.assert_called_once_with("POST", BASE + "/approvals/1/approve", params=None,
                                         json={"reviewed_by": "Demo"}, timeout=(4, 30), allow_redirects=False, headers={"X-API-Key": "t" * 43})

    def test_list_response_and_params(self):
        with patch.object(api.requests, "request", return_value=response(data=[])) as send:
            self.assertEqual(api.request_json("GET", "/changes", api_url=BASE, params={"after": 7}), [])
            self.assertEqual(send.call_args.kwargs["params"], {"after": 7})

    def test_invalid_paths_cannot_send_requests(self):
        with patch.object(api.requests, "request") as send:
            for path in ("https://bad.test/health", "//bad.test/x", "/../health", "/a/%2e%2e",
                         "/a%2fb", "/scores?x=y", "/a#x", "/a\\b", "/a//b", "/a/%252e", "/a\n"):
                with self.subTest(path=path):
                    with self.assertRaises(ValueError):
                        api.request_json("GET", path, api_url=BASE)
            send.assert_not_called()

    def test_invalid_url_methods_and_timeouts(self):
        with patch.object(api.requests, "request") as send:
            for kwargs in ({"api_url": "https://user:pass@example.test"},
                           {"api_url": "ftp://example.test"},
                           {"timeout": (0, 5)}, {"timeout": (4, float("inf"))},
                           {"timeout": (4, float("nan"))}, {"json_body": {"x": 1}}):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        api.request_json("GET", "/health", **kwargs)
            with self.assertRaises(ValueError):
                api.request_json("TRACE", "/health", api_url=BASE)
            send.assert_not_called()

    def test_http_errors_are_safe_and_not_retried(self):
        for status in (302, 400, 401, 403, 404, 409, 422, 429, 503):
            with self.subTest(status=status):
                with patch.object(api.requests, "request",
                                  return_value=response(status, {"detail": "PRIVATE_SERVER_DETAIL"})) as send:
                    with self.assertRaises(api.ApiError) as raised:
                        api.request_json("POST", "/approvals/1/approve", api_url=BASE)
                    self.assertEqual(raised.exception.status_code, status)
                    self.assertNotIn("PRIVATE_SERVER_DETAIL", str(raised.exception))
                    send.assert_called_once()

    def test_network_failure_is_uncertain_and_not_retried(self):
        with patch.object(api.requests, "request", side_effect=requests.Timeout("PRIVATE")) as send:
            with self.assertRaisesRegex(api.ApiError, "could not be confirmed"):
                api.request_json("POST", "/some_write", api_url=BASE)
            send.assert_called_once()

    def test_missing_json_or_wrong_shape(self):
        for data in (None, "unexpected", 12):
            with patch.object(api.requests, "request", return_value=response(data=data)):
                with self.assertRaises(api.ApiError):
                    api.request_json("GET", "/health", api_url=BASE)
        invalid = response()
        invalid.json.side_effect = ValueError("HTML")
        with patch.object(api.requests, "request", return_value=invalid):
            with self.assertRaises(api.ApiError):
                api.request_json("GET", "/health", api_url=BASE)

    def test_copilot_post_uses_server_once(self):
        result = {"answer": "Demo result", "sql": "SELECT 1", "rows": [{"x": 1}]}
        with patch.object(api.requests, "request", return_value=response(data=result)) as send:
            self.assertEqual(api.ask_copilot("  Demo question  ", api_url=BASE), result)
            send.assert_called_once_with("POST", BASE + "/copilot/ask", headers={"X-API-Key": "t" * 43}, params=None,
                                         json={"question": "Demo question"},
                                         timeout=(4, 300), allow_redirects=False)

    def test_copilot_rejects_invalid_rows(self):
        with patch.object(api.requests, "request", return_value=response(
                data={"answer": "x", "sql": "y", "rows": [1]})):
            with self.assertRaises(api.ApiError):
                api.ask_copilot("question", api_url=BASE)


@patch.dict("os.environ", {"CLOUDSWIFT_API_URL": BASE, "CLOUDSWIFT_API_KEY": "t"*43})
class SyncStatusTests(unittest.TestCase):
    def read(self, data):
        with patch.object(api.requests, "request", return_value=response(data=data)) as send:
            result = api.get_sync_snapshot(BASE)
            send.assert_called_once_with("GET", BASE + "/sync/health", headers={"X-API-Key": "t" * 43}, params=None,
                                         json=None, timeout=(2, 3), allow_redirects=False)
            return result

    def test_ready_requires_current_checkpoints(self):
        result = self.read(snapshot())
        self.assertEqual(result["latest_version"], 7)
        self.assertFalse(result["stale"])
        self.assertEqual(result["checkpoints"], {"deals": 7, "memory": 7})
        for invalid in (snapshot(checkpoints={"deals": 7, "memory": 6}),
                        snapshot(running=False), snapshot(errors={"memory": "Error"}),
                        snapshot(last_poll=None), snapshot(latest_version=True),
                        snapshot(checkpoints={"deals": True, "memory": 7}),
                        snapshot(status=[]), snapshot(interval_seconds=float("nan"))):
            with self.assertRaises(api.ApiError):
                self.read(invalid)

    def test_valid_starting_and_catching_up_states(self):
        start = self.read(snapshot(status="starting", latest_version=None, checkpoints={}, last_poll=None))
        self.assertEqual(start["status"], "starting")
        self.assertIsNone(start["latest_version"])
        lag = self.read(snapshot(status="catching_up", checkpoints={"deals": 7, "memory": 6}))
        self.assertEqual(lag["checkpoints"]["memory"], 6)

    def test_stale_poll(self):
        old = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        self.assertTrue(self.read(snapshot(last_poll=old))["stale"])

    def test_invalid_timestamp(self):
        for invalid in ("not-a-time", "2026-01-01T12:00:00"):
            with self.assertRaises(api.ApiError):
                self.read(snapshot(last_poll=invalid))

    def test_panel_only_registers_partial_read_only_refresh(self):
        callbacks = []
        fake = Mock()
        def fragment(*, run_every):
            self.assertEqual(run_every, 5)
            def decorate(callback):
                callbacks.append(callback)
                return callback
            return decorate
        fake.fragment = fragment
        with patch.object(ui, "st", fake), patch.object(ui, "get_sync_snapshot",
                side_effect=[self.read(snapshot()), self.read(snapshot(status="catching_up",
                    checkpoints={"deals": 7, "memory": 6}))]) as read:
            ui.render_sync_status(BASE)
            fake.success.assert_called_once()
            callbacks[0]()
            fake.info.assert_called_once()
            self.assertEqual(read.call_count, 2)
            fake.rerun.assert_not_called()
            fake.button.assert_not_called()

    def test_panel_warns_on_failure_and_preserves_form(self):
        fake = Mock(fragment=None)
        with patch.object(ui, "st", fake), patch.object(ui, "get_sync_snapshot",
                side_effect=api.ApiError("Could not reach backend.")):
            ui.render_sync_status(BASE)
        fake.warning.assert_called_once()
        fake.success.assert_not_called()
        fake.rerun.assert_not_called()
        fake.button.assert_called_once()

    def test_panel_does_not_claim_stale_status_ready(self):
        fake = Mock(fragment=None)
        with patch.object(ui, "st", fake), patch.object(ui, "get_sync_snapshot",
                return_value=self.read(snapshot(last_poll=(datetime.now(timezone.utc)
                    - timedelta(minutes=5)).isoformat()))):
            ui.render_sync_status(BASE)
        fake.warning.assert_called_once()
        fake.success.assert_not_called()

    def test_ui_sources_use_shared_helpers(self):
        for name in ("frontend.py", "Paste-to- record/frontend.py"):
            tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
            calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Name) and node.func.id == "render_sync_status"]
            self.assertEqual(len(calls), 1, name)
        tree = ast.parse((ROOT / "copilot/ui.py").read_text(encoding="utf-8"))
        self.assertFalse(any(isinstance(n, ast.ImportFrom) and n.module == "copilot.pipeline_copilot"
                             for n in ast.walk(tree)))
        self.assertTrue(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                            and n.func.id == "ask_copilot" for n in ast.walk(tree)))


if __name__ == "__main__":
    unittest.main()

