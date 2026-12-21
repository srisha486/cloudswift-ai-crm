"""Offline regression for the Rahul follow-up. Uses a disposable SQLite database."""
import json
import unittest
from contextlib import closing, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
import app
import main
import database
from extraction import validate_preview

FIRST = "Rahul Sharma, ABC Technologies, rahul@example.com. We need cloud migration services."
QUOTE = "please email me the proposal by 24 December 2026"
SECOND = f"Rahul Sharma, ABC Technologies, rahul@example.com. Following up on cloud migration, {QUOTE}."


def fixture(row):
    followup = row.text == SECOND
    contact = dict(full_name="Rahul Sharma", company_name="ABC Technologies",
                   email_raw="rahul@example.com", job_title=None, phone_raw=None)
    deal = dict(description="cloud migration" if followup else "cloud migration services",
                requirements=[], objections=[], competitors=[], budget_phrase=None,
                budget_evidence=None, budget_certainty=None, deadline_phrase=None)
    tasks = [dict(source_text=QUOTE, owner="SALESPERSON", due_phrase="24 December 2026",
                  deal_number=1)] if followup else []
    return validate_preview(row, json.dumps(dict(contact=contact, deals=[deal], tasks=tasks)))


class DealReviewTest(unittest.TestCase):
    def test_review_and_replay(self):
        with ExitStack() as stack:
            path = Path(stack.enter_context(TemporaryDirectory())) / "test.db"
            database.initialize_database(path)
            def connect():
                return database.get_connection(path)
            for module in (main, app):
                stack.enter_context(patch.object(module, "get_connection", connect))
            stack.enter_context(patch.object(main, "extract", fixture))
            client = stack.enter_context(TestClient(app.app))
            url = "/api/v1/ingestions"
            def post(text):
                response = client.post(url, json=dict(channel="Email", text=text,
                                       occurred_at="2026-12-21T16:00:00+05:30"))
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()
            def decide(data, **fields):
                return client.post(f"{url}/{data['ingest_id']}/decision",
                                   json=dict(confirm=True, **fields))
            self.assertEqual(client.get("/health").json(), {"status":"ready"})
            self.assertEqual(decide(post(FIRST)).json()["state"], "SAVED")
            follow = post(SECOND)
            match = follow["preview"]["matching"]
            self.assertEqual(match["action"], "AUTO_LINK")
            deal = match["deal_to_review"]["deal_id"]
            self.assertEqual(decide(follow).status_code, 409)
            self.assertEqual(decide(follow, deal_id="wrong", reviewer="Tester").status_code, 409)
            self.assertEqual(decide(follow, deal_id=deal).status_code, 409)
            self.assertEqual(decide(follow, deal_id=deal, reviewer="Tester").json()["state"], "SAVED")
            replay = post(SECOND)
            self.assertEqual(replay["action"], "SKIP_DUPLICATE_INTERACTION")
            self.assertEqual(replay["original_conversation_id"], follow["ingest_id"])
            with closing(connect()) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM deals").fetchone()[0], 1)
                results = db.execute("""
                    SELECT t.deal_id, t.client_id, t.due_date, c.reviewed_by
                    FROM tasks t JOIN conversations c USING (conversation_id, client_id)
                    JOIN conversation_deals USING (conversation_id, deal_id, client_id)
                    WHERE conversation_id=?
                """, (follow["ingest_id"],)).fetchall()
                self.assertEqual([tuple(r) for r in results],
                                 [(deal, match["client_id"], "2026-12-24", "Tester")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
