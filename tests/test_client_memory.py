"""Unit and API tests for Feature 3: Cited Client Memory."""

from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import client_memory.api as api_mod
import client_memory.memory_service as memory_service
from client_memory.memory_service import (
    NOT_FOUND_TEXT,
    ask_client_memory,
    sync_memory_index,
)
from client_memory.memory_store import ClientMemoryStore
from database import fingerprint, get_connection, initialize_database


@pytest.fixture()
def isolated_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run tests deterministically against an isolated ChromaDB folder without network calls."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    chroma_dir = tmp_path / "chroma_mem"
    store = ClientMemoryStore(persist_dir=chroma_dir)
    # Force sample_seed fallback by pointing data_dir and db_path at empty temp paths
    missing_db = tmp_path / "missing.db"
    empty_data = tmp_path / "empty_data"
    empty_data.mkdir()
    sync_memory_index(store=store, db_path=missing_db, data_dir=empty_data, force_reset=True)
    return store, missing_db, empty_data


def test_cited_answer_and_not_found_guardrail(isolated_memory):
    store, db_path, data_dir = isolated_memory

    res = ask_client_memory(
        client_id="CL-001",
        question="What is Aarav Mehta's current budget?",
        store=store,
        db_path=db_path,
        data_dir=data_dir,
        use_gemini=False,
    )
    assert res["client_id"] == "CL-001"
    assert "(2026-" in res["answer"]
    assert len(res["citations"]) >= 1
    assert all("conversation_date" in c and "channel" in c for c in res["citations"])

    unavail = ask_client_memory(
        client_id="CL-001",
        question="What is Aarav Mehta's home address?",
        store=store,
        db_path=db_path,
        data_dir=data_dir,
        use_gemini=False,
    )
    assert unavail["answer"] == NOT_FOUND_TEXT
    assert unavail["citations"] == []


def test_strict_client_id_isolation_for_duplicate_names(isolated_memory):
    """CL-007 and CL-031 are both named Rahul Sharma; queries must never cross-contaminate."""
    store, db_path, data_dir = isolated_memory

    cl007_chunks = store.query_client("CL-007", "Rahul Sharma requirements", top_k=10)
    cl031_chunks = store.query_client("CL-031", "Rahul Sharma requirements", top_k=10)

    assert len(cl007_chunks) >= 1
    assert len(cl031_chunks) >= 1
    assert all(c["client_id"] == "CL-007" for c in cl007_chunks)
    assert all(c["client_id"] == "CL-031" for c in cl031_chunks)
    assert {c["conversation_id"] for c in cl007_chunks}.isdisjoint(
        {c["conversation_id"] for c in cl031_chunks}
    )


def test_integrates_with_team_sqlite_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify Cited Client Memory reads LINKED conversations directly from database.py schema."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db_path = tmp_path / "cloudswift.db"
    initialize_database(db_path)

    conv_row = {
        "channel": "WhatsApp",
        "conversation_datetime": "2026-12-10T10:30:00+05:30",
        "text": "Hi, Priya here. Approved budget is INR 12,00,000 for Q1 CRM rollout.",
    }
    fp = fingerprint(conv_row)

    with closing(get_connection(db_path)) as db:
        db.execute(
            "INSERT INTO clients (client_id, full_name, company_name) VALUES (?, ?, ?)",
            ("CL-900", "Priya Demo", "Kaveri Systems"),
        )
        db.execute(
            """
            INSERT INTO conversations (
                conversation_id, channel, conversation_datetime, raw_text,
                fingerprint, client_id, state
            ) VALUES (?, ?, ?, ?, ?, ?, 'LINKED')
            """,
            (
                "CONV-900",
                conv_row["channel"],
                conv_row["conversation_datetime"],
                conv_row["text"],
                fp,
                "CL-900",
            ),
        )
        db.commit()

    store = ClientMemoryStore(persist_dir=tmp_path / "chroma_sql")
    empty_data = tmp_path / "empty_data"
    empty_data.mkdir()

    stats = sync_memory_index(store=store, db_path=db_path, data_dir=empty_data)
    assert stats["source"] == "sqlite"
    assert stats["conversations_indexed"] == 1

    ans = ask_client_memory(
        client_id="CL-900",
        question="What is the approved budget?",
        store=store,
        db_path=db_path,
        data_dir=empty_data,
        use_gemini=False,
    )
    assert "(2026-12-10, WhatsApp)" in ans["answer"]
    assert ans["data_source"] == "sqlite"


def test_fastapi_memory_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")

    # Isolate this API test from the developer's real shared database.
    missing_db = tmp_path / "missing_api.db"
    empty_data = tmp_path / "empty_api_data"
    empty_data.mkdir()
    monkeypatch.setattr(memory_service, "DEFAULT_DB_PATH", missing_db)
    monkeypatch.setattr(memory_service, "DATA_DIR", empty_data)

    test_store = ClientMemoryStore(persist_dir=tmp_path / "api_chroma")
    monkeypatch.setattr(api_mod, "_store", test_store)
    sync_memory_index(store=test_store, force_reset=True)

    key = "m" * 43
    monkeypatch.setenv("CLOUDSWIFT_API_KEY", key)
    client = TestClient(api_mod.app, headers={"X-API-Key": key})
    health = client.get("/memory/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    clients_resp = client.get("/memory/clients")
    assert clients_resp.status_code == 200
    assert len(clients_resp.json()["clients"]) >= 4

    q_resp = client.post(
        "/memory/query",
        json={"client_id": "CL-001", "question": "What is Aarav Mehta's home address?"},
    )
    assert q_resp.status_code == 200
    assert q_resp.json()["answer"] == NOT_FOUND_TEXT
