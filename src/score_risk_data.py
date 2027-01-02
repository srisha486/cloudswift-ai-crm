"""Convert the relational Paste-to-Record database into Score & Risk inputs."""

from __future__ import annotations
import crm_pg

import hashlib
import json
import re
import sqlite3
from contextlib import closing, nullcontext
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

# Conservative fallback for affirmative, unnamed vendor comparisons.
_VENDOR = re.compile(
    r"(?:^|[.!?:]\s*)\s*(?:we|i)\s*(?:are|am|['’]re|['’]m)\s+"
    r"(?:also\s+)?(?:comparing|evaluating|considering)\s+"
    r"(?:(?:one|two|three|four|several|multiple|\d+)\s+)?"
    r"(?:other|alternative|competing)\s+(?:vendors?|providers?|suppliers?)\b",
    re.I | re.M,
)


def has_vendor_comparison(text):
    return bool(_VENDOR.search(text or ""))


DB_PATH = Path(__file__).resolve().parent.parent / "data" / "cloudswift.db"

SCORE_INPUT_FIELDS = (
    "stage",
    "value",
    "sentiment",
    "budget_status",
    "urgent",
    "delayed",
    "competitor",
    "budget_objection",
    "missed_followup",
)
MANUAL_INDICATOR_FIELDS = (
    "sentiment",
    "urgent",
    "delayed",
    "competitor",
    "budget_objection",
    "missed_followup",
)
_URGENT_RE = re.compile(r"\b(?:urgent(?:ly)?|asap|immediately)\b", re.IGNORECASE)
_DELAYED_RE = re.compile(r"\b(?:delay(?:ed)?|stall(?:ed|ing)?)\b", re.IGNORECASE)


