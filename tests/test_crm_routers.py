"""Run with python -m pytest -q tests/test_crm_routers.py from the repo root."""
from pathlib import Path
import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src import router as scores
from approval_queue import router as approvals


@pytest.fixture
def crm(tmp_path, monkeypatch):
    path = tmp_path / "data" / "cloudswift.db"
    path.parent.mkdir()
    schema = Path(__file__).resolve().parents[1] / "database_schema.sql"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(schema.read_text(encoding="utf-8-sig"))
        db.execute("INSERT INTO clients(client_id,full_name) VALUES ('C','Rohan Malhotra')")
        db.execute("""INSERT INTO conversations(conversation_id,channel,raw_text,fingerprint,
                   client_id,state) VALUES ('X','WhatsApp','Send proposal','fp','C','LINKED')""")
        for key, status in [('D', None), ('E','OPEN'), ('F','LOST'), ('G',None)]:
            db.execute("""INSERT INTO deals(deal_id,client_id,title,current_budget_inr,
                budget_status,status,deadline) VALUES (?,'C','CRM',2800000,'CONFIRMED',?,'2027-09-30')""",
                (key,status))
            db.execute("INSERT INTO conversation_deals VALUES ('X',?,'C')", (key,))
        db.execute("""INSERT INTO tasks(task_id,conversation_id,client_id,deal_id,description,
           owner,source_text,due_date,date_confidence) VALUES ('T','X','C','D','Proposal',
           'SALESPERSON','Send proposal','2027-01-25','EXPLICIT')""")
    monkeypatch.setattr(scores.data,'DB_PATH',path)
    monkeypatch.setattr(approvals.service,'DB_PATH',str(path))
    monkeypatch.setattr(approvals,'__file__',str(tmp_path/'approval_queue'/'router.py'))
    approvals.service.init_db()
    app = FastAPI()
    app.include_router(scores.router)
    app.include_router(approvals.router)
    with TestClient(app) as client:
        yield client, path


SYNC = '/approvals/sync?deal_id=D&include_unset=true'


def test_preview_and_save(crm):
    c,path = crm
    assert c.get('/scores').json()['count']==4
    assert c.get('/scores/unknown').status_code==404
    preview = c.get('/scores/D').json()
    assert 'raw_text' not in preview
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM deal_scores').fetchone()==(0,)
        for _ in range(2):
            assert c.post('/scores/D/calculate').json()['lead_score']==preview['lead_score']
        assert db.execute('SELECT COUNT(*) FROM deal_scores').fetchone()==(1,)
        assert db.execute("SELECT stage,status FROM deals WHERE deal_id='D'").fetchone()==(None,None)


def test_scope(crm):
    c,_ = crm
    assert c.post('/approvals/sync?include_unset=true').status_code==422
    assert c.post('/approvals/sync?deal_id=Z').status_code==404
    assert c.post(SYNC).json()['skipped'][0]['reason']=='calculate_score_first'
    for key in 'DEFG':
        assert c.post(f'/scores/{key}/calculate').status_code==200
    assert c.post('/approvals/sync').json()['eligible']==['E']
    assert c.post('/approvals/sync?deal_id=G&include_unset=true').json()['created']==0
    assert c.post(SYNC+'&dry_run=true').json()['eligible']==['D']
    assert c.get('/approvals?deal_id=D').json()['count']==0
    assert c.post(SYNC).json()['created']==1
    assert c.get('/approvals').json()['count']==2


@pytest.mark.parametrize('action,status',[('approve','Approved'),('reject','Rejected')])
def test_review(crm,action,status):
    c,_ = crm
    result = c.post('/scores/D/calculate').json()
    draft_id = c.post(SYNC).json()['draft_ids'][0]
    draft = c.get('/approvals?deal_id=D').json()['drafts'][0]
    assert draft['deal_score']==result['lead_score']
    assert draft['risk_status']==result['risk_level']
    assert draft['due_date']=='2027-01-25'
    url = f'/approvals/{draft_id}'
    body = {'reviewed_by':'Reviewer'}
    assert c.post(url+'/reject', json=body).status_code==422
    assert c.post(url+'/approve', json={'reviewed_by':' '}).status_code==422
    assert c.put(url+'/edit',json=dict(body,draft_message='Revised')).json()['status']=='Pending'
    assert c.post(url+'/'+action,json=dict(body,reviewer_note='Checked')).json()['status']==status
    assert c.post(url+'/approve',json=body).status_code==409
    assert c.post(SYNC).json()['created']==0
    assert [a['action'] for a in c.get(url+'/audit').json()]==[status,'Edited','Created']


def test_concurrent_sync(crm):
    c,_ = crm
    c.post('/scores/D/calculate')
    with ThreadPoolExecutor(2) as worker:
        assert sorted(worker.map(lambda _: c.post(SYNC).json()['created'],range(2)))==[0,1]


def test_wrong_path(crm,monkeypatch):
    c,_ = crm
    monkeypatch.setattr(approvals.service,'DB_PATH','different.db')
    assert c.get('/approvals').status_code==503
