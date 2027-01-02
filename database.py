import crm_pg
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

# 1. Database configuration
DB_PATH = Path(__file__).resolve().parent / "data" / "cloudswift.db"

# 2. Database schema
SCHEMA = """
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TABLE clients (
    client_id TEXT PRIMARY KEY NOT NULL,
    full_name TEXT,
    company_name TEXT,
    job_title TEXT,
    city TEXT,
    industry TEXT,
    assigned_salesperson_id TEXT
);

CREATE TABLE client_identifiers (
    client_id TEXT NOT NULL REFERENCES clients(client_id),
    kind TEXT NOT NULL CHECK (kind IN ('PHONE','EMAIL','ALIAS')),
    normalized_value TEXT NOT NULL CHECK (length(trim(normalized_value)) > 0),
    raw_value TEXT NOT NULL,
    is_shared INTEGER NOT NULL DEFAULT 0 CHECK (is_shared IN (0,1)),
    is_current INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0,1)),
    PRIMARY KEY (client_id,kind,normalized_value)
);

CREATE INDEX identifiers_lookup ON client_identifiers(kind,normalized_value);

CREATE TABLE conversations (
    conversation_id TEXT PRIMARY KEY NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('WhatsApp','Email','Call Notes')),
    conversation_datetime TEXT,
    raw_text TEXT NOT NULL CHECK (length(trim(raw_text)) > 0),
    fingerprint TEXT NOT NULL UNIQUE CHECK (length(fingerprint) > 0),
    client_id TEXT REFERENCES clients(client_id),
    state TEXT NOT NULL DEFAULT 'PENDING' CHECK (state IN ('PENDING','REVIEW','LINKED')),
    review_reason TEXT,
    reviewed_by TEXT,
    reviewed_at TEXT,
    CHECK ((state='LINKED') = (client_id IS NOT NULL)),
    CHECK (state <> 'REVIEW' OR length(trim(coalesce(review_reason,''))) > 0),
    CHECK ((reviewed_by IS NULL) = (reviewed_at IS NULL)),
    UNIQUE (conversation_id,client_id)
);

CREATE INDEX conversation_history ON conversations(client_id,conversation_datetime);

CREATE TRIGGER keep_original_source
BEFORE UPDATE OF raw_text, channel, conversation_datetime, fingerprint ON conversations
BEGIN
    SELECT RAISE(ABORT,'Original conversation cannot be overwritten');
END;

CREATE TABLE deals (
    deal_id TEXT PRIMARY KEY NOT NULL,
    client_id TEXT NOT NULL REFERENCES clients(client_id),
    title TEXT,
    stage TEXT,
    status TEXT CHECK (status IN ('OPEN','WON','LOST')),
    original_budget_inr INTEGER CHECK (typeof(original_budget_inr) IN ('null','integer') AND original_budget_inr >= 0),
    current_budget_inr INTEGER CHECK (typeof(current_budget_inr) IN ('null','integer') AND current_budget_inr >= 0),
    budget_status TEXT CHECK (budget_status IN ('CONFIRMED','TENTATIVE','UNKNOWN')),
    deadline TEXT,
    UNIQUE(deal_id,client_id)
);

CREATE INDEX deals_by_client ON deals(client_id);

CREATE TABLE conversation_deals (
    conversation_id TEXT NOT NULL,
    deal_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    PRIMARY KEY (conversation_id,deal_id),
    FOREIGN KEY (conversation_id,client_id) REFERENCES conversations(conversation_id,client_id),
    FOREIGN KEY (deal_id,client_id) REFERENCES deals(deal_id,client_id)
);

CREATE TABLE deal_scores (
        deal_id TEXT PRIMARY KEY NOT NULL REFERENCES deals(deal_id),
        conversation_id TEXT NOT NULL,
        lead_score INTEGER NOT NULL CHECK(lead_score BETWEEN 0 AND 100),
        lead_tier TEXT NOT NULL, risk_level TEXT NOT NULL,
        explanation TEXT NOT NULL, inputs_json TEXT NOT NULL,
        result_json TEXT NOT NULL, scored_at TEXT NOT NULL,
        FOREIGN KEY(conversation_id,deal_id)
            REFERENCES conversation_deals(conversation_id,deal_id)
    );

CREATE INDEX conversations_by_deal ON conversation_deals(deal_id);

CREATE TABLE tasks (
    task_id TEXT PRIMARY KEY NOT NULL,
    conversation_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    deal_id TEXT,
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    owner TEXT CHECK (owner IN ('CLIENT','SALESPERSON')),
    source_text TEXT NOT NULL CHECK (length(trim(source_text)) > 0),
    due_date TEXT,
    date_confidence TEXT NOT NULL CHECK (date_confidence IN
        ('EXPLICIT','RELATIVE_RESOLVED','AMBIGUOUS','MISSING','MANUAL')),
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','COMPLETED')),
    completed_on TEXT,
    CHECK ((date_confidence IN ('AMBIGUOUS','MISSING')) = (due_date IS NULL)),
    CHECK (status='COMPLETED' OR completed_on IS NULL),
    FOREIGN KEY (conversation_id,client_id) REFERENCES conversations(conversation_id,client_id),
    FOREIGN KEY (conversation_id,deal_id) REFERENCES conversation_deals(conversation_id,deal_id),
    UNIQUE(task_id,conversation_id)
);

CREATE INDEX tasks_by_source ON tasks(conversation_id,deal_id);
CREATE INDEX tasks_by_due_date ON tasks(status,due_date);

CREATE TABLE extraction_evidence (
    evidence_id INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    deal_id TEXT,
    task_id TEXT,
    field_name TEXT NOT NULL CHECK (length(trim(field_name)) > 0),
    extracted_value TEXT,
    supporting_text TEXT NOT NULL CHECK (length(trim(supporting_text)) > 0),
    FOREIGN KEY (conversation_id,client_id) REFERENCES conversations(conversation_id,client_id),
    FOREIGN KEY (conversation_id,deal_id) REFERENCES conversation_deals(conversation_id,deal_id),
    FOREIGN KEY (task_id,conversation_id) REFERENCES tasks(task_id,conversation_id),
    CHECK (task_id IS NULL OR deal_id IS NULL)
);

CREATE INDEX evidence_by_source ON extraction_evidence(conversation_id,deal_id);

CREATE TRIGGER evidence_quote BEFORE INSERT ON extraction_evidence
WHEN NOT EXISTS (SELECT 1 FROM conversations WHERE conversation_id=NEW.conversation_id
                 AND instr(raw_text,NEW.supporting_text)>0)
BEGIN
    SELECT RAISE(ABORT,'Evidence not found in source');
END;

CREATE TRIGGER preserve_evidence BEFORE UPDATE ON extraction_evidence
BEGIN
    SELECT RAISE(ABORT,'Preserve original evidence and append corrections separately');
END;

CREATE TRIGGER task_quote BEFORE INSERT ON tasks
WHEN NOT EXISTS (SELECT 1 FROM conversations WHERE conversation_id=NEW.conversation_id
                 AND instr(raw_text,NEW.source_text)>0)
BEGIN
    SELECT RAISE(ABORT,'Task quote not found in source');
END;

CREATE TRIGGER task_quote_update BEFORE UPDATE OF source_text,conversation_id ON tasks
WHEN NOT EXISTS (SELECT 1 FROM conversations WHERE conversation_id=NEW.conversation_id
                 AND instr(raw_text,NEW.source_text)>0)
BEGIN
    SELECT RAISE(ABORT,'Task quote not found in source');
END;

COMMIT;
"""

