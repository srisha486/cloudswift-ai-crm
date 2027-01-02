import crm_pg
from pathlib import Path
import hashlib
import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

def _resolve_db_path():
    """Use the shared database in the data folder."""
    env_path = os.environ.get("CLOUDSWIFT_DB_PATH", "").strip()

    if env_path:
        return (
            env_path
            if os.path.isabs(env_path)
            else os.path.join(PROJECT_ROOT, env_path)
        )

    return os.path.join(PROJECT_ROOT, "data", "cloudswift.db")


DB_PATH = _resolve_db_path()

ACTION_LABELS = {
    "MANUAL_REVIEW": "Identity Verification",
    "MANUAL_UPDATE": "Contact Update",
    "MANUAL_MERGE": "Record Merge",
    "MANUAL_SPLIT": "Record Split",
    "MANUAL_RELINK": "Account Relink",
}


def get_connection():
    if crm_pg.enabled():
        return crm_pg.connect()
    parent = os.path.dirname(DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    if crm_pg.enabled():
        return
    """Create or safely extend the Approval Queue table; never delete queue rows."""
    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS approval_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deal_name TEXT NOT NULL,
                recipient TEXT NOT NULL,
                channel TEXT DEFAULT 'Email',
                draft_message TEXT NOT NULL,
                deal_score INTEGER DEFAULT 70,
                risk_status TEXT DEFAULT 'Medium',
                risk_explanation TEXT DEFAULT '',
                status TEXT DEFAULT 'Pending',
                due_date TEXT DEFAULT '',
                deal_id TEXT DEFAULT '',
                conversation_id TEXT DEFAULT '',
                source_type TEXT DEFAULT 'manual',
                reviewed_by TEXT DEFAULT '',
                reviewer_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(approval_queue)").fetchall()
        }
        migrations = {
            "channel": "TEXT DEFAULT 'Email'",
            "deal_score": "INTEGER DEFAULT 70",
            "risk_status": "TEXT DEFAULT 'Medium'",
            "risk_explanation": "TEXT DEFAULT ''",
            "status": "TEXT DEFAULT 'Pending'",
            "due_date": "TEXT DEFAULT ''",
            "deal_id": "TEXT DEFAULT ''",
            "conversation_id": "TEXT DEFAULT ''",
            "source_type": "TEXT DEFAULT 'manual'",
            "reviewed_by": "TEXT DEFAULT ''",
            "reviewer_note": "TEXT DEFAULT ''",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
        }
        for column, definition in migrations.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE approval_queue ADD COLUMN {column} {definition}")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS approval_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id INTEGER NOT NULL,
                deal_name TEXT DEFAULT '',
                action TEXT NOT NULL,
                reviewer TEXT DEFAULT '',
                action_at TEXT NOT NULL,
                details TEXT DEFAULT '',
                reviewer_note TEXT DEFAULT '',
                old_message TEXT DEFAULT '',
                new_message TEXT DEFAULT ''
            )
        """)
        conn.commit()
    finally:
        conn.close()


def add_draft(
    deal_name, recipient, draft_message, channel="Email", deal_score=70,
    risk_status="Medium", risk_explanation="", due_date="", deal_id="",
    conversation_id="", source_type="manual",
):
    conn = get_connection()
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        cursor = conn.execute("""
            INSERT INTO approval_queue (
                deal_name, recipient, channel, draft_message, deal_score,
                risk_status, risk_explanation, status, due_date, deal_id,
                conversation_id, source_type, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?, ?, ?, ?, ?)
        """, (
            deal_name, recipient, channel, draft_message, deal_score,
            risk_status, risk_explanation, due_date, deal_id,
            conversation_id, source_type, now, now,
        ))
        conn.execute("""
            INSERT INTO approval_audit (
                draft_id, deal_name, action, reviewer,
                action_at, details, reviewer_note,
                old_message, new_message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            cursor.lastrowid,
            deal_name,
            "Created",
            "System",
            now,
            "Draft created.",
            "",
            "",
            draft_message,
        ))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_all_drafts():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM approval_queue ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
