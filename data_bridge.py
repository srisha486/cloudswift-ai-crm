from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

SHARED_DB_PATH = DATA_DIR / "cloudswift.db"
SHARED_JSON_PATH = DATA_DIR / "paste_records_sync.json"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(SHARED_DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS crm_records (
            record_id TEXT PRIMARY KEY,
            deal_name TEXT NOT NULL,
            company TEXT NOT NULL,
            channel TEXT DEFAULT 'Call Notes',
            stage TEXT DEFAULT 'Discovery',
            value REAL DEFAULT 0,
            sentiment TEXT DEFAULT 'Neutral',
            budget_status TEXT DEFAULT 'UNKNOWN',
            urgent INTEGER DEFAULT 0,
            delayed INTEGER DEFAULT 0,
            competitor INTEGER DEFAULT 0,
            budget_objection INTEGER DEFAULT 0,
            missed_followup INTEGER DEFAULT 0,
            summary TEXT DEFAULT '',
            raw_text TEXT DEFAULT '',
            recorded_at TEXT NOT NULL,
            approval_status TEXT DEFAULT 'pending',
            draft_followup TEXT DEFAULT '',
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def normalize_paste_record(raw: dict[str, Any], index: int = 0) -> dict[str, Any]:
    """Normalize a Paste-to-Record payload into a shared CRM record."""
    now_iso = datetime.now(timezone.utc).isoformat()
    record_id = str(
        raw.get("record_id")
        or raw.get("id")
        or f"REC-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{index + 1}"
    )
    deal_name = str(
        raw.get("deal_name")
        or raw.get("title")
        or raw.get("name")
        or f"Deal {index + 1}"
    )
    company = str(
        raw.get("company")
        or raw.get("client")
        or raw.get("account")
        or "Unknown Client"
    )

    value_raw = raw.get("value", raw.get("deal_value", 0))
    try:
        value = float(value_raw or 0)
    except (TypeError, ValueError):
        value = 0.0

    flags = raw.get("risk_flags") if isinstance(raw.get("risk_flags"), list) else []
    flag_text = " ".join(str(f).lower() for f in flags)

    def _flag(key: str, token: str) -> int:
        if key in raw:
            return int(bool(raw[key]))
        return int(token in flag_text)

    return {
        "record_id": record_id,
        "deal_name": deal_name,
        "company": company,
        "channel": str(raw.get("channel") or "Call Notes"),
        "stage": str(raw.get("stage") or "Discovery"),
        "value": value,
        "sentiment": str(raw.get("sentiment") or "Neutral"),
        "budget_status": str(raw.get("budget_status") or "UNKNOWN").upper(),
        "urgent": _flag("urgent", "urgent"),
        "delayed": _flag("delayed", "delay"),
        "competitor": _flag("competitor", "competitor"),
        "budget_objection": _flag("budget_objection", "budget"),
        "missed_followup": _flag("missed_followup", "followup"),
        "summary": str(raw.get("summary") or raw.get("next_step") or ""),
        "raw_text": str(
            raw.get("raw_text")
            or raw.get("conversation_text")
            or raw.get("text")
            or ""
        ),
        "recorded_at": str(raw.get("recorded_at") or raw.get("timestamp") or now_iso),
        "approval_status": str(raw.get("approval_status") or "pending"),
        "draft_followup": str(raw.get("draft_followup") or ""),
    }


def upsert_paste_records(records: list[dict[str, Any]]) -> int:
    """Save confirmed Paste-to-Record items to SQLite and mirror JSON for inspection."""
    if not records:
        return 0

    conn = _connect()
    count = 0
    try:
        for i, item in enumerate(records):
            rec = normalize_paste_record(item, index=i)
            conn.execute(
                """
                INSERT INTO crm_records (
                    record_id, deal_name, company, channel, stage, value, sentiment,
                    budget_status, urgent, delayed, competitor, budget_objection,
                    missed_followup, summary, raw_text, recorded_at,
                    approval_status, draft_followup, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(record_id) DO UPDATE SET
                    deal_name=excluded.deal_name,
                    company=excluded.company,
                    channel=excluded.channel,
                    stage=excluded.stage,
                    value=excluded.value,
                    sentiment=excluded.sentiment,
                    budget_status=excluded.budget_status,
                    urgent=excluded.urgent,
                    delayed=excluded.delayed,
                    competitor=excluded.competitor,
                    budget_objection=excluded.budget_objection,
                    missed_followup=excluded.missed_followup,
                    summary=excluded.summary,
                    raw_text=excluded.raw_text,
                    recorded_at=excluded.recorded_at,
                    approval_status=CASE
                        WHEN crm_records.approval_status != 'pending' AND excluded.approval_status = 'pending'
                        THEN crm_records.approval_status
                        ELSE excluded.approval_status
                    END,
                    draft_followup=COALESCE(NULLIF(excluded.draft_followup, ''), crm_records.draft_followup),
                    payload_json=excluded.payload_json
                """,
                (
                    rec["record_id"],
                    rec["deal_name"],
                    rec["company"],
                    rec["channel"],
                    rec["stage"],
                    rec["value"],
                    rec["sentiment"],
                    rec["budget_status"],
                    rec["urgent"],
                    rec["delayed"],
                    rec["competitor"],
                    rec["budget_objection"],
                    rec["missed_followup"],
                    rec["summary"],
                    rec["raw_text"],
                    rec["recorded_at"],
                    rec["approval_status"],
                    rec["draft_followup"],
                    json.dumps(rec, ensure_ascii=False),
                ),
            )
            count += 1
        conn.commit()
    finally:
        conn.close()

    all_records = load_shared_records()
    SHARED_JSON_PATH.write_text(
        json.dumps(all_records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return count


def load_shared_records() -> list[dict[str, Any]]:
    """Read all records shared from Paste-to-Record (newest first)."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM crm_records ORDER BY recorded_at DESC"
        ).fetchall()
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "record_id": row["record_id"],
                "deal_name": row["deal_name"],
                "company": row["company"],
                "channel": row["channel"],
                "stage": row["stage"],
                "value": row["value"],
                "sentiment": row["sentiment"],
                "budget_status": row["budget_status"],
                "urgent": bool(row["urgent"]),
                "delayed": bool(row["delayed"]),
                "competitor": bool(row["competitor"]),
                "budget_objection": bool(row["budget_objection"]),
                "missed_followup": bool(row["missed_followup"]),
                "summary": row["summary"],
                "raw_text": row["raw_text"],
                "recorded_at": row["recorded_at"],
                "approval_status": row["approval_status"],
                "draft_followup": row["draft_followup"],
            }
        )
    return results


def update_approval_status(
    record_id: str,
    status: str,
    draft_followup: str | None = None,
) -> None:
    """Sync Approval Queue decisions back to the shared record."""
    conn = _connect()
    try:
        if draft_followup is not None:
            conn.execute(
                "UPDATE crm_records SET approval_status = ?, draft_followup = ? WHERE record_id = ?",
                (status, draft_followup, record_id),
            )
        else:
            conn.execute(
                "UPDATE crm_records SET approval_status = ? WHERE record_id = ?",
                (status, record_id),
            )
        conn.commit()
    finally:
        conn.close()

    all_records = load_shared_records()
    SHARED_JSON_PATH.write_text(
        json.dumps(all_records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def record_to_score_inputs(rec: dict[str, Any]) -> dict[str, Any]:
    """Convert a shared CRM record into score_deal() inputs."""
    return {
        "stage": rec.get("stage", "Discovery"),
        "value": rec.get("value", 0) or 0,
        "sentiment": rec.get("sentiment", "Neutral"),
        "budget_status": rec.get("budget_status", "UNKNOWN"),
        "urgent": bool(rec.get("urgent", False)),
        "delayed": bool(rec.get("delayed", False)),
        "competitor": bool(rec.get("competitor", False)),
        "budget_objection": bool(rec.get("budget_objection", False)),
        "missed_followup": bool(rec.get("missed_followup", False)),
    }


def load_records_for_module(module: str) -> list[dict[str, Any]]:
    """Return shared records shaped for downstream CRM modules."""
    records = load_shared_records()
    if module == "client_memory":
        return [
            {
                "id": r["record_id"],
                "company": r["company"],
                "deal_name": r["deal_name"],
                "channel": r["channel"],
                "timestamp": r["recorded_at"],
                "summary": r["summary"],
                "citation": r["raw_text"],
            }
            for r in records
        ]
    if module == "approval_queue":
        return [
            {
                "id": r["record_id"],
                "company": r["company"],
                "deal_name": r["deal_name"],
                "status": r["approval_status"],
                "draft": r["draft_followup"] or r["summary"],
                "stage": r["stage"],
                "value": r["value"],
            }
            for r in records
        ]
    return records



def update_score_risk_record(
    record_id: str,
    updates: dict[str, Any],
) -> bool:
    """Persist Score & Risk edits without changing unrelated CRM fields."""

    allowed_fields = {
        "stage",
        "value",
        "sentiment",
        "budget_status",
        "urgent",
        "delayed",
        "competitor",
        "budget_objection",
        "missed_followup",
    }

    if not record_id:
        raise ValueError("A record ID is required.")

    if not updates:
        raise ValueError("No fields were supplied for updating.")

    invalid_fields = set(updates) - allowed_fields
    if invalid_fields:
        raise ValueError(
            f"Unsupported fields: {', '.join(sorted(invalid_fields))}"
        )

    clean_updates = dict(updates)

    if "value" in clean_updates:
        clean_updates["value"] = float(clean_updates["value"])

    for field in (
        "urgent",
        "delayed",
        "competitor",
        "budget_objection",
        "missed_followup",
    ):
        if field in clean_updates:
            clean_updates[field] = int(bool(clean_updates[field]))

    if "budget_status" in clean_updates:
        clean_updates["budget_status"] = str(
            clean_updates["budget_status"]
        ).upper()

    conn = _connect()

    try:
        row = conn.execute(
            "SELECT payload_json FROM crm_records WHERE record_id = ?",
            (record_id,),
        ).fetchone()

        if row is None:
            return False

        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            payload = {}

        if not isinstance(payload, dict):
            payload = {}

        payload.update(clean_updates)

        assignments = ", ".join(
            f"{field} = ?" for field in clean_updates
        )

        values = list(clean_updates.values())
        values.extend([json.dumps(payload, ensure_ascii=False), record_id])

        conn.execute(
            f"""
            UPDATE crm_records
            SET {assignments}, payload_json = ?
            WHERE record_id = ?
            """,
            values,
        )

        conn.commit()

    finally:
        conn.close()

    all_records = load_shared_records()
    SHARED_JSON_PATH.write_text(
        json.dumps(all_records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    return True


def load_score_risk_overrides() -> dict[str, dict[str, Any]]:
    """Load persisted Score & Risk edits for synthetic records."""

    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS score_risk_overrides (
                record_id TEXT PRIMARY KEY,
                updates_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()

        rows = conn.execute(
            "SELECT record_id, updates_json FROM score_risk_overrides"
        ).fetchall()

        overrides = {}
        for row in rows:
            try:
                updates = json.loads(row["updates_json"])
            except (TypeError, json.JSONDecodeError):
                continue

            if isinstance(updates, dict):
                overrides[str(row["record_id"])] = updates

        return overrides
    finally:
        conn.close()


def save_score_risk_override(
    record_id: str,
    updates: dict[str, Any],
) -> bool:
    """Persist edits for a synthetic Score & Risk record."""

    if not record_id:
        raise ValueError("A record ID is required.")

    allowed_fields = {
        "stage",
        "value",
        "sentiment",
        "budget_status",
        "urgent",
        "delayed",
        "competitor",
        "budget_objection",
        "missed_followup",
    }

    if not updates:
        raise ValueError("No fields were supplied for updating.")

    invalid_fields = set(updates) - allowed_fields
    if invalid_fields:
        raise ValueError(
            f"Unsupported fields: {', '.join(sorted(invalid_fields))}"
        )

    clean_updates = dict(updates)
    clean_updates["value"] = float(clean_updates.get("value", 0))

    for field in (
        "urgent",
        "delayed",
        "competitor",
        "budget_objection",
        "missed_followup",
    ):
        clean_updates[field] = bool(clean_updates.get(field, False))

    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS score_risk_overrides (
                record_id TEXT PRIMARY KEY,
                updates_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            INSERT INTO score_risk_overrides (
                record_id, updates_json, updated_at
            )
            VALUES (?, ?, ?)
            ON CONFLICT(record_id) DO UPDATE SET
                updates_json = excluded.updates_json,
                updated_at = excluded.updated_at
            """,
            (
                record_id,
                json.dumps(clean_updates, ensure_ascii=False),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
        return True
    finally:
        conn.close()
