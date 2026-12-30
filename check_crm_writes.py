"""Run from the CRM root with Python. Copies code only to a temporary workspace.
Tests SQLite service functions, not the API, browser, Gemini or deployed server.
"""
import sys, tempfile, shutil, subprocess, os, sqlite3, threading, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

if __name__ != '__main__':
    raise ImportError("Run this diagnostic as a standalone script.")

if sys.argv[1:] != ['--isolated'] or Path(__file__).resolve().name != '_worker.py':
    with tempfile.TemporaryDirectory(prefix="crm_write_check_") as folder:
        base = Path(folder).resolve()
        for name in ['database.py','paste_sync.py','Paste-to- record/main.py','approval_queue/approval_service.py']:
            dest = base / name
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(name,dest)
        worker = base / '_worker.py'
        shutil.copyfile(__file__,worker)
        result = subprocess.run([sys.executable,'-I','-S',str(worker),'--isolated'],cwd=base,timeout=90)
    sys.exit(result.returncode)

root = Path(__file__).resolve().parent
if root != Path.cwd().resolve() or not root.name.startswith('crm_write_check_'):
    raise RuntimeError('Expected isolated workspace')
path = root/'data'/'cloudswift.db'
os.environ['CLOUDSWIFT_DB_PATH']=str(path)
sys.path[:0]=[str(root), str(root/'Paste-to- record')]
import database as db
from approval_queue import approval_service as aq
import types
def offline(*args,**kwargs):
    raise AssertionError('Unexpected extraction during offline test')
sys.modules['extraction']=types.SimpleNamespace(extract=offline,read_sample=offline)
import main as paste
if Path(db.DB_PATH).resolve()!=path or Path(aq.DB_PATH).resolve()!=path:
    raise RuntimeError('Unexpected database location')
db.initialize_database()
aq.init_db()
import paste_sync
with closing(db.get_connection()) as conn, conn:
    conn.execute("BEGIN IMMEDIATE")
    paste_sync.ensure(conn)

class Row(dict):
    __getattr__=dict.__getitem__

def sample(i, name='Mila Jones'):
    email=name.lower().replace(' ','.')+'@example.org'
    row=Row(conversation_id=f'CONV-TEST-{i}',channel='WhatsApp',
        conversation_datetime='2026-12-29T10:00:00+00:00',
        text=f'{name} Demo Director {email}. CRM project. Send proposal.')
    data=dict(conversation_id=row.conversation_id,
        contact=dict(full_name=name,company_name='Demo',phone_raw='',email_raw=email,job_title='Director'),
        deals=[dict(deal_number=1,description='CRM project',budget_inr=None,budget_certainty='UNKNOWN',
            budget_evidence=None,deadline=None,deadline_phrase=None,requirements=[],objections=[],competitors=[])],
        tasks=[dict(deal_number=1,source_text='Send proposal',owner='SALESPERSON',
            due_date=None,due_phrase=None,date_confidence='MISSING')])
    with closing(db.get_connection()) as conn:
        data['matching']=paste.match(conn,row,data)
    return row,data

def parallel(items,run):
    gate=threading.Barrier(len(items),timeout=10)
    def start(item):
        gate.wait()
        return run(item)
    with ThreadPoolExecutor(len(items)) as pool:
        return list(pool.map(start,items))

class Writes(unittest.TestCase):
    def counts(self):
        with closing(db.get_connection()) as conn:
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')),[])
            return [conn.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in
                ['clients','conversations','deals','tasks','paste_changes']]

    def saves(self,items,n):
        before=self.counts()
        results=parallel(items,lambda pair:paste.save_reviewed(*pair))
        after=self.counts()
        self.assertEqual([b-a for a,b in zip(before,after)],[n]*5,results)
        return results

    def test_duplicate_with_different_ids_and_replay(self):
        items=[sample(1),sample(2)]
        results=self.saves(items,1)
        self.assertEqual(sum('SKIP_DUPLICATE_INTERACTION' in str(r) for r in results),1,results)
        self.assertEqual(paste.preview(items[0][0])['action'],'SKIP_DUPLICATE_INTERACTION')

    def test_independent_saves(self):
        self.saves([sample(3,'Ravi Dev'),sample(4,'Olga Finch')],2)

    def test_competing_review_decisions(self):
        key=aq.add_draft('Test','Demo','Sample')
        def current():
            return next(r for r in aq.get_all_drafts() if r['id']==key)
        rev=aq.draft_revision(current())
        def review(pair):
            status,who=pair
            try:
                aq.update_status(key,status,reviewed_by=who,reviewer_note='Demo',
                    expected_revision=rev,require_pending=True)
            except aq.ReviewConflict:
                return None
            return pair
        winners=[r for r in parallel([('Approved','A'),('Rejected','B')],review) if r]
        self.assertEqual(len(winners),1)
        row=current()
        self.assertEqual((row['status'],row['reviewed_by']),winners[0])
        decisions=[(r['action'],r['reviewer']) for r in aq.get_audit_history(key)
                   if r['action'] in ('Approved','Rejected')]
        self.assertEqual(decisions,winners)

unittest.main(argv=[sys.argv[0]],verbosity=2)
