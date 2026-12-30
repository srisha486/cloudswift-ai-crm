"""Local-only HTTP integration checks; all writes target disposable SQLite."""
import ast
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing, ExitStack
from unittest.mock import patch, Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src import router as scores
from approval_queue import router as approvals
from client_memory import router as memory
from client_memory import memory_service as ms
import live_sync

ROOT = Path(__file__).resolve().parents[1]


class RemainingFrontendTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.root / "data" / "cloudswift.db"
        self.path.parent.mkdir()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript((ROOT / "database_schema.sql").read_text(encoding="utf-8-sig"))
            db.execute("INSERT INTO clients(client_id,full_name) VALUES ('C','QA Person')")
            db.execute("""INSERT INTO conversations(conversation_id,channel,raw_text,fingerprint,
                client_id,state,conversation_datetime) VALUES
                ('X','WhatsApp','Approved budget INR 1800000','fp','C','LINKED','2027-01-01')""")
            db.execute("""INSERT INTO deals(deal_id,client_id,title,current_budget_inr,budget_status)
                VALUES ('D','C','QA CRM',1800000,'CONFIRMED')""")
            db.execute("INSERT INTO conversation_deals VALUES ('X','D','C')")
        for module, key, val in [
            (scores.data, "DB_PATH", self.path),
            (approvals.service, "DB_PATH", str(self.path)),
            (approvals, "__file__", str(self.root / "approval_queue" / "router.py")),
            (ms, "DEFAULT_DB_PATH", self.path),
            (ms, "DATA_DIR", self.path.parent),
        ]:
            self.stack.enter_context(patch.object(module, key, val))
        self.store = Mock()
        self.store.count.return_value = 1
        self.store.get_indexed_fingerprints.return_value = {}
        self.store.upsert_conversation.return_value = 1
        self.stack.enter_context(patch.object(memory, "_store", self.store))
        self.stack.enter_context(patch.object(ms, "has_live_gemini", return_value=False))
        approvals.service.init_db()
        app = FastAPI()
        for router in (scores.router, approvals.router, memory.router):
            app.include_router(router)
        self.client = self.stack.enter_context(TestClient(app))

    def sql(self, query, params=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(query, params).fetchall()

    def test_score_get_no_write_and_edit(self):
        old = self.client.get("/scores/D").json()
        self.assertEqual(self.client.get("/scores").json()["count"], 1)
        self.assertEqual(self.sql("SELECT count(*) FROM deal_scores"), [(0,)])
        body = dict(old["score_inputs"], expected_revision=old["revision"],
                    stage="Qualified", value=2000000, urgent=True, sentiment="Positive")
        result = self.client.put("/scores/D/edit", json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["saved"])
        self.assertNotEqual(old["revision"], result.json()["revision"])
        self.assertEqual(self.sql("SELECT stage,current_budget_inr,status FROM deals"), [("Qualified",2000000,None)])
        self.assertEqual(self.sql("SELECT lead_score FROM deal_scores"), [(result.json()["lead_score"],)])
        self.assertIn("sentiment", result.json()["manual_overrides"])
        self.assertEqual(self.client.put("/scores/D/edit", json=body).status_code, 409)
        self.assertEqual(self.client.post("/scores/D/calculate").status_code, 200)
        self.assertTrue(self.client.get("/scores/D").json()["score_inputs"]["urgent"])
        with self.assertRaises(scores.data.ScoreConflict):
            scores.data.save_score_result("D", "X", old["score_inputs"], scores.score_deal(old["score_inputs"]),
                expected_revision=old["revision"], db_path=self.path)
        self.assertEqual(self.sql("SELECT current_budget_inr FROM deals"), [(2000000,)])

    def test_invalid_score_edit(self):
        old = self.client.get("/scores/D").json()
        body = dict(old["score_inputs"], expected_revision=old["revision"])
        for changes in ({"value": -1}, {"urgent": "true"}, {"value": 2.5}, {"stage": "Invalid"}):
            self.assertEqual(self.client.put("/scores/D/edit", json=body | changes).status_code, 422)
        self.assertEqual(self.sql("SELECT count(*) FROM deal_scores"), [(0,)])

    def test_approval_tables_initialized_by_server(self):
        self.sql("DROP TABLE approval_audit")
        self.sql("DROP TABLE approval_queue")
        live_sync.LiveSync(self.path).initialize()
        self.assertEqual(self.client.get("/approvals").json()["count"], 0)

    def manual(self):
        body = dict(deal_name="QA CRM", recipient="QA Person", channel="Email",
                    draft_message="Synthetic follow-up", deal_score=80, risk_status="Low",
                    due_date="2099-01-25")
        response = self.client.post("/approvals", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["status"], "Pending")
        self.assertEqual(self.client.post("/approvals", json=body | {"deal_score":101}).status_code, 422)
        return response.json()

    def test_manual_review_and_audit(self):
        first = self.manual()
        url = f'/approvals/{first["id"]}'
        body = {"expected_revision":first["revision"], "reviewed_by":"QA Reviewer"}
        edited = self.client.put(url+"/edit", json=body | {"draft_message":"Updated text"})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(self.client.post(url+"/approve", json=body).status_code, 409)
        self.assertEqual(len(self.client.get(url+"/audit").json()), 2)
        body["expected_revision"] = edited.json()["revision"]
        result = self.client.post(url+"/approve", json=body | {"draft_message":"Final reviewed message"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["draft_message"], "Final reviewed message")
        self.assertEqual(result.json()["status"], "Approved")
        self.assertEqual(self.client.post(url+"/approve", json=body).status_code, 409)
        self.assertEqual([e["action"] for e in self.client.get("/approvals/audit").json()],
                         ["Approved", "Edited", "Created"])

    def test_rejection_requires_reason(self):
        first = self.manual()
        url = f'/approvals/{first["id"]}/reject'
        body = {"expected_revision":first["revision"],"reviewed_by":"QA Reviewer"}
        self.assertEqual(self.client.post(url,json=body).status_code,422)
        self.assertEqual(self.client.post(url,json=body | {"reviewer_note":"QA rejected"}).json()["status"],"Rejected")

    def test_synthetic_import_gated(self):
        with patch.dict("os.environ", {"CLOUDSWIFT_ALLOW_QA_IMPORT":"0"}):
            self.assertEqual(self.client.post("/approvals/import-synthetic",
                    json={"confirm_synthetic_qa":True}).status_code,403)
        with patch.dict("os.environ", {"CLOUDSWIFT_ALLOW_QA_IMPORT":"1"}), patch.object(
                approvals.service, "import_from_datasets", return_value={"imported":0}) as importer:
            self.assertEqual(self.client.post("/approvals/import-synthetic",
                    json={"confirm_synthetic_qa":False}).status_code,422)
            self.assertEqual(self.client.post("/approvals/import-synthetic",
                    json={"confirm_synthetic_qa":True,"raw_limit":8}).status_code,200)
            importer.assert_called_once_with(raw_limit=8, extractions_limit=None)

    def test_memory_read_only_overview_and_no_fallback(self):
        with patch.object(ms, "_load_from_dataset_json", side_effect=AssertionError("fallback called")):
            r = self.client.get("/memory/overview")
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["source"],"sqlite")
            self.assertEqual(r.json()["conversation_count"],1)
            self.assertEqual(r.json()["channels_by_client"], {"C": ["WhatsApp"]})
            self.assertEqual(self.client.get("/memory/C/conversations").json()["conversations"][0]["conversation_id"],"X")
            self.store.upsert_conversation.assert_not_called()
            self.sql("DELETE FROM conversation_deals")
            self.sql("UPDATE conversations SET state='PENDING',client_id=NULL")
            self.assertEqual(self.client.get("/memory/overview").json()["conversation_count"],0)
            self.assertEqual(self.client.get("/memory/C/conversations").json()["conversations"],[])
        with patch.object(ms, "DEFAULT_DB_PATH", self.root/"missing.db"):
            self.assertEqual(self.client.get("/memory/overview").status_code,503)
            self.assertEqual(self.client.post("/memory/index?reset=true").status_code,503)
            self.store.reset.assert_not_called()

    def test_memory_citations_live_client_only(self):
        valid = {"conversation_id":"X","client_id":"C","conversation_date":"2027-01-01",
                 "channel":"WhatsApp","snippet":"Approved budget INR 1800000"}
        self.store.query_client.return_value = [
            valid | {"conversation_id":"STALE","snippet":"Other client budget INR 999999"},
            valid | {"snippet":"Outdated budget INR 999999"},
            valid,
        ]
        result = self.client.post("/memory/ask",json={"client_id":"C","question":"What is the approved budget?"})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["data_source"],"sqlite")
        self.assertEqual([c["conversation_id"] for c in result.json()["citations"]],["X"])
        self.assertNotIn("999999",result.json()["answer"])

    def test_live_read_panel_only_reads(self):
        import crm_frontend
        read = Mock(return_value={"count": 1})
        render = Mock()
        fake = Mock()
        fake.fragment.side_effect = lambda **kwargs: lambda call: call
        with patch.object(crm_frontend, "st", fake):
            crm_frontend.render_live_read(read, render, key="test")
        fake.fragment.assert_called_once_with(run_every=5)
        read.assert_called_once_with()
        render.assert_called_once_with({"count": 1})
        fake.rerun.assert_not_called()

    def test_no_direct_data_services_in_migrated_uis(self):
        forbidden = {"sqlite3", "database", "score_risk_data", "score_and_risk",
                     "approval_service", "memory_service", "memory_store", "chromadb"}
        for rel in ("src/score_risk_ui.py","client_memory/ui.py","approval_queue/ui.py"):
            code = (ROOT/rel).read_text(encoding="utf-8")
            tree = ast.parse(code)
            names = []
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    names.extend(a.name for a in n.names)
                elif isinstance(n, ast.ImportFrom):
                    names.append(n.module or "")
                    names.extend(a.name for a in n.names)
            self.assertFalse({part for name in names for part in name.split(".")} & forbidden,rel)
            self.assertIn("render_live_read(",code)
            self.assertIn("get_api_url()",code)


if __name__ == "__main__":
    unittest.main()
