"""Integration tests for relational Paste-to-Record scoring data."""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import database
from src.score_and_risk import score_deal
from src.score_risk_data import (
    MANUAL_INDICATOR_FIELDS,
    load_score_risk_records,
    save_score_result,
)


def _seed_deal(db_path: Path) -> None:
    with database.get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO clients(client_id, company_name) VALUES (?, ?)",
            ("CLIENT-1", "Example Co"),
        )
        conn.execute(
            """
            INSERT INTO conversations(
                conversation_id, channel, conversation_datetime, raw_text,
                fingerprint, client_id, state
            ) VALUES (?, ?, ?, ?, ?, ?, 'LINKED')
            """,
            (
                "CONV-1",
                "Email",
                "2026-12-27T10:00:00+00:00",
                "We need this urgently. The competitor quote is delayed. "
                "The budget is a concern. I will send the proposal.",
                "fingerprint-1",
                "CLIENT-1",
            ),
        )
        conn.execute(
            """
            INSERT INTO deals(
                deal_id, client_id, title, stage, status,
                original_budget_inr, current_budget_inr, budget_status
            ) VALUES (?, ?, ?, ?, 'OPEN', ?, ?, ?)
            """,
            ("DEAL-1", "CLIENT-1", "CRM", "Negotiation", 1_500_000, 1_500_000, "TENTATIVE"),
        )
        conn.execute(
            "INSERT INTO conversation_deals VALUES (?, ?, ?)",
            ("CONV-1", "DEAL-1", "CLIENT-1"),
        )
        for field, value, quote in (
            ("sentiment", "Negative", "budget is a concern"),
            ("competitors", "Competitor X", "competitor quote"),
            ("objections", "Budget concern", "budget is a concern"),
        ):
            conn.execute(
                """
                INSERT INTO extraction_evidence(
                    conversation_id, client_id, deal_id, field_name,
                    extracted_value, supporting_text
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("CONV-1", "CLIENT-1", "DEAL-1", field, value, quote),
            )
        conn.execute(
            """
            INSERT INTO tasks(
                task_id, conversation_id, client_id, deal_id, description,
                owner, source_text, due_date, date_confidence
            ) VALUES (?, ?, ?, ?, ?, 'SALESPERSON', ?, ?, 'EXPLICIT')
            """,
            (
                "TASK-1",
                "CONV-1",
                "CLIENT-1",
                "DEAL-1",
                "I will send the proposal.",
                "I will send the proposal.",
                "2026-12-26",
            ),
        )


def test_reads_converts_and_saves_existing_deal_score(tmp_path: Path) -> None:
    db_path = tmp_path / "cloudswift.db"
    database.initialize_database(db_path)
    _seed_deal(db_path)

    record, = load_score_risk_records(db_path, today=date(2026, 12, 28))
    inputs = record["score_inputs"]

    assert record["deal_id"] == "DEAL-1"
    assert record["conversation_id"] == "CONV-1"
    assert inputs == {
        "stage": "Negotiation",
        "value": 1_500_000,
        "sentiment": "Negative",
        "budget_status": "TENTATIVE",
        "urgent": True,
        "delayed": True,
        "competitor": True,
        "budget_objection": True,
        "missed_followup": True,
    }

    result = score_deal(inputs)
    save_score_result(
        record["deal_id"],
        record["conversation_id"],
        inputs,
        result,
        manual_overrides=list(MANUAL_INDICATOR_FIELDS),
        persist_deal_fields=True,
        db_path=db_path,
    )

    with database.get_connection(db_path) as conn:
        saved = conn.execute(
            "SELECT lead_score, risk_level, inputs_json, result_json FROM deal_scores"
        ).fetchone()
        assert saved["lead_score"] == result["lead_score"]
        assert saved["risk_level"] == "High"
        saved_inputs = json.loads(saved["inputs_json"])
        saved_result = json.loads(saved["result_json"])
        assert saved_inputs["_manual_overrides"] == sorted(MANUAL_INDICATOR_FIELDS)
        assert set(saved_result["risk_flags"]) == {
            "delayed_response",
            "negative_sentiment",
            "missed_followup",
            "competitor_comparison",
            "budget_objection",
        }
        assert conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='crm_records'"
        ).fetchone()[0] == 0

    reloaded, = load_score_risk_records(db_path, today=date(2026, 12, 28))
    assert reloaded["score_inputs"]["sentiment"] == "Negative"
    assert reloaded["score_inputs"]["missed_followup"] is True
