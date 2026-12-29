"""Integration checks using temporary SQLite and one temporary Chroma collection."""
import sqlite3
from contextlib import closing
from pathlib import Path
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import live_sync as ls
import paste_sync


@pytest.fixture
def crm(tmp_path, monkeypatch):
    path = tmp_path / "cloudswift.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript((Path(__file__).resolve().parents[1] / "database_schema.sql").read_text(encoding="utf-8-sig"))
    monkeypatch.setattr(ls.drafts.service, "DB_PATH", str(path))
    ls.drafts.service.init_db()
    return path


def save(path, n=1, status=None, task=True, commit=True):
    cid, deal, conv = f"C{n}", f"D{n}", f"X{n}"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        db.execute("INSERT INTO clients(client_id,full_name) VALUES (?,?)",(cid, f"Test {n}"))
        db.execute("""INSERT INTO conversations(conversation_id,channel,raw_text,fingerprint,
            client_id,state) VALUES (?,'WhatsApp','Send proposal',?,?,'LINKED')""",(conv,conv,cid))
        db.execute("""INSERT INTO deals(deal_id,client_id,title,status,current_budget_inr,budget_status)
                   VALUES (?,?,'CRM',?,2800000,'CONFIRMED')""",(deal,cid,status))
        db.execute("INSERT INTO conversation_deals VALUES (?,?,?)",(conv,deal,cid))
        if task:
            db.execute("""INSERT INTO tasks(task_id,conversation_id,client_id,deal_id,description,
                owner,source_text,due_date,date_confidence) VALUES (?,?,?,?,'Proposal',
                'SALESPERSON','Send proposal','2099-01-25','EXPLICIT')""",(f"T{n}",conv,cid,deal))
        paste_sync.publish_save(db,conv,cid)
        if commit:
            db.commit()


def count(path, table):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT count(*) FROM "+table).fetchone()[0]


def worker(path, monkeypatch):
    obj = ls.LiveSync(path)
    obj.initialize()
    monkeypatch.setattr(obj, "_memory", lambda: 0)
    return obj


def test_first_start_then_offline_save(crm,monkeypatch):
    save(crm)
    w = worker(crm,monkeypatch)
    w.poll()
    assert count(crm,"approval_queue")==0
    save(crm,2)
    w = worker(crm,monkeypatch)
    w.poll()
    assert w.health()["checkpoints"]=={"memory":2,"deals":2}
    assert count(crm,"approval_queue")==1
    assert count(crm,"deal_scores")==1


def test_replay_preserves_approval(crm,monkeypatch):
    w=worker(crm,monkeypatch)
    save(crm)
    w.poll()
    ls.drafts.service.update_status(1,"Approved",reviewed_by="Tester")
    with closing(sqlite3.connect(crm)) as db, db:
        db.execute("UPDATE live_sync_checkpoint SET version=0")
    w.poll()
    assert count(crm,"approval_queue")==1
    assert count(crm,"approval_audit")==2
    assert ls.drafts.service.get_all_drafts()[0]["status"]=="Approved"


def test_memory_retry_independent(crm,monkeypatch):
    w=worker(crm,monkeypatch)
    save(crm)
    def fail():
        raise RuntimeError("private text")
    monkeypatch.setattr(w,"_memory",fail)
    w.poll()
    assert w.health()["checkpoints"]=={"deals":1,"memory":0}
    assert "private text" not in str(w.health())
    monkeypatch.setattr(w,"_memory",lambda:1)
    w.poll()
    assert w.health()["checkpoints"]["memory"]==1
    assert not w.health()["errors"]
    assert count(crm,"approval_queue")==1


def test_draft_retry_and_atomic_audit(crm,monkeypatch):
    w=worker(crm,monkeypatch)
    save(crm)
    original=ls.drafts._insert
    def fail(db,row):
        original(db,row)
        raise RuntimeError()
    monkeypatch.setattr(ls.drafts,"_insert",fail)
    w.poll()
    assert w.health()["checkpoints"]=={"deals":0,"memory":1}
    assert count(crm,"approval_queue")==count(crm,"approval_audit")==0
    monkeypatch.setattr(ls.drafts,"_insert",original)
    w.poll()
    assert count(crm,"approval_queue")==count(crm,"approval_audit")==1


def test_eligibility_and_rollback(crm,monkeypatch):
    w=worker(crm,monkeypatch)
    save(crm,1,"WON")
    save(crm,2,"LOST")
    save(crm,3,None,False)
    save(crm,4,"OPEN")
    save(crm,5,commit=False)
    w.poll()
    assert count(crm,"deal_scores")==4
    assert [r["deal_id"] for r in ls.drafts.service.get_all_drafts()]==["D4"]


def test_pagination(crm,monkeypatch):
    w=worker(crm,monkeypatch)
    with closing(sqlite3.connect(crm)) as db, db:
        db.execute("BEGIN")
        for _ in range(101):
            paste_sync.publish(db,"SAVED",{"deal_ids":[]})
    w.poll()
    assert w.health()["checkpoints"]["deals"]==100
    w.poll()
    assert w.health()["checkpoints"]["deals"]==101


def test_background_without_query(crm,monkeypatch,tmp_path):
    store=ls.memory.ClientMemoryStore(tmp_path/"chroma")
    monkeypatch.setattr(ls.memory,"_store",store)
    app=FastAPI()
    app.include_router(ls.memory.router)
    ls.install(app,crm,interval=0.05)
    with TestClient(app) as client:
        assert "/sync/health" in client.get("/openapi.json").json()["paths"]
        save(crm)
        end=time.monotonic()+15
        while time.monotonic()<end:
            result=client.get("/sync/health").json()
            if result["checkpoints"]=={"deals":1,"memory":1}:
                break
            time.sleep(.1)
        assert result["checkpoints"]=={"memory":1,"deals":1},result
        assert result["status"]=="ready"
        assert list(store.get_indexed_fingerprints())==["X1"]
        draft=ls.drafts.service.get_all_drafts()[0]
        assert (draft["status"],draft["deal_score"],draft["due_date"])==("Pending",70,"2099-01-25")
        assert count(crm,"approval_audit")==1
    assert not app.state.live_sync.health()["running"]