def get_audit_history(draft_id=None, limit=500):
    """Return audit events, newest first, for one draft or the whole queue."""
    conn = get_connection()
    try:
        if draft_id is not None:
            rows = conn.execute("""
                SELECT *
                FROM approval_audit
                WHERE draft_id = ?
                ORDER BY id DESC
                LIMIT ?
            """, (draft_id, limit)).fetchall()
        else:
            rows = conn.execute("""
                SELECT *
                FROM approval_audit
                ORDER BY id DESC
                LIMIT ?
            """, (limit,)).fetchall()

        return [dict(row) for row in rows]
    finally:
        conn.close()

def _normalize_channel(value):
    value = (value or "").strip().casefold()
    if value in ("whatsapp", "whats app"):
        return "whatsapp"
    if value in ("email", "e-mail"):
        return "email"
    if value in ("call", "calls", "call notes", "call_notes", "phone"):
        return "call notes"
    return value


def search_drafts(query="", status_filter="All", risk_filter="All", channel_filter="All"):
    """Case-insensitive substring search with combined filters."""
    q = (query or "").strip().casefold()
    results = []
    for draft in get_all_drafts():
        if status_filter != "All" and (draft.get("status") or "").casefold() != status_filter.casefold():
            continue
        if risk_filter != "All" and (draft.get("risk_status") or "").casefold() != risk_filter.casefold():
            continue
        if channel_filter != "All" and _normalize_channel(draft.get("channel")) != _normalize_channel(channel_filter):
            continue
        if q:
            searchable = " ".join(str(draft.get(field) or "") for field in (
                "deal_name", "recipient", "draft_message", "deal_id",
                "conversation_id", "channel", "risk_status", "status",
            )).casefold()
            if len(q) == 1:
                words = re.findall(r"[a-z0-9]+", searchable)
                if not any(word.startswith(q) for word in words):
                    continue
            elif q not in searchable:
                # Fuzzy fallback for minor spelling differences.
                candidates = re.findall(r"[a-z0-9-]+", searchable)
                if not any(SequenceMatcher(None, q, token[:max(len(q), len(token))]).ratio() >= 0.78
                           for token in candidates):
                    continue
        results.append(draft)
    return results


def _clean_suggestion_name(raw):
    value = re.sub(r"\[[^\]]+\]\s*", "", raw or "")
    value = re.sub(r"\s*\(CONV-[^)]+\)\s*", "", value)
    value = re.sub(r"\s*\(Unverified\)\s*", "", value, flags=re.IGNORECASE)
    if "—" in value:
        value = value.split("—", 1)[0]
    return re.sub(r"\s+", " ", value).strip(" -—")


def _fuzzy_score(query, draft):
    q = (query or "").strip().casefold()
    if not q:
        return 1.0
    fields = [
        _clean_suggestion_name(draft.get("deal_name", "")).casefold(),
        _clean_suggestion_name(draft.get("recipient", "")).casefold(),
        str(draft.get("deal_id") or "").casefold(),
        str(draft.get("conversation_id") or "").casefold(),
        str(draft.get("channel") or "").casefold(),
        str(draft.get("draft_message") or "").casefold(),
    ]
    if any(q in field for field in fields):
        return 1.0
    tokens = re.findall(r"[a-z0-9-]+", " ".join(fields))
    return max((SequenceMatcher(None, q, token[:max(len(q), len(token))]).ratio()
                for token in tokens), default=0.0)


def get_search_suggestions(drafts, query, limit=6):
    q = (query or "").strip().casefold()
    if not q:
        return []
    found = []
    seen = set()
    for draft in drafts:
        for raw in (draft.get("recipient"), draft.get("deal_name")):
            value = _clean_suggestion_name(raw or "")
            key = value.casefold()
            if not value or key in seen:
                continue
            if q in key or any(word.startswith(q) for word in re.findall(r"[a-z0-9]+", key)):
                seen.add(key)
                found.append(value)
    return found[:limit]


