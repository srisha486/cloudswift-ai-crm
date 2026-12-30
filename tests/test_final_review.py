"""Local checks. No network or live customer data."""
import asyncio
from contextlib import closing
import importlib.util
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from crm_diagnostics import provider_options, RequestTiming
from review_crm_records import audit
from src.score_risk_data import has_vendor_comparison, load_score_risk_records
from src.score_and_risk import score_deal

ROOT = Path(__file__).resolve().parents[1]

class FinalReview(unittest.TestCase):
    def test_dates(self):
        spec = importlib.util.spec_from_file_location("review_extract", ROOT/"Paste-to- record"/"extraction.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for value in ("January 5, 2027","by Jan 5, 2027.", "5 January 2027","2027-01-05"):
            self.assertEqual(module.date(value),"2027-01-05")
        for value in ("February 30, 2027","January 5","01/05/27",None):
            self.assertIsNone(module.date(value))

    def test_vendor_language(self):
        self.assertTrue(has_vendor_comparison("We are also comparing two other vendors."))
        self.assertTrue(has_vendor_comparison("Client: I'm evaluating other providers."))
        for text in ("We are not comparing other vendors.","No other vendors.","Are you comparing other vendors?"):
            self.assertFalse(has_vendor_comparison(text))

    def test_record_audit_and_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript((ROOT/"database_schema.sql").read_text(encoding="utf-8-sig"))
                db.execute("INSERT INTO clients(client_id) VALUES ('C')")
                db.execute("""INSERT INTO conversations(conversation_id,channel,raw_text,fingerprint,
                          client_id,state) VALUES ('X','WhatsApp','We are also comparing two other vendors.','fp','C','LINKED')""")
                db.execute("INSERT INTO deals(deal_id,client_id,budget_status) VALUES ('D','C','CONFIRMED')")
                db.execute("INSERT INTO conversation_deals VALUES ('X','D','C')")
                db.execute("CREATE TABLE approval_queue(id INTEGER, status TEXT,deal_id TEXT,conversation_id TEXT,due_date TEXT)")
                db.execute("INSERT INTO approval_queue VALUES(1,'Pending','D','X','')")
                db.commit()
                before = path.read_bytes()
                report = audit(path)
                self.assertEqual(report['Unclassified deals'],1)
                self.assertEqual(report['Pending drafts missing due dates'],1)
                self.assertEqual(path.read_bytes(),before)
                inputs=load_score_risk_records(path)[0]['score_inputs']
                self.assertTrue(inputs['competitor'])
                score=score_deal(inputs)
                self.assertIn('competitor_comparison',score['risk_flags'])
                self.assertEqual(score['risk_level'],'Low')
                db.execute("INSERT INTO deals(deal_id,client_id) VALUES ('E','C')")
                db.execute("INSERT INTO conversation_deals VALUES ('X','E','C')")
                db.commit()
                self.assertFalse(any(r['score_inputs']['competitor'] for r in load_score_risk_records(path)))

    def test_ipv4_opt_in(self):
        with patch.dict(os.environ,{'CLOUDSWIFT_GEMINI_IPV4':'0'}):
            self.assertNotIn("client_args",provider_options())
        with patch.dict(os.environ,{'CLOUDSWIFT_GEMINI_IPV4':'1'}),patch('urllib.request.getproxies',return_value={}),patch('crm_diagnostics.http_backend') as backend:
            transport=backend.return_value.HTTPTransport
            options=provider_options()
            transport.assert_called_once_with(local_address='0.0.0.0')
            self.assertEqual(options['timeout'],22000)
            self.assertIs(options['client_args']['transport'],transport.return_value)
        with patch.dict(os.environ,{'CLOUDSWIFT_GEMINI_IPV4':'1'}),patch('urllib.request.getproxies',return_value={'https':'proxy'}):
            self.assertNotIn('client_args',provider_options())

    def test_request_logging(self):
        async def response(scope,receive,send):
            await send({'type':'http.response.start','status':429})
        async def noop(message):
            pass
        with self.assertLogs("uvicorn.error",level="INFO") as logs:
            asyncio.run(RequestTiming(response)({'type':'http','method':'POST','path':'/memory/ask',
                'query_string':b'private-demo','headers':[(b'x-api-key',b'private-demo')]},None,noop))
        joined=' '.join(logs.output)
        self.assertIn('status=429',joined)
        self.assertIn('elapsed_ms=',joined)
        self.assertNotIn('private-demo',joined)

    def test_earliest_sales_task(self):
        from approval_queue.router import _CANDIDATES
        with closing(sqlite3.connect(":memory:")) as db:
            db.row_factory = sqlite3.Row
            db.executescript((ROOT/"database_schema.sql").read_text(encoding="utf-8-sig"))
            db.execute("INSERT INTO clients(client_id) VALUES ('C')")
            db.execute("""INSERT INTO conversations(conversation_id,channel,raw_text,fingerprint,
                       client_id,state) VALUES ('X','WhatsApp','Proposal demo','fp','C','LINKED')""")
            db.execute("INSERT INTO deals(deal_id,client_id,status) VALUES ('D','C','OPEN')")
            db.execute("INSERT INTO conversation_deals VALUES ('X','D','C')")
            for day,actor in ((8,'SALESPERSON'),(5,'SALESPERSON'),(2,'CLIENT')):
                db.execute("""INSERT INTO tasks(task_id,conversation_id,client_id,deal_id,description,
                   owner,source_text,due_date,date_confidence) VALUES (?,'X','C','D','demo',?,'demo',?,'EXPLICIT')""",
                   (str(day),actor,f'2027-01-0{day}'))
            self.assertEqual(db.execute(_CANDIDATES,('D','D')).fetchone()['task_due'],'2027-01-05')