def _connect(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    if crm_pg.enabled():
        return crm_pg.connect()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _sentiment(values: list[str]) -> str:
    for value in values:
        normalized = value.strip().lower()
        if normalized.startswith("pos"):
            return "Positive"
        if normalized.startswith("neg"):
            return "Negative"
    return "Neutral"


def _as_text(value: Any) -> str:
    return str(value or "").strip()


def load_score_risk_records(
    db_path: str | Path = DB_PATH,
    *,
    today: date | None = None,
    _connection: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Load live deal records and convert relational evidence to score inputs."""
    as_of = (today or date.today()).isoformat()
    with (closing(_connect(db_path)) if _connection is None else nullcontext(_connection)) as conn:
        if _connection is None:
            conn.execute("BEGIN")
        deal_rows = conn.execute(
            """
            SELECT d.deal_id, d.client_id, d.title, d.stage, d.status,
                   d.original_budget_inr, d.current_budget_inr,
                   d.budget_status, d.deadline, c.company_name,
                   x.conversation_id, x.channel, x.conversation_datetime,
                   x.raw_text
            FROM deals AS d
            JOIN clients AS c ON c.client_id = d.client_id
            JOIN conversation_deals AS cd ON cd.deal_id = d.deal_id
                                          AND cd.client_id = d.client_id
            JOIN conversations AS x ON x.conversation_id = cd.conversation_id
                                  AND x.client_id = d.client_id
            WHERE x.state = 'LINKED'
            ORDER BY d.deal_id, x.conversation_datetime DESC, x.conversation_id
            """
        ).fetchall()
        evidence_rows = conn.execute(
            """
            SELECT e.deal_id, e.field_name, e.extracted_value, e.supporting_text
            FROM extraction_evidence AS e
            WHERE e.deal_id IS NOT NULL
            ORDER BY e.evidence_id
            """
        ).fetchall()
        task_rows = conn.execute(
            """
            SELECT deal_id, description, owner, due_date, status
            FROM tasks
            WHERE deal_id IS NOT NULL
            """
        ).fetchall()
        score_rows = conn.execute(
            "SELECT deal_id, inputs_json FROM deal_scores"
        ).fetchall()

    evidence_by_deal: dict[str, dict[str, list[str]]] = {}
    for row in evidence_rows:
        fields = evidence_by_deal.setdefault(row["deal_id"], {})
        values = fields.setdefault(row["field_name"], [])
        for value in (row["extracted_value"], row["supporting_text"]):
            text = _as_text(value)
            if text and text not in values:
                values.append(text)

    tasks_by_deal: dict[str, list[sqlite3.Row]] = {}
    for row in task_rows:
        tasks_by_deal.setdefault(row["deal_id"], []).append(row)

    saved_inputs: dict[str, tuple[dict[str, Any], set[str]]] = {}
    for row in score_rows:
        try:
            data = json.loads(row["inputs_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        overrides = data.get("_manual_overrides", [])
        if isinstance(overrides, list):
            saved_inputs[row["deal_id"]] = (
                data,
                {name for name in overrides if name in MANUAL_INDICATOR_FIELDS},
            )

    # A conversation with several deals cannot safely attribute free text to one.
    links = {}
    for linked in deal_rows:
        links.setdefault(linked["conversation_id"], set()).add(linked["deal_id"])
    comparisons = {item["deal_id"] for item in deal_rows
                   if len(links[item["conversation_id"]]) == 1
                   and has_vendor_comparison(item["raw_text"])}
    records: list[dict[str, Any]] = []
    seen_deals: set[str] = set()
    for row in deal_rows:
        deal_id = row["deal_id"]
        if deal_id in seen_deals:
            continue
        seen_deals.add(deal_id)

        deal_evidence = evidence_by_deal.get(deal_id, {})
        deal_tasks = tasks_by_deal.get(deal_id, [])
        source_texts = [
            item["raw_text"] or ""
            for item in deal_rows
            if item["deal_id"] == deal_id
        ]
        all_text = "\n".join(source_texts)
        flags = " ".join(
            value.lower()
            for value in deal_evidence.get("risk_flags_detected", [])
        )

        open_overdue_followup = any(
            task["status"] == "OPEN"
            and task["owner"] == "SALESPERSON"
            and task["due_date"]
            and task["due_date"] < as_of
            for task in deal_tasks
        )
        inputs: dict[str, Any] = {
            "stage": row["stage"] or (
                "Closed Won" if row["status"] == "WON"
                else "Closed Lost" if row["status"] == "LOST"
                else "Discovery"
            ),
            "value": (
                row["current_budget_inr"]
                if row["current_budget_inr"] is not None
                else row["original_budget_inr"] or 0
            ),
            "sentiment": _sentiment(deal_evidence.get("sentiment", [])),
            "budget_status": row["budget_status"] or "UNKNOWN",
            "urgent": bool(_URGENT_RE.search(all_text) or "urgent" in flags),
            "delayed": bool(_DELAYED_RE.search(all_text) or any(
                marker in flags for marker in ("delay", "stall")
            )),
            "competitor": bool(
                deal_evidence.get("competitors")
                or "competitor" in flags
                or deal_id in comparisons
            ),
            "budget_objection": bool(
                deal_evidence.get("objections")
                or "budget" in flags
            ),
            "missed_followup": bool(
                open_overdue_followup
                or "follow" in flags
                or "overdue" in flags
            ),
        }

        saved = saved_inputs.get(deal_id)
        manual_overrides: set[str] = set()
        if saved:
            saved_data, manual_overrides = saved
            for field in manual_overrides:
                if field in saved_data:
                    inputs[field] = saved_data[field]

        summary_parts = []
        for field in ("requirements", "objections", "competitors"):
            values = deal_evidence.get(field, [])
            if values:
                summary_parts.append(f"{field.title()}: " + "; ".join(values))
        if deal_tasks:
            summary_parts.append(
                "Tasks: " + "; ".join(task["description"] for task in deal_tasks)
            )

        outcome = row["status"] or ""
        if outcome not in {"WON", "LOST"}:
            outcome = ""
        records.append(
            {
                "record_id": deal_id,
                "deal_id": deal_id,
                "conversation_id": row["conversation_id"],
                "deal_name": row["title"] or f"Deal {deal_id[-8:]}",
                "company": row["company_name"] or "Unknown Client",
                "channel": row["channel"],
                "recorded_at": row["conversation_datetime"] or "",
                "raw_text": row["raw_text"] or "",
                "summary": " | ".join(summary_parts),
                "outcome": outcome,
                "score_inputs": inputs,
                "manual_overrides": sorted(manual_overrides),
            }
        )
    return records


class ScoreConflict(Exception):
    """The score input snapshot no longer matches the live record."""


def score_revision(record: dict[str, Any]) -> str:
    # Stable across automatic recalculation of identical inputs; changes when
    # relevant inputs, linked conversation, or manual overrides change.
    payload = {key: record.get(key) for key in (
        "deal_id", "conversation_id", "score_inputs", "manual_overrides",
        "outcome", "recorded_at", "summary", "raw_text",
    )}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     default=str).encode("utf-8")).hexdigest()


def save_score_result(
    deal_id: str,
    conversation_id: str,
    inputs: dict[str, Any],
    result: dict[str, Any],
    *,
    manual_overrides: list[str] | None = None,
    persist_deal_fields: bool = False,
    db_path: str | Path = DB_PATH,
    expected_revision: str | None = None,
) -> None:
    """Save a score snapshot using the existing deal_scores row."""
    missing = set(SCORE_INPUT_FIELDS) - set(inputs)
    if missing:
        raise ValueError(f"Missing score inputs: {', '.join(sorted(missing))}")

    score_inputs = {field: inputs[field] for field in SCORE_INPUT_FIELDS}
    overrides = sorted(
        set(manual_overrides or ()) & set(MANUAL_INDICATOR_FIELDS)
    )
    score_inputs["_manual_overrides"] = overrides

    with closing(_connect(db_path)) as conn, conn:
        if expected_revision is not None:
            # Validate under the same SQLite write transaction as the update.
            conn.execute("BEGIN IMMEDIATE")
            current = next((r for r in load_score_risk_records(db_path, _connection=conn)
                            if r["deal_id"] == deal_id), None)
            if current is None or score_revision(current) != expected_revision:
                raise ScoreConflict("Deal changed; reload it before saving.")
        if persist_deal_fields:
            raw_value = float(inputs["value"])
            if raw_value < 0 or not raw_value.is_integer():
                raise ValueError("Deal value must be a non-negative whole number of INR.")
            stage = str(inputs["stage"])
            budget_status = str(inputs["budget_status"]).upper()
            if budget_status not in {"CONFIRMED", "TENTATIVE", "UNKNOWN"}:
                raise ValueError("Unsupported budget status.")
            updated = conn.execute(
                """
                UPDATE deals
                SET stage = ?, current_budget_inr = ?, budget_status = ?
                WHERE deal_id = ?
                """,
                (stage, int(raw_value), budget_status, deal_id),
            )
            if updated.rowcount != 1:
                raise ValueError(f"Unknown deal ID: {deal_id}")

        conn.execute(
            """
            INSERT INTO deal_scores (
                deal_id, conversation_id, lead_score, lead_tier, risk_level,
                explanation, inputs_json, result_json, scored_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(deal_id) DO UPDATE SET
                conversation_id = excluded.conversation_id,
                lead_score = excluded.lead_score,
                lead_tier = excluded.lead_tier,
                risk_level = excluded.risk_level,
                explanation = excluded.explanation,
                inputs_json = excluded.inputs_json,
                result_json = excluded.result_json,
                scored_at = excluded.scored_at
            """,
            (
                deal_id,
                conversation_id,
                int(result["lead_score"]),
                str(result["lead_tier"]),
                str(result["risk_level"]),
                str(result["explanation"]),
                json.dumps(score_inputs, ensure_ascii=False),
                json.dumps(result, ensure_ascii=False),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