def search_drafts_fuzzy(query="", status_filter="All", risk_filter="All",
                        channel_filter="All", threshold=0.58):
    # Retained for compatibility with earlier UI versions.
    q = (query or "").strip()
    return [
        draft for draft in search_drafts("", status_filter, risk_filter, channel_filter)
        if not q or _fuzzy_score(q, draft) >= threshold
    ]

class ReviewConflict(Exception):
    """The pending draft changed since the reviewer opened it."""


def draft_revision(row):
    return hashlib.sha256(json.dumps(dict(row), sort_keys=True, ensure_ascii=False,
                                     default=str).encode("utf-8")).hexdigest()


def update_status(draft_id, new_status, edited_message=None, reviewed_by="", reviewer_note="",
                  *, expected_revision=None, require_pending=False):
    if new_status not in ("Pending", "Approved", "Rejected"):
        raise ValueError("Invalid draft status.")

    reviewer = (reviewed_by or "").strip()
    if not reviewer:
        raise ValueError("Reviewer name is required.")

    conn = get_connection()
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        # Compare and update in the same SQLite write transaction.
        conn.execute("BEGIN IMMEDIATE")
        old_draft = conn.execute("""
            SELECT *
            FROM approval_queue
            WHERE id = ?
        """, (draft_id,)).fetchone()

        if old_draft is None:
            raise ValueError(f"Draft {draft_id} was not found.")
        if (require_pending and old_draft["status"] != "Pending"
                or expected_revision is not None and draft_revision(old_draft) != expected_revision):
            raise ReviewConflict("Draft changed; reload and review again.")

        old_message = old_draft["draft_message"] or ""
        new_message = (
            edited_message if edited_message is not None
            else old_message
        )
        old_status = old_draft["status"] or "Pending"
        deal_name = old_draft["deal_name"] or ""

        # Determine what the reviewer did.
        if new_status == "Approved":
            action = "Approved"
        elif new_status == "Rejected":
            action = "Rejected"
        elif new_message != old_message:
            action = "Edited"
        elif old_status != new_status:
            action = "Status Changed"
        else:
            action = "Reviewed"

        details = f"Status changed from {old_status} to {new_status}."

        # Update the draft.
        conn.execute("""
            UPDATE approval_queue
            SET draft_message = ?,
                status = ?,
                reviewed_by = ?,
                reviewer_note = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            new_message,
            new_status,
            reviewer,
            reviewer_note or "",
            now,
            draft_id,
        ))

        # Record the action in the separate audit table.
        conn.execute("""
            INSERT INTO approval_audit (
                draft_id, deal_name, action, reviewer,
                action_at, details, reviewer_note,
                old_message, new_message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            draft_id,
            deal_name,
            action,
            reviewer,
            now,
            details,
            reviewer_note or "",
            old_message,
            new_message,
        ))

        # Save the draft update and audit event together.
        conn.commit()

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def sync_drafts_from_deals():
    """Create follow-up drafts from OPEN deals. Scores here are placeholders."""
    init_db()
    conn = get_connection()
    try:
        deals = conn.execute("""
            SELECT d.deal_id, d.client_id, d.title, d.stage, d.status,
                   d.current_budget_inr, d.deadline, c.full_name, c.company_name,
                   (SELECT cv.conversation_id
                    FROM conversation_deals cd JOIN conversations cv
                    ON cv.conversation_id=cd.conversation_id
                    WHERE cd.deal_id=d.deal_id
                    ORDER BY cv.conversation_datetime DESC LIMIT 1) AS linked_conversation_id,
                   (SELECT cv.channel
                    FROM conversation_deals cd JOIN conversations cv
                    ON cv.conversation_id=cd.conversation_id
                    WHERE cd.deal_id=d.deal_id
                    ORDER BY cv.conversation_datetime DESC LIMIT 1) AS linked_channel
            FROM deals d JOIN clients c ON c.client_id=d.client_id
            WHERE d.status='OPEN'
            ORDER BY d.deal_id
        """).fetchall()
        deals = [dict(row) for row in deals]
    finally:
        conn.close()

    existing = {
        (d.get("source_type"), d.get("conversation_id"))
        for d in get_all_drafts() if d.get("conversation_id")
    }
    created = 0
    today = date.today()
    for deal in deals:
        deal_key = str(deal.get("deal_id") or "").strip()
        if not deal_key:
            continue
        conversation_key = deal.get("linked_conversation_id") or f"DEAL-{deal_key}"
        source_key = ("shared_deals", conversation_key)
        if source_key in existing:
            continue
        company = (deal.get("company_name") or "").strip()
        recipient = (deal.get("full_name") or company or "Client").strip()
        title = (deal.get("title") or company or recipient).strip()
        heading = _build_deal_heading(title, "Follow-Up Draft")
        stage = (deal.get("stage") or "current stage").strip()
        due = deal.get("deadline") or (today + timedelta(days=2)).strftime("%Y-%m-%d")
        first_name = recipient.split()[0] if recipient else "team"
        budget = deal.get("current_budget_inr")
        budget_text = f" The current budget is ₹{int(budget):,}." if budget is not None else ""
        message = (
            f"Hi {first_name}, following up on {title}. "
            f"I wanted to check in on the {stage} stage and discuss next steps."
            f"{budget_text} Please let us know if you would like to schedule a call."
        )
        new_id = add_draft(
            heading, recipient, message,
            channel=deal.get("linked_channel") or "Email",
            deal_score=72, risk_status="Medium",
            risk_explanation="Placeholder until Score & Risk integration.",
            due_date=str(due)[:10], deal_id=deal_key,
            conversation_id=conversation_key, source_type="shared_deals",
        )
        if new_id is not None:
            existing.add(source_key)
            created += 1
    return created


