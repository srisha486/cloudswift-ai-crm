"""Run from the CRM root. Simulated provider errors, no live requests or secrets."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gemini_service as service


class FakeProviderError(Exception):
    def __init__(self, code, reason="error"):
        super().__init__(reason + " SYNTHETIC_PRIVATE_VALUE")
        self.code = code


class TestGeminiFailures(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.send = self.client.models.generate_content
        self.success = SimpleNamespace(text="synthetic answer")
        for mock in (patch.object(service, "APIError", FakeProviderError),
                     patch.object(service, "model_names", return_value=("primary", "backup")),
                     patch.object(service.time, "sleep")):
            mock.start()
            self.addCleanup(mock.stop)

    def run_request(self):
        return service.generate(self.client, contents="synthetic demo")

    def assert_rejected(self, code, reason):
        self.send.side_effect = FakeProviderError(code, reason)
        with self.assertNoLogs(service.log, level="INFO"):
            with self.assertRaises(RuntimeError) as err:
                self.run_request()
        self.assertNotIn("SYNTHETIC_PRIVATE_VALUE", str(err.exception))
        self.assertIn(str(code), str(err.exception))
        self.assertEqual(self.send.call_count, 1)

    def test_invalid_key(self):
        self.assert_rejected(400, "API_KEY_INVALID")

    def test_expired_key_reported_as_bad_request(self):
        self.assert_rejected(400, "API_KEY_EXPIRED")

    def test_permission_denied(self):
        self.assert_rejected(403, "PERMISSION_DENIED")

    def test_quota_fallback(self):
        self.send.side_effect = [FakeProviderError(429), self.success]
        with self.assertLogs(service.log, level="WARNING") as events:
            self.assertIs(self.run_request(), self.success)
        self.assertNotIn("SYNTHETIC_PRIVATE_VALUE", str(events.output))
        self.assertEqual([c.kwargs["model"] for c in self.send.call_args_list],
                         ["primary", "backup"])

    def test_all_models_rate_limited(self):
        self.send.side_effect = FakeProviderError(429)
        with self.assertLogs(service.log, level="WARNING") as events:
            with self.assertRaises(RuntimeError) as err:
                self.run_request()
        self.assertEqual(self.send.call_count, 2)
        self.assertIn("429", str(err.exception))
        self.assertNotIn("SYNTHETIC_PRIVATE_VALUE", str(err.exception) + str(events.output))

    def test_service_unavailable_retry(self):
        self.send.side_effect = [FakeProviderError(503), self.success]
        self.assertIs(self.run_request(), self.success)
        self.assertEqual([c.kwargs["model"] for c in self.send.call_args_list],
                         ["primary", "primary"])

    def test_empty_answer(self):
        self.send.return_value = SimpleNamespace(text=" ")
        with self.assertRaises(ValueError):
            self.run_request()

    def test_copilot_missing_both_keys(self):
        with patch("dotenv.load_dotenv", return_value=False):
            from copilot import pipeline_copilot as pipeline
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "", "GEMINI_API_KEY": ""}),                 patch.object(pipeline.genai, "Client") as create:
            with self.assertRaisesRegex(RuntimeError, "key is not configured"):
                pipeline.ask_pipeline_copilot("Synthetic question")
            create.assert_not_called()
