import crm_pg
"""Bounded read-only SQL execution for the synthetic CRM demo."""
import json
import re
import sqlite3
import time
from pathlib import Path
from contextlib import closing

COLUMNS = {
    "clients": set("client_id full_name company_name job_title city industry assigned_salesperson_id".split()),
    "deals": set("deal_id client_id title stage status original_budget_inr current_budget_inr budget_status deadline".split()),
    "deal_scores": set("deal_id conversation_id lead_score lead_tier risk_level explanation scored_at".split()),
}
FUNCTIONS = set("abs avg count sum total min max round coalesce ifnull nullif lower upper length trim ltrim rtrim substr substring instr replace date time datetime julianday strftime cast typeof group_concat like glob".split())
MAX_ROWS = 100

def run_readonly_query(db_path, sql):
    if not isinstance(sql, str) or len(sql) > 12000:
        raise ValueError("Invalid or oversized SQL query.")
    sql = sql.strip()
    if re.fullmatch(r"SELECT\s+'UNSUPPORTED'\s+AS\s+status\s*;?", sql, re.I):
        return {"sql": sql, "rows": [{"status": "UNSUPPORTED"}]}
    if not re.match(r"^(SELECT|WITH)\b", sql, re.I):
        raise ValueError("Only SELECT queries are supported.")
    path = Path(db_path).resolve()
    if not crm_pg.enabled() and not path.is_file():
        raise ValueError("CRM database unavailable.")
    read = False
    def authorizer(action, a, b, db, source):
        nonlocal read
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and (db == "main" or (db is None and b == "")):
            if a in COLUMNS and (b in COLUMNS[a] or b == ""):
                read = True
                return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (b or "").lower() in FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    try:
        with closing(_snapshot() if crm_pg.enabled() else sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA trusted_schema=OFF")
            for name, limit in (("SQLITE_LIMIT_LENGTH", 262144), ("SQLITE_LIMIT_SQL_LENGTH", 12000),
                                ("SQLITE_LIMIT_COLUMN", 60), ("SQLITE_LIMIT_COMPOUND_SELECT", 8),
                                ("SQLITE_LIMIT_ATTACHED", 0)):
                if hasattr(conn, "setlimit") and hasattr(sqlite3, name):
                    conn.setlimit(getattr(sqlite3, name), limit)
            conn.set_authorizer(authorizer)
            end = time.monotonic() + 2
            steps = 0
            def progress():
                nonlocal steps
                steps += 1000
                return int(steps > 1000000 or time.monotonic() > end)
            conn.set_progress_handler(progress, 1000)
            cur = conn.execute(sql)
            if not read:
                raise ValueError("A pipeline query must read a permitted CRM table.")
            columns = [col[0] for col in cur.description]
            if len(set(columns)) != len(columns):
                raise ValueError("Use distinct column aliases.")
            rows = []
            size = 0
            for values in cur:
                if len(rows) == MAX_ROWS:
                    raise ValueError("Too many result rows. Ask for a more specific result or SQL aggregation.")
                row = dict(zip(columns, values))
                if any(isinstance(value, bytes) for value in values):
                    raise ValueError("Binary query results are not supported.")
                size += len(json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8"))
                if size > 262144:
                    raise ValueError("Query result is too large. Ask for a narrower result.")
                rows.append(row)
            return {"sql": sql, "rows": rows}
    except sqlite3.Error:
        raise ValueError("SQL query was rejected or could not finish safely. Try a narrower pipeline question.") from None

def format_rows(rows):
    """Render query results directly; no second AI call can invent numbers."""
    if not rows:
        return "No matching records were found in the pipeline."
    if rows == [{"status": "UNSUPPORTED"}]:
        return "This question is not supported by the available pipeline data."
    return "Results from the executed SQL query:\n\n" + "\n\n".join(
        "\n".join(f"{key.replace('_', ' ')}: {value if value is not None else 'Not recorded'}"
                  for key, value in row.items()) for row in rows
    )


def _snapshot():
    """Transfer only approved fields. Generated SQL stays inside the SQLite authorizer."""
    mem = sqlite3.connect(':memory:')
    try:
        with closing(crm_pg.connect()) as db:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            for table, fields in COLUMNS.items():
                cols = sorted(fields)
                types = ['INTEGER' if c.endswith('_inr') or c == 'lead_score' else 'TEXT' for c in cols]
                ddl = ','.join(f'{c} {t}' for c,t in zip(cols,types))
                mem.execute(f'CREATE TABLE {table} ({ddl})')
                rows = db.execute(f"SELECT {','.join(cols)} FROM {table} LIMIT 10001").fetchall()
                if len(rows)>10000:
                    raise ValueError('Report snapshot exceeds demo limit.')
                mem.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in cols)})", rows)
        mem.commit()
        return mem
    except BaseException:
        mem.close()
        raise
