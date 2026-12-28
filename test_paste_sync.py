"""Offline regression suite. Never opens the project database."""
import sys
import json, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from fastapi.testclient import TestClient
import api, database, main, paste_review as corrections, paste_sync

root=Path(__file__).resolve().parent/"data"/"synthetic"
cases=json.loads((root/"duplicate_test_cases.json").read_text(encoding="utf-8-sig"))["test_cases"]
rows={r["conversation_id"]:r for r in json.loads((root/"raw_conversations.json").read_text(encoding="utf-8-sig"))["conversations"]}
base="/api/v1/ingestions"
def seed(db,case):
    for c in case["existing_client_records"]:
        cid=c["client_id"]
        db.execute("INSERT INTO clients(client_id,full_name,company_name) VALUES(?,?,?)",(cid,c["full_name"],c["company_name"]))
        for kind,key in [("PHONE","phone_numbers"),("EMAIL","email_addresses")]:
            for i in c[key]:
                v=i["value"]
                db.execute("INSERT INTO client_identifiers VALUES(?,?,?,?,?,1)",(cid,kind,v.lower(),v,bool(i.get("shared") or i.get("shared_with"))))
        for kind,key in [("PHONE","previous_phone_numbers"),("ALIAS","known_name_variants")]:
            for v in c[key]:
                db.execute("INSERT INTO client_identifiers VALUES(?,?,?,?,0,?)",(cid,kind,v.lower(),v,kind=="ALIAS"))

def attach(db,cid,conv,did=None,tid=None):
    r=rows[conv]
    db.execute("""INSERT INTO conversations(conversation_id,channel,conversation_datetime,raw_text,fingerprint,client_id,state)
        VALUES(?,?,?,?,?,?,'LINKED')""",(conv,r["channel"],r["conversation_datetime"],r["text"],database.fingerprint(r),cid))
    if did:
        db.execute("INSERT OR IGNORE INTO deals(deal_id,client_id,title) VALUES(?,?,'CRM')",(did,cid))
        db.execute("INSERT INTO conversation_deals VALUES(?,?,?)",(conv,did,cid))
    q=r["text"].splitlines()[0]
    db.execute("INSERT INTO extraction_evidence(conversation_id,client_id,deal_id,field_name,supporting_text) VALUES(?,?,?,'source',?)",(conv,cid,did,q))
    if tid:
        db.execute("""INSERT INTO tasks(task_id,conversation_id,client_id,deal_id,description,source_text,date_confidence)
                   VALUES(?,?,?,?,?,?,'MISSING')""",(tid,conv,cid,did,q,q))

