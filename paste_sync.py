import crm_pg
"""Paste-to-Record change feed. Only the caller owns the transaction."""
import json
from contextlib import closing

DDL = """CREATE TABLE IF NOT EXISTS paste_changes (
    version INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    conversation_id TEXT,
    client_id TEXT,
    details TEXT NOT NULL
)"""

def ensure(db):
    if not db.in_transaction:
        raise ValueError("Open a transaction before changing the feed.")
    if isinstance(db, crm_pg.Connection):
        return
    db.execute(DDL)
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS paste_once
                  ON paste_changes(conversation_id) WHERE action='SAVED'""")

def publish(db, action, details, conv=None, client=None):
    ensure(db)
    return db.execute("""INSERT INTO paste_changes(action,conversation_id,client_id,details)
                         VALUES(?,?,?,?)""",(action,conv,client,json.dumps(details))).lastrowid

def publish_save(db, conv, client):
    def ids(sql):
        return [r[0] for r in db.execute(sql, (conv,))]
    publish(db, "SAVED", {
        "deal_ids":ids("SELECT deal_id FROM conversation_deals WHERE conversation_id=? ORDER BY deal_id"),
        "task_ids":ids("SELECT task_id FROM tasks WHERE conversation_id=? ORDER BY task_id")
    },conv,client)

def changes_after(version=0, db_path=None):
    """Read up to 100 changes. Each consumer remembers its own last successful version."""
    if type(version) is not int or version < 0:
        raise ValueError("Expected a nonnegative version.")
    from pathlib import Path
    import sqlite3
    from database import DB_PATH
    uri = Path(db_path or DB_PATH).resolve().as_uri()+"?mode=ro"
    with closing(crm_pg.connect() if crm_pg.enabled() else sqlite3.connect(uri,uri=True)) as db:
        if not crm_pg.enabled() and not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paste_changes'").fetchone():
            return []
        output=[]
        for v, action, stamp, conv, cid, raw in db.execute(
            "SELECT version,action,recorded_at,conversation_id,client_id,details FROM paste_changes WHERE version>? ORDER BY version LIMIT 100",(version,)):
            info=json.loads(raw) if action=="SAVED" else {"refresh_required":True}
            output.append(dict(version=v,action=action,recorded_at=stamp,conversation_id=conv,client_id=cid,**info))
        return output