def _resolve_dataset_path(path):
    if os.path.isabs(path):
        return path
    candidate = os.path.join(PROJECT_ROOT, path)
    return candidate if os.path.exists(candidate) else path


def _detect_channel(raw_text, fallback="Email"):
    text_lower = (raw_text or "").lower()
    if "whatsapp" in text_lower:
        return "WhatsApp"
    if "call notes" in text_lower:
        return "Call Notes"
    return fallback


def _extract_recipient_from_raw(text):
    match = re.search(r"From:\s*([^<\n]+)", text or "")
    if match:
        return match.group(1).strip()
    match = re.search(r"Contact:\s*([^\n]+)", text or "")
    if match:
        return match.group(1).split(",")[0].strip()
    for speaker in re.findall(r"\]\s*([^:]+):", text or ""):
        speaker = speaker.strip()
        if speaker not in ("Neha Kapoor", "Vikram Joshi", "Sana Qureshi"):
            return speaker
    return "Prospect"


def _infer_risk_and_score(text):
    t = (text or "").casefold()
    if any(k in t for k in ("losing interest", "unconvinced", "objected", "too high", "on hold",
                             "orbitly", "pipewise", "veloxa", "nimbusleads")):
        return "High", 48
    if any(k in t for k in ("not fixed", "evaluating", "board approval", "concern", "worry")):
        return "Medium", 70
    if any(k in t for k in ("confirmed", "approved", "happy", "keen", "enthusiastic")):
        return "Low", 88
    return "Medium", 72


def _format_action_label(action, fallback="Follow-Up"):
    key = (action or "").strip().upper()
    return ACTION_LABELS.get(key, key.replace("_", " ").title() if key else fallback)


def _build_deal_heading(company_or_contact, action_label):
    entity = (company_or_contact or "").strip()
    if not entity or entity.lower() in ("unknown caller", "unverified company", "prospect"):
        entity = "Client Account"
    return f"{entity} — {action_label}"


