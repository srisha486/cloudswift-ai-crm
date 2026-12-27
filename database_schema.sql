CREATE INDEX conversation_history ON conversations(client_id,conversation_datetime);

CREATE INDEX conversations_by_deal ON conversation_deals(deal_id);

CREATE INDEX deals_by_client ON deals(client_id);

CREATE INDEX evidence_by_source ON extraction_evidence(conversation_id,deal_id);

CREATE INDEX identifiers_lookup ON client_identifiers(kind,normalized_value);

CREATE UNIQUE INDEX paste_once
                  ON paste_changes(conversation_id) WHERE action='SAVED';

CREATE INDEX tasks_by_due_date ON tasks(status,due_date);

CREATE INDEX tasks_by_source ON tasks(conversation_id,deal_id);

CREATE TABLE client_identifiers (
    client_id TEXT NOT NULL REFERENCES clients(client_id),
    kind TEXT NOT NULL CHECK (kind IN ('PHONE','EMAIL','ALIAS')),
    normalized_value TEXT NOT NULL CHECK (length(trim(normalized_value)) > 0),
    raw_value TEXT NOT NULL,
    is_shared INTEGER NOT NULL DEFAULT 0 CHECK (is_shared IN (0,1)),
    is_current INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0,1)),
    PRIMARY KEY (client_id,kind,normalized_value)
);

CREATE TABLE clients (
    client_id TEXT PRIMARY KEY NOT NULL,
    full_name TEXT,
    company_name TEXT,
    job_title TEXT,
    city TEXT,
    industry TEXT,
    assigned_salesperson_id TEXT
);

CREATE TABLE conversation_deals (
    conversation_id TEXT NOT NULL,
    deal_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    PRIMARY KEY (conversation_id,deal_id),
    FOREIGN KEY (conversation_id,client_id) REFERENCES conversations(conversation_id,client_id),
    FOREIGN KEY (deal_id,client_id) REFERENCES deals(deal_id,client_id)
);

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

CREATE TABLE paste_changes (
    version INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    conversation_id TEXT,
    client_id TEXT,
    details TEXT NOT NULL
);

CREATE TABLE sqlite_sequence(name,seq);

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

CREATE TRIGGER evidence_quote BEFORE INSERT ON extraction_evidence
WHEN NOT EXISTS (SELECT 1 FROM conversations WHERE conversation_id=NEW.conversation_id
                 AND instr(raw_text,NEW.supporting_text)>0)
BEGIN
    SELECT RAISE(ABORT,'Evidence not found in source');
END;

CREATE TRIGGER keep_original_source
BEFORE UPDATE OF raw_text, channel, conversation_datetime, fingerprint ON conversations
BEGIN
    SELECT RAISE(ABORT,'Original conversation cannot be overwritten');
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
