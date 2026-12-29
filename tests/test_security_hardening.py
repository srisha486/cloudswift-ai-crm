"""Synthetic fixtures; no Gemini credentials or real database required."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from security_limits import DemoLimits
from copilot.secure_query import run_readonly_query, format_rows

class TestSQL(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "test.db"
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("""
              CREATE TABLE clients(client_id TEXT, full_name TEXT, company_name TEXT);
              CREATE TABLE deals(deal_id TEXT, client_id TEXT, current_budget_inr INTEGER);
              CREATE TABLE deal_scores(deal_id TEXT, lead_score INTEGER, risk_level TEXT);
              CREATE TABLE conversations(raw_text TEXT);
              INSERT INTO clients VALUES('C1','Demo','Demo Company');
              INSERT INTO deals VALUES('D1','C1',2200000);
              INSERT INTO deal_scores VALUES('D1',70,'Low');
              INSERT INTO conversations VALUES('synthetic');
            """)
    def run_sql(self, q):
        return run_readonly_query(self.db, q)
    def test_numeric_aggregate(self):
        rs = self.run_sql("SELECT SUM(current_budget_inr) AS total FROM deals")
        self.assertEqual(rs["rows"], [{"total": 2200000}])
        self.assertIn("2200000", format_rows(rs["rows"]))
    def test_join(self):
        rs = self.run_sql("SELECT full_name, lead_score, risk_level FROM clients JOIN deals USING(client_id) LEFT JOIN deal_scores USING(deal_id)")
        self.assertEqual(rs["rows"][0], {"full_name":"Demo","lead_score":70,"risk_level":"Low"})
    def test_count_and_cte(self):
        self.assertEqual(self.run_sql("SELECT count(*) AS n FROM deals")["rows"], [{"n":1}])
        self.assertEqual(self.run_sql("WITH q AS (SELECT current_budget_inr FROM deals) SELECT sum(current_budget_inr) AS total FROM q")["rows"], [{"total":2200000}])
    def test_rejected_queries(self):
        for q in ("DELETE FROM deals", "SELECT * FROM conversations", "SELECT * FROM sqlite_master",
                  "SELECT load_extension('test')", "SELECT 42", "SELECT * FROM deals; DELETE FROM deals",
                  "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT * FROM c",
                  "SELECT current_budget_inr AS x, client_id AS x FROM deals"):
            with self.subTest(q=q), self.assertRaises(ValueError):
                self.run_sql(q)
        self.assertEqual(self.run_sql("SELECT count(*) AS n FROM deals")["rows"], [{"n":1}])
    def test_result_cap(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executemany("INSERT INTO deals VALUES(?,?,?)", [(str(i),"C1",i) for i in range(101)])
            conn.commit()
        with self.assertRaises(ValueError):
            self.run_sql("SELECT deal_id FROM deals")
        self.assertEqual(len(self.run_sql("SELECT deal_id FROM deals LIMIT 5")["rows"]),5)
    def test_missing_does_not_create(self):
        missing = self.db.with_name("missing.db")
        with self.assertRaises(ValueError):
            run_readonly_query(missing, "SELECT * FROM deals")
        self.assertFalse(missing.exists())
    def test_unsupported_and_null(self):
        self.assertIn("not supported",format_rows(self.run_sql("SELECT 'UNSUPPORTED' AS status;")["rows"]))
        self.assertIn("Not recorded", format_rows([{"budget":None}]))

class Body(BaseModel):
    text: str

def app_for_tests(**limits):
    app=FastAPI()
    @app.get("/health")
    def health():
        return {"status":"ready"}
    @app.post("/example")
    def example(body: Body):
        return {"text":body.text}
    app.add_middleware(DemoLimits, **limits)
    return app

class TestLimits(unittest.TestCase):
    def test_limit_and_get(self):
        with TestClient(app_for_tests(per_minute=2)) as client:
            self.assertEqual(client.post("/example",json={"text":"first"}).json(),{"text":"first"})
            self.assertEqual(client.post("/example",json={"text":"second"}).status_code,200)
            self.assertEqual(client.post("/example",json={"text":"third"}).status_code,429)
            self.assertEqual(client.get("/health").status_code,200)
    def test_body_cap_and_recovery(self):
        with TestClient(app_for_tests(max_body=100)) as client:
            self.assertEqual(client.post("/example",json={"text":"x"*200}).status_code,413)
            self.assertEqual(client.post("/example",json={"text":"ok"}).status_code,200)
    def test_invalid_json_is_still_validated(self):
        with TestClient(app_for_tests()) as client:
            self.assertEqual(client.post("/example",json={}).status_code,422)
    def test_streamed_body_cap(self):
        with TestClient(app_for_tests(max_body=100)) as client:
            self.assertEqual(client.post("/example",content=iter([b"x"*60,b"x"*60])).status_code,413)

if __name__ == "__main__":
    unittest.main()