# 3. Database connection
def get_connection(db_path=DB_PATH):
    if crm_pg.enabled():
        return crm_pg.connect()
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.is_dir():
        raise ValueError("Database path must be a file.")

    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db

# 4. Database structure verification
def schema_objects(db):
    objects = {}
    for kind, name, sql in db.execute(
        "SELECT type,name,sql FROM sqlite_master "
        "WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*'"
    ):
        objects[kind, name] = " ".join(
            re.sub(r"--[^\n]*", "", sql).split()
        )
    return objects

# 5. Database initialization
def initialize_database(db_path=DB_PATH):
    with closing(sqlite3.connect(":memory:")) as ref:
        ref.executescript(SCHEMA)
        expected = schema_objects(ref)

    with closing(get_connection(db_path)) as db:
        if not schema_objects(db):
            db.executescript(SCHEMA)

        current = schema_objects(db)

        for key, definition in expected.items():
            if current.get(key) != definition:
                raise ValueError(
                    f"Check {key[1]}. Existing database was not reset."
                )

        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken record relationship.")

        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed.")

    return sum(kind == "table" for kind, name in expected)

# 6. Duplicate conversation fingerprint
def fingerprint(row):
    row = dict(row)
    stamp = datetime.fromisoformat(row["conversation_datetime"])

    text = "\n".join(
        line.rstrip() for line in row["text"].splitlines()
    ).rstrip()

    if stamp.tzinfo is None or not text:
        raise ValueError("Invalid conversation details.")

    event = [
        row["channel"],
        stamp.astimezone(timezone.utc).isoformat(),
        text
    ]

    return hashlib.sha256(json.dumps(event).encode()).hexdigest()