class Backend(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path=Path(folder.name)/"test.db"
        database.initialize_database(path)
        database.initialize_database(path)
        for module in (api,main,corrections):
            mock=patch.object(module,"get_connection",lambda:database.get_connection(path))
            mock.start()
            self.addCleanup(mock.stop)
        self.path=path
        self.db=database.get_connection(path)
        self.addCleanup(self.db.close)
        self.client=TestClient(api.app)
        self.addCleanup(self.client.close)
        mock=patch.object(main,"extract",side_effect=AssertionError("Live AI disabled"))
        self.extract=mock.start()
        self.addCleanup(mock.stop)
    def tearDown(self):
        self.assertEqual([],self.db.execute("pragma foreign_key_check").fetchall())
        self.assertEqual("ok",self.db.execute("pragma quick_check").fetchone()[0])
    def post(self,url,data,status=200):
        r=self.client.post(url,json=data)
        self.assertEqual(status,r.status_code,r.text)
        return r.json()
    def decide(self,p,confirm,status=200,**kw):
        return self.post(base+"/"+p["ingest_id"]+"/decision",dict(confirm=confirm,**kw),status)
    def one(self,sql):
        return self.db.execute(sql).fetchone()[0]
    def test_matching_25(self):
        self.assertEqual(34,len(cases))
        self.assertEqual(34,len({c["test_case_id"] for c in cases}))
        for case in cases[:25]:
            with self.subTest(case=case["test_case_id"]),closing(sqlite3.connect(":memory:")) as db:
                db.executescript(database.SCHEMA)
                seed(db,case)
                orig=case["expected_database_state_after_resolution"].get("duplicate_of")
                if orig:
                    attach(db,case["existing_client_ids"][0],orig)
                action=case["expected_action"]
                cid=case["expected_matching_client_id"]
                ids=[orig] if orig else [cid] if action=="MANUAL_UPDATE" else sorted(case["possible_matching_client_ids"])
                self.assertEqual((action,cid,ids),database.check_duplicate(db,rows[case["incoming_conversation_id"]],case["extracted_identifiers"]))
    def manual(self,num,choice,action):
        c=cases[24+num]
        seed(self.db,c)
        self.db.commit()
        r=rows[c["incoming_conversation_id"]]
        contact={k:c["extracted_identifiers"][k] for k in ("full_name","company_name","job_title","phone_raw","email_raw")}
        self.extract.side_effect=lambda row:dict(conversation_id=row.conversation_id,contact=contact,deals=[],tasks=[])
        p=self.post(base,dict(channel=r["channel"],occurred_at=r["conversation_datetime"],text=r["text"]))
        self.decide(p,True,422)
        self.decide(p,True,409,choice="unknown",reviewer="Sales")
        self.decide(p,True,choice=choice,reviewer="Sales")
        self.assertEqual(action,c["expected_database_state_after_resolution"]["audit_entries"][0]["action"])
        self.assertEqual(action,json.loads(self.one("select review_reason from conversations"))["action"])
        self.assertEqual("Sales",self.one("select reviewed_by from conversations"))
        self.assertEqual(1,len(paste_sync.changes_after(0,self.path)))
        cid=self.one("select client_id from conversations")
        self.assertTrue(cid.startswith("CLT-") if choice=="NEW" else cid==choice)
    def test_m01(self): self.manual(1,"CL-029","CONFIRM_DUPLICATE")
    def test_m02(self): self.manual(2,"NEW","REJECT_DUPLICATE_SUGGESTION")
    def test_m03(self): self.manual(3,"CL-023","SELECT_EXISTING_CLIENT")
    def test_m04(self): self.manual(4,"NEW","CREATE_SEPARATE_CLIENT")
    def correction(self,n,op,src,convs,**extra):
        c=cases[24+n]
        seed(self.db,c)
        if n==5:
            self.db.execute("INSERT INTO clients(client_id,full_name) VALUES('PCL-001','Pooja Deshmukh')")
            v=c["extracted_identifiers"]
            self.db.execute("INSERT INTO client_identifiers VALUES('PCL-001','PHONE',?,?,0,1)",(v["phone_normalized"],v["phone_raw"]))
        if n==9:
            self.db.execute("INSERT INTO deals(deal_id,client_id) VALUES('DEAL-027','CL-027')")
        for args in convs:
            attach(self.db,src,*args)
        self.db.commit()
        before=[tuple(r) for r in self.db.execute("SELECT evidence_id,conversation_id,supporting_text FROM extraction_evidence")]
        b=dict(source_client_id=src,revision=0,reviewer="Kirthana",reason="Verified source",confirm=True,**extra)
        model,fn={"merge":(corrections.Merge,corrections.merge),"split":(corrections.Split,corrections.split),
                  "contact":(corrections.ContactChange,corrections.contact_change),"relink":(corrections.Relink,corrections.relink)}[op]
        with self.assertRaises(ValueError): fn(model(**dict(b,confirm=False)))
        result=fn(model(**b))
        with self.assertRaises(ValueError): fn(model(**b))
        self.assertEqual(1,len(paste_sync.changes_after(0,self.path)))
        self.assertEqual(result['action'],self.one("select action from paste_changes"))
        self.assertEqual("Kirthana",json.loads(self.one("select details from paste_changes"))["reviewer"])
        self.assertEqual(c["expected_database_state_after_resolution"]["audit_entries"][0]["action"],result["action"])
        self.assertEqual(before,[tuple(r) for r in self.db.execute("SELECT evidence_id,conversation_id,supporting_text FROM extraction_evidence")])
        return result["target_client_id"]
    def test_m05(self):
        self.correction(5,"merge","PCL-001",[("CONV-109","D","T")],target_client_id="CL-025")
        self.assertEqual(1,self.one("SELECT count(*) FROM clients"))
        self.assertEqual("CL-025",self.one("SELECT client_id FROM tasks"))
    def test_m06(self):
        ids=["CONV-008","CONV-039","CONV-096"]
        dst=self.correction(6,"split","CL-012",[("CONV-001",)]+[(cid,"DEAL-040",f"TASK-{115+i}") for i,cid in enumerate(ids)],
            conversation_ids=ids,full_name="Anita Desai",company_name="Ramanujan Textile Mills",phone_raw="+91 00000 10040")
        self.assertEqual([dst]*3,[r[0] for r in self.db.execute("select client_id from tasks")])
    def test_m07(self):
        self.correction(7,"contact","CL-014",[("CONV-162",)],conversation_id="CONV-162",phone_raw="0000020025")
        self.assertEqual(0,self.one("SELECT is_current FROM client_identifiers WHERE client_id='CL-014' AND raw_value='0000020025'"))
    def test_m08(self):
        self.correction(8,"relink","CL-011",[("CONV-159",None,"T")],conversation_id="CONV-159",target_client_id="CL-010")
        self.assertEqual("CL-010",self.one("SELECT client_id FROM tasks"))
    def test_m09(self):
        self.correction(9,"relink","CL-026",[("CONV-158","DEAL-026","T")],conversation_id="CONV-158",
                target_client_id="CL-027",from_deal_id="DEAL-026",to_deal_id="DEAL-027")
        self.assertEqual("DEAL-027",self.one("SELECT deal_id FROM tasks"))

    def demo_preview(self, n=1):
        body=dict(channel="WhatsApp",occurred_at="2026-12-24T09:00:00+05:30",
                  text=f"Maya Sen, Cedar Labs, maya{n}@cedar.example. CRM. I will send the proposal.")
        def fake(row):
            return dict(conversation_id=row.conversation_id, channel=row.channel,
                contact=dict(full_name="Maya Sen",company_name="Cedar Labs",email_raw=f"maya{n}@cedar.example",phone_raw=None,job_title=None),
                deals=[dict(description="CRM",deal_number=1,budget_inr=None,budget_phrase=None,
                     budget_certainty=None,budget_evidence=None,deadline_phrase=None,deadline=None,
                     objections=[],competitors=[],requirements=[])],
                tasks=[dict(deal_number=1,source_text="I will send the proposal.",owner="SALESPERSON",
                     due_phrase=None,due_date=None,date_confidence="MISSING")])
        self.extract.side_effect=fake
        return body,self.post(base,body)

    def test_save_replay_and_four_independent_readers(self):
        body,p=self.demo_preview()
        self.assertEqual([],paste_sync.changes_after(0,self.path))
        self.decide(p,False)
        self.assertEqual([],paste_sync.changes_after(0,self.path))
        p=self.post(base,body)
        self.decide(p,True)
        self.assertEqual('SKIP_DUPLICATE_INTERACTION',self.post(base,body)['action'])
        for i in range(4):
            ev,=paste_sync.changes_after(0,self.path)
            self.assertEqual(p['ingest_id'],ev['conversation_id'])
            self.assertEqual([self.one('select deal_id from deals')],ev['deal_ids'])
            self.assertEqual([self.one('select task_id from tasks')],ev['task_ids'])
            self.assertEqual(self.one('select client_id from clients'),ev['client_id'])
            self.assertEqual([],paste_sync.changes_after(ev['version'],self.path))
        self.assertEqual(1,self.one("select count(*) from tasks"))

    def test_atomic_failure(self):
        self.db.execute('BEGIN')
        paste_sync.ensure(self.db)
        self.db.execute("CREATE TRIGGER reject_test BEFORE INSERT ON paste_changes BEGIN SELECT RAISE(ABORT,'failed test write'); END")
        self.db.commit()
        body,p=self.demo_preview()
        self.decide(p,True,503)
        for table in ('conversations','deals','clients','tasks','extraction_evidence','paste_changes'):
            self.assertEqual(0,self.one("select count(*) from "+table))

    def test_commit_visibility(self):
        self.db.execute('BEGIN IMMEDIATE')
        paste_sync.publish(self.db,'TEST',{})
        self.assertFalse(paste_sync.changes_after(0,self.path))
        self.db.commit()
        event,=paste_sync.changes_after(0,self.path)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            paste_sync.publish(self.db,'TEST',{})
        self.assertEqual(1,len(paste_sync.changes_after(event['version'],self.path)))

if __name__=='__main__':
    unittest.main(verbosity=2)
