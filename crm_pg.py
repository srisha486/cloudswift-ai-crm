"""PR35 application SQL only. Never pass model-generated SQL to this adapter."""
import os
from pathlib import Path
import re
import sqlite3
import ssl
from threading import BoundedSemaphore
from contextlib import closing

HOST = 'aws-1-ap-southeast-1.pooler.supabase.com'
PROJECT = 'tguadkigzutjewwtcxcz'
TABLES = dict(clients=20, client_identifiers=33, conversations=24, deals=20,
              conversation_deals=24, tasks=24, extraction_evidence=227, deal_scores=20,
              paste_changes=15, approval_queue=10, approval_audit=15, crm_records=10,
              live_sync_checkpoint=0)
slots = BoundedSemaphore(6)

def enabled():
    mode = os.environ.get('CLOUDSWIFT_DB','sqlite')
    if mode not in ('sqlite','postgres'):
        raise RuntimeError('Unknown CLOUDSWIFT_DB')
    return mode == 'postgres'

def _open():
    import certifi
    import pg8000.dbapi
    ctx = ssl.create_default_context(cafile=certifi.where())
    ca = Path(__file__).with_name('prod-ca-2021.crt')
    ctx.load_verify_locations(cafile=str(ca if ca.is_file() else ca.parent.parent / ca.name))
    return pg8000.dbapi.connect(host=HOST, port=5432, database='postgres',
        user=os.getenv('CLOUDSWIFT_PG_ROLE','crm_app')+'.'+PROJECT,
        password=os.environ['CLOUDSWIFT_PG_PASSWORD'], ssl_context=ctx,
        timeout=20, application_name='cloudswift_pr35')

class Row(tuple):
    def __new__(cls, values, names):
        row = super().__new__(cls,values)
        row.names = names
        return row

    def keys(self):
        return self.names

    def __getitem__(self, key):
        return super().__getitem__(self.names.index(key) if isinstance(key,str) else key)

class Result:
    def __init__(self, cursor, identity):
        self.rowcount = cursor.rowcount
        self.description = cursor.description
        self.lastrowid = cursor.fetchone()[0] if identity else None
        names = tuple(c[0] for c in cursor.description or ())
        self.rows = iter(Row(r,names) for r in (cursor.fetchall() if names else []))

    def fetchone(self):
        return next(self.rows,None)

    def fetchall(self):
        return list(self.rows)

    def __iter__(self):
        return self.rows

class Connection:
    def __init__(self, raw):
        self.raw = raw
        self.in_transaction = False

    def execute(self, sql, params=()):
        import pg8000.dbapi as pg
        sql = sql.strip()
        if sql == 'BEGIN IMMEDIATE':
            sql = 'SELECT pg_advisory_xact_lock(35001876)'
        elif sql == 'BEGIN':
            sql = 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'
        elif sql == 'PRAGMA query_only=ON':
            sql = 'SET TRANSACTION READ ONLY'
        elif sql == "SELECT name FROM sqlite_master WHERE type='table'":
            sql = "SELECT table_name AS name FROM information_schema.tables WHERE table_schema='cloudswift'"
        elif match := re.fullmatch(r'PRAGMA table_info\((\w+)\)',sql):
            sql = "SELECT ordinal_position,column_name FROM information_schema.columns WHERE table_schema='cloudswift' AND table_name=?"
            params = (match[1],)
        identity = re.match(r'INSERT INTO (approval_queue|paste_changes)\b',sql,re.I)
        if identity:
            sql += ' RETURNING '+('version' if identity[1].lower()=='paste_changes' else 'id')
        try:
            with closing(self.raw.cursor()) as cur:
                if not self.in_transaction:
                    cur.execute("SET LOCAL search_path = pg_catalog, cloudswift")
                    cur.execute("SET LOCAL statement_timeout = '12s'")
                    self.in_transaction = True
                cur.execute(sql.replace('?', '%s'),tuple(params))
                return Result(cur,identity)
        except pg.Error as exc:
            info = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
            code = info.get('C','unknown')
            error = sqlite3.IntegrityError if code.startswith('23') else sqlite3.OperationalError
            raise error('PostgreSQL '+code) from None

    def commit(self):
        self.raw.commit()
        self.in_transaction = False

    def rollback(self):
        self.raw.rollback()
        self.in_transaction = False

    def close(self):
        if self.raw is not None:
            try:
                self.raw.close()
            finally:
                self.raw = None
                slots.release()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        self.rollback() if kind else self.commit()

def connect():
    if not enabled():
        raise RuntimeError('PostgreSQL mode required')
    if not slots.acquire(timeout=10):
        raise sqlite3.OperationalError('Database busy')
    try:
        return Connection(_open())
    except Exception as exc:
        slots.release()
        raise sqlite3.OperationalError('PostgreSQL connection failed: '+type(exc).__name__) from None

def verify():
    with closing(connect()) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        found = {r[0] for r in db.execute("""SELECT relname FROM pg_class c
            JOIN pg_namespace n ON c.relnamespace=n.oid WHERE n.nspname='cloudswift'
            AND c.relkind='r' AND c.relrowsecurity""")}
        if TABLES.keys()-found:
            raise RuntimeError('Missing CRM tables or row security')
        return dict(db.execute(' UNION ALL '.join(
            f"SELECT '{t}', count(*) FROM cloudswift.{t}" for t in TABLES)))