# 7. Normalize names and emails
def clean(value):
    return " ".join((value or "").casefold().split())

# 8. Normalize Indian phone numbers
def phone_key(raw):
    digits = re.sub(r"[+() .-]", "", raw or "")

    if len(digits) == 10:
        digits = "91" + digits

    return "+" + digits if re.fullmatch(r"91[0-9]{10}", digits) else ""

# 9. Name similarity checking
def similar(a, b):
    return bool(
        a and b and SequenceMatcher(None, a, b).ratio() >= 0.85
    )

# 10. Duplicate detection and client identification
def check_duplicate(db, row, contact):
    row, contact = dict(row), dict(contact)

    old = db.execute(
        "SELECT conversation_id,client_id "
        "FROM conversations WHERE fingerprint=?",
        (fingerprint(row),)
    ).fetchone()

    if old:
        return "SKIP_DUPLICATE_INTERACTION", old[1], [old[0]]

    name = clean(contact.get("full_name"))
    org = clean(contact.get("company_name"))
    email = clean(contact.get("email_raw"))
    raw = contact.get("phone_raw")
    phone = phone_key(raw)

    keys = {
        kind for kind, value in [
            ("PHONE", phone),
            ("EMAIL", email)
        ] if value
    }

    matches = db.execute("""
        SELECT client_id,kind,is_shared,is_current
        FROM client_identifiers
        WHERE (kind='PHONE' AND normalized_value=?)
        OR (kind='EMAIL' AND normalized_value=?)
    """, (phone, email)).fetchall()

    hits = {r[0] for r in matches}
    matched = {r[1] for r in matches}

    names = {}

    for cid, full, company, alias in db.execute("""
        SELECT c.client_id,c.full_name,c.company_name,i.normalized_value
        FROM clients c
        LEFT JOIN client_identifiers i
        ON c.client_id=i.client_id
        AND i.kind='ALIAS'
        AND i.is_current=1
    """):
        variants, _ = names.setdefault(cid, (set(), clean(company)))
        variants.update(filter(None, (clean(full), clean(alias))))

    near, same = set(), set()

    for cid, (variants, company) in names.items():
        if name in variants:
            same.add(cid)

        if any(similar(name, v) for v in variants) and (
            not org or not company or similar(org, company)
        ):
            near.add(cid)

    candidates = sorted(hits | near | same)

    invalid = (raw and not phone) or (
        email and not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+", email
        )
    )

    generic = email.partition("@")[0] in {
        "info", "sales", "support", "office", "admin"
    }

    multiple = contact.get("other_customer_names") or re.search(
        r"(?im)^Contact:[^,\n]+(?: and | & )", row["text"]
    )

    unsafe = any(
        shared or not current
        for _, _, shared, current in matches
    )

    if not keys or invalid or generic or multiple or unsafe or len(hits) > 1:
        return "MANUAL_REVIEW", None, candidates

    if hits:
        cid = next(iter(hits))
        variants, company = names[cid]

        if (name and variants and name not in variants) or (
            org and company and org != company
        ):
            return "MANUAL_REVIEW", None, candidates

        if keys != matched or re.search(
            r"\bnew (?:phone |mobile )?number\b",
            row["text"], re.I
        ):
            return "MANUAL_UPDATE", cid, [cid]

        return "AUTO_LINK", cid, []

    if near or not name:
        return "MANUAL_REVIEW", None, candidates

    return "CREATE_NEW_CLIENT", None, candidates

# 11. Execute database setup
if __name__ == "__main__":
    try:
        print(f"Database ready. {initialize_database()} tables verified.")
        print(f"Location: {DB_PATH}")
    except (OSError, ValueError, sqlite3.Error) as error:
        raise SystemExit(
            f"Database setup stopped: {error}"
        ) from None