def _extract_company_from_raw_text(text):
    for pattern in (r"Company:\s*([^\n,]+)", r"Organization:\s*([^\n,]+)",
                    r"@([A-Za-z0-9-]+)\.[A-Za-z]{2,}"):
        match = re.search(pattern, text or "", re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            if "." not in value and value.lower() not in ("gmail", "yahoo", "outlook", "cloudswift"):
                return value.replace("-", " ").title()
    return ""


def import_from_datasets(
    duplicate_json_path="data/synthetic/duplicate_test_cases.json",
    extractions_json_path="data/synthetic/expected_extractions.json",
    raw_conversations_path="data/synthetic/raw_conversations_2.json",
    raw_limit=None, extractions_limit=None,
):
    """Explicitly import synthetic QA data. This function is never run at startup."""
    init_db()
    existing_keys = {
        (d.get("source_type"), d.get("conversation_id"))
        for d in get_all_drafts() if d.get("conversation_id")
    }
    today = date.today()
    report = {
        "imported": 0, "missing_files": [],
        "sources": {"duplicate_test_cases": 0, "expected_extractions": 0, "raw_conversations": 0},
    }

    dup_path = _resolve_dataset_path(duplicate_json_path)
    if os.path.exists(dup_path):
        with open(dup_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        cases = data.get("test_cases") if isinstance(data, dict) else data
        for case in cases if isinstance(cases, list) else []:
            action = case.get("expected_action", "")
            conv_id = (case.get("incoming_conversation_id") or case.get("conversation_id") or "").strip()
            if (action and action not in ACTION_LABELS) or not conv_id or ("duplicate_test_cases", conv_id) in existing_keys:
                continue
            ident = case.get("extracted_identifiers") or case.get("contact") or {}
            name = ident.get("full_name") or "Unknown Caller"
            company = (ident.get("company_name") or "").strip()
            channel = _detect_channel(case.get("incoming_raw_conversation") or case.get("text") or "")
            message = (
                f"Hi {name.split()[0]}, thanks for reaching out. Before we proceed with your request, "
                "could you please confirm your registered email/phone so we link this to the right account?"
            )
            difficulty = (case.get("difficulty_level") or "").upper()
            risk = "High" if difficulty in ("CONFUSING", "HARD", "HIGH") else "Medium"
            new_id = add_draft(
                _build_deal_heading(company or name, _format_action_label(action, "Identity Verification")),
                name if company else f"{name} (Unverified)", message, channel,
                deal_score=55 if risk == "High" else 72, risk_status=risk,
                due_date=(today + timedelta(days=2)).strftime("%Y-%m-%d"),
                deal_id=conv_id, conversation_id=conv_id, source_type="duplicate_test_cases",
            )
            if new_id:
                existing_keys.add(("duplicate_test_cases", conv_id))
                report["sources"]["duplicate_test_cases"] += 1
                report["imported"] += 1
    else:
        report["missing_files"].append(duplicate_json_path)

    ext_path = _resolve_dataset_path(extractions_json_path)
    if os.path.exists(ext_path):
        with open(ext_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        extractions = data.get("extractions") if isinstance(data, dict) else data
        extractions = extractions if isinstance(extractions, list) else []
        if extractions_limit is not None:
            extractions = extractions[:extractions_limit]
        for ext in extractions:
            conv_id = (ext.get("conversation_id") or "").strip()
            if not conv_id or ("expected_extractions", conv_id) in existing_keys:
                continue
            contact = ext.get("contact") or {}
            deals = ext.get("deals") or []
            deal = deals[0] if deals else {}
            name = contact.get("full_name") or "Client"
            company = (contact.get("company_name") or "").strip()
            sentiment = ext.get("sentiment") or "Neutral"
            flags = ext.get("risk_flags_detected") or []
            if "DECLINING_INTEREST" in flags or sentiment == "Negative":
                risk, score = "High", 45
            elif flags:
                risk, score = "Medium", 68
            else:
                risk, score = "Low", 86
            message = (
                f"Hi {name.split()[0]}, following up on our discussion regarding your CRM requirements. "
                "Let us know if you need any details to move forward!"
            )
            due = deal.get("deadline") or (today + timedelta(days=2)).strftime("%Y-%m-%d")
            new_id = add_draft(
                _build_deal_heading(company or name, "Proposal Follow-Up" if deal else "CRM Follow-Up"),
                name, message, "Email", deal_score=score, risk_status=risk,
                due_date=due, deal_id=deal.get("deal_id") or "",
                conversation_id=conv_id, source_type="expected_extractions",
            )
            if new_id:
                existing_keys.add(("expected_extractions", conv_id))
                report["sources"]["expected_extractions"] += 1
                report["imported"] += 1
    else:
        report["missing_files"].append(extractions_json_path)

    raw_path = _resolve_dataset_path(raw_conversations_path)
    if not os.path.exists(raw_path):
        alternative = _resolve_dataset_path("data/synthetic/raw_conversations.json")
        if os.path.exists(alternative):
            raw_path = alternative
    if os.path.exists(raw_path):
        with open(raw_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        conversations = data.get("conversations") if isinstance(data, dict) else data
        conversations = conversations if isinstance(conversations, list) else []
        added = 0
        for conv in conversations:
            if raw_limit is not None and added >= raw_limit:
                break
            conv_id = (conv.get("conversation_id") or "").strip()
            if not conv_id or ("raw_conversations", conv_id) in existing_keys:
                continue
            raw_text = conv.get("text", "")
            channel = conv.get("channel") or _detect_channel(raw_text)
            recipient = _extract_recipient_from_raw(raw_text)
            company = (conv.get("company_name") or "").strip() or _extract_company_from_raw_text(raw_text)
            risk, score = _infer_risk_and_score(raw_text)
            first = recipient.split()[0] if recipient and recipient != "Prospect" else "team"
            message = (
                f"Hi {first}, following up on our recent {channel.lower()} conversation. "
                "Happy to share the updated proposal or hop on a quick call whenever convenient!"
            )
            due = (today + timedelta(days=added % 4)).strftime("%Y-%m-%d")
            new_id = add_draft(
                _build_deal_heading(company or recipient, f"{channel} Follow-Up"),
                recipient, message, channel, deal_score=score, risk_status=risk,
                due_date=due, deal_id=conv_id, conversation_id=conv_id,
                source_type="raw_conversations",
            )
            if new_id:
                existing_keys.add(("raw_conversations", conv_id))
                report["sources"]["raw_conversations"] += 1
                report["imported"] += 1
                added += 1
    else:
        report["missing_files"].append(raw_conversations_path)
    return report


def get_notifications(drafts, days_threshold=2):
    today = date.today()
    overdue, due_soon = [], []
    for draft in drafts:
        if draft.get("status") != "Pending":
            continue
        due_text = (draft.get("due_date") or "").strip()
        if not due_text:
            continue
        try:
            due = datetime.strptime(due_text[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        delta = (due - today).days
        if delta < 0:
            overdue.append((draft, abs(delta)))
        elif delta <= days_threshold:
            due_soon.append((draft, delta))
    return {"overdue": overdue, "due_soon": due_soon}


def seed_demo_data():
    """Optional demo seed. Not called automatically by the Streamlit UI."""
    init_db()
    if get_all_drafts():
        return
    today = date.today()
    add_draft(
        "Narmada MedTech — Proposal Follow-Up", "Narmada MedTech",
        "Hi team, just checking in on the website proposal we shared. Happy to hop on a quick call this week!",
        "Email", deal_score=85, risk_status="Medium",
        risk_explanation="Sample demonstration explanation.",
        due_date=(today + timedelta(days=2)).strftime("%Y-%m-%d"),
        conversation_id="SEED-001", source_type="seed",
    )
    add_draft(
        "Vindhya Logistics — Demo Follow-Up", "Vindhya Logistics",
        "Hello! Following up on the fleet tracking demo. Do you have any questions about the pricing?",
        "WhatsApp", deal_score=74, risk_status="Medium",
        risk_explanation="Sample demonstration explanation.",
        due_date=(today - timedelta(days=1)).strftime("%Y-%m-%d"),
        conversation_id="SEED-002", source_type="seed",
    )


if __name__ == "__main__":
    init_db()
    print(f"Ready. Using shared DB: {DB_PATH}")
