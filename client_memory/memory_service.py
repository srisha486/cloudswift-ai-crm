import crm_pg
"""Cited Client Memory service: syncs SQLite/JSON records to ChromaDB and answers with citations."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from threading import RLock
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from client_memory.memory_store import (
    ClientMemoryStore,
    compute_conversation_hash,
)

index_lock = RLock()
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

DEFAULT_DB_PATH = ROOT_DIR / "data" / "cloudswift.db"
DATA_DIR = ROOT_DIR / "data"
SAMPLE_SEED_PATH = Path(__file__).resolve().parent / "sample_seed.json"
from gemini_service import generate, http_options, model_names
NOT_FOUND_TEXT = "Not found in client records."


def _get_gemini_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def has_live_gemini() -> bool:
    key = _get_gemini_key()
    return bool(key) and key != "your_gemini_api_key_here"


def get_gemini_model() -> str:
    return model_names()[0]


def _load_from_sqlite(db_path: Path, *, strict: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load clients and LINKED conversations from the shared SQLite database (database.py)."""
    if not crm_pg.enabled() and not db_path.is_file():
        if strict:
            raise FileNotFoundError("Missing shared CRM database")
        return [], []

    with closing(crm_pg.connect() if crm_pg.enabled() else sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if not {"clients", "conversations"}.issubset(tables):
            if strict:
                raise sqlite3.OperationalError("Missing CRM tables")
            return [], []

        clients = [
            dict(r)
            for r in conn.execute(
                "SELECT client_id, full_name, company_name, job_title, city, industry "
                "FROM clients ORDER BY client_id"
            ).fetchall()
        ]
        conversations = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.conversation_id, c.client_id, c.channel,
                       c.conversation_datetime, c.raw_text AS text,
                       cl.full_name, cl.company_name
                FROM conversations c
                JOIN clients cl ON c.client_id = cl.client_id
                WHERE c.state = 'LINKED' AND c.client_id IS NOT NULL
                ORDER BY c.conversation_datetime ASC, c.conversation_id ASC
                """
            ).fetchall()
        ]
        return clients, conversations


def _load_from_dataset_json(data_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load the 50 clients and unique conversations from local dataset JSON files if present."""
    clients_file = data_dir / "clients.json"
    convs_file = data_dir / "raw_conversations.json"
    ext_file = data_dir / "expected_extractions.json"

    if not (clients_file.exists() and convs_file.exists() and ext_file.exists()):
        return [], []

    clients_raw = json.loads(clients_file.read_text(encoding="utf-8-sig")).get("clients", [])
    convs_map = {
        c["conversation_id"]: c
        for c in json.loads(convs_file.read_text(encoding="utf-8-sig")).get("conversations", [])
    }
    extractions = json.loads(ext_file.read_text(encoding="utf-8-sig")).get("extractions", [])
    clients_by_id = {c["client_id"]: c for c in clients_raw}

    linked_convs: list[dict[str, Any]] = []
    for ext in extractions:
        if ext.get("duplicate_of_conversation_id"):
            continue
        cid = ext.get("expected_client_id")
        conv_id = ext.get("conversation_id")
        if cid in clients_by_id and conv_id in convs_map:
            conv = dict(convs_map[conv_id])
            conv["client_id"] = cid
            conv["full_name"] = clients_by_id[cid].get("full_name", "")
            conv["company_name"] = clients_by_id[cid].get("company_name", "")
            linked_convs.append(conv)

    linked_convs.sort(
        key=lambda x: (x.get("conversation_datetime") or "", x.get("conversation_id") or "")
    )
    return clients_raw, linked_convs


def _load_from_builtin_sample() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load built-in 4-client synthetic subset when no local DB or data/ files exist."""
    if not SAMPLE_SEED_PATH.exists():
        return [], []
    payload = json.loads(SAMPLE_SEED_PATH.read_text(encoding="utf-8-sig"))
    clients = payload.get("clients", [])
    clients_by_id = {c["client_id"]: c for c in clients}
    convs: list[dict[str, Any]] = []
    for item in payload.get("conversations", []):
        conv = dict(item)
        cinfo = clients_by_id.get(conv.get("client_id", ""), {})
        conv["full_name"] = cinfo.get("full_name", "")
        conv["company_name"] = cinfo.get("company_name", "")
        convs.append(conv)
    return clients, convs


def load_clients_and_conversations(
    db_path: Path | None = None,
    data_dir: Path | None = None,
    *, sqlite_only: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Resolve client records from shared SQLite DB, local dataset JSONs, or built-in sample."""
    target_db = db_path or DEFAULT_DB_PATH
    target_data = data_dir or DATA_DIR

    clients, convs = _load_from_sqlite(target_db, strict=sqlite_only)
    if crm_pg.enabled():
        return clients, convs, "postgres"
    if sqlite_only or (clients and convs):
        return clients, convs, "sqlite"

    clients, convs = _load_from_dataset_json(target_data)
    if clients and convs:
        return clients, convs, "dataset_json"

    clients, convs = _load_from_builtin_sample()
    return clients, convs, "builtin_sample"


def sync_memory_index(
    store: ClientMemoryStore | None = None,
    db_path: Path | None = None,
    data_dir: Path | None = None,
    force_reset: bool = False,
    *, sqlite_only: bool = False,
) -> dict[str, Any]:
    """Incrementally sync linked conversations into ChromaDB (add/update changed, remove stale)."""
    mem_store = store or ClientMemoryStore()
    if sqlite_only:
        target = db_path or DEFAULT_DB_PATH
        if not crm_pg.enabled() and not target.is_file():
            raise FileNotFoundError("Missing memory database")
        clients, convs = _load_from_sqlite(target, strict=True)
        source = "postgres" if crm_pg.enabled() else "sqlite"
    else:
        clients, convs, source = load_clients_and_conversations(db_path=db_path, data_dir=data_dir)
    # Validate the source before resetting any index.
    if force_reset:
        mem_store.reset()
    existing_fingerprints = {} if force_reset else mem_store.get_indexed_fingerprints()

    desired_ids: set[str] = set()
    chunks_indexed = 0
    conversations_updated = 0

    for conv in convs:
        conv_id = str(conv["conversation_id"])
        desired_ids.add(conv_id)
        raw_text = conv.get("text") or conv.get("raw_text") or ""
        conv_dt = conv.get("conversation_datetime") or ""
        client_name = conv.get("full_name", "")
        company_name = conv.get("company_name", "")

        digest = compute_conversation_hash(
            channel=conv["channel"],
            conversation_datetime=conv_dt,
            raw_text=raw_text,
            client_id=conv["client_id"],
            client_name=client_name,
            company_name=company_name,
        )

        # Skip unchanged conversations so queries stay fast
        if existing_fingerprints.get(conv_id) == digest:
            continue

        chunks_indexed += mem_store.upsert_conversation(
            conversation_id=conv_id,
            client_id=conv["client_id"],
            channel=conv["channel"],
            conversation_datetime=conv_dt,
            raw_text=raw_text,
            client_name=client_name,
            company_name=company_name,
            content_hash=digest,
        )
        conversations_updated += 1

    # Remove stale or unlinked conversations that are no longer in the active source
    removed_count = 0
    for stale_id in set(existing_fingerprints.keys()) - desired_ids:
        mem_store.delete_conversation(stale_id)
        removed_count += 1

    return {
        "source": source,
        "clients_count": len(clients),
        "conversations_indexed": len(convs),
        "conversations_updated": conversations_updated,
        "conversations_removed": removed_count,
        "chunks_indexed": chunks_indexed,
        "total_vectors": mem_store.count(),
    }


def _call_gemini_with_retry(prompt: str) -> str:
    with genai.Client(http_options=http_options(), api_key=_get_gemini_key()) as client:
        config = types.GenerateContentConfig(temperature=0.1)
        return generate(client, shared=True, contents=prompt, config=config).text.strip()


def _fallback_cited_answer(
    question: str,
    chunks: list[dict[str, Any]],
    client_name: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic keyword-grounded fallback when GEMINI_API_KEY is not configured."""
    if not chunks:
        return NOT_FOUND_TEXT, []

    stop_words = {
        "what", "when", "where", "which", "who", "whom", "whose", "does", "did",
        "have", "has", "been", "being", "about", "client", "records", "their",
        "there", "this", "that", "with", "from", "during", "make", "made",
        "sales", "current", "original", "project",
    }
    name_tokens = {tok.lower() for tok in re.findall(r"[a-zA-Z0-9]+", client_name)}
    keywords = [
        w.lower()
        for w in re.findall(r"[a-zA-Z0-9]{4,}", question)
        if w.lower() not in stop_words and w.lower() not in name_tokens
    ]

    q_low = question.lower()
    intent_terms: list[str] = []
    if "budget" in q_low:
        intent_terms = ["budget", "inr", "lakh", "lakhs", "rs.", "₹", "confirmed", "cost"]
    elif "objection" in q_low:
        intent_terms = ["concern", "worried", "issue", "lack", "hesitant", "expensive", "delay"]
    elif "requirement" in q_low:
        intent_terms = ["need", "require", "looking for", "import", "integration", "sso", "feature"]
    elif "competitor" in q_low:
        intent_terms = ["competitor", "zoho", "salesforce", "hubspot", "freshsales", "pipedrive", "leadsquared"]
    elif "commitment" in q_low or "salesperson" in q_low:
        intent_terms = ["let me", "i will share", "i'll share", "send ", "share ", "schedule "]
    elif "call" in q_low and "previous" in q_low:
        intent_terms = ["call", "discussed", "follow-up", "demo"]
    search_terms = intent_terms or keywords
    matched: list[dict[str, Any]] = []
    for chunk in chunks:
        text_low = chunk["snippet"].lower()
        if "call" in q_low and "previous" in q_low and chunk["channel"] == "Call Notes":
            matched.append(chunk)
        elif search_terms and any(kw in text_low for kw in search_terms):
            matched.append(chunk)

    if not matched:
        return NOT_FOUND_TEXT, []

    parts = []
    for item in matched[:3]:
        snippet_clean = " ".join(item["snippet"].splitlines())[:220]
        parts.append(f"{snippet_clean} ({item['conversation_date']}, {item['channel']})")
    return " ".join(parts), matched[:3]


def _extract_cited_subset(answer: str, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return only chunks whose date or conversation_id are referenced (or all retrieved if general)."""
    matched = [
        c
        for c in chunks
        if c["conversation_date"] in answer or c["conversation_id"] in answer
    ]
    return matched if matched else chunks


def ask_client_memory(
    client_id: str,
    question: str,
    store: ClientMemoryStore | None = None,
    db_path: Path | None = None,
    data_dir: Path | None = None,
    top_k: int = 12,
    use_gemini: bool = True,
    *, sqlite_only: bool = False,
) -> dict[str, Any]:
    """Answer a question about a specific client with (date, channel) citations or exact Not found."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Question cannot be empty.")

    mem_store = store or ClientMemoryStore()
    clients, conversations, source = load_clients_and_conversations(
        db_path=db_path, data_dir=data_dir, sqlite_only=sqlite_only)
    client_map = {c["client_id"]: c for c in clients}

    if client_id not in client_map:
        raise LookupError(f"Client '{client_id}' was not found.")

    with index_lock:
        # Auto-sync whenever index is empty OR active source is live SQLite so new saves appear automatically
        if mem_store.count() == 0 or source in ("sqlite","postgres"):
            sync_memory_index(store=mem_store, db_path=db_path, data_dir=data_dir, sqlite_only=sqlite_only)

        chunks = mem_store.query_client(client_id=client_id, question=clean_q, top_k=top_k)
    if sqlite_only:
        # Prevent stale/deleted/relinked vector metadata from being used as citations.
        live_clients, live_conversations, _ = load_clients_and_conversations(db_path=db_path, sqlite_only=True)
        client_map = {c["client_id"]: c for c in live_clients}
        if client_id not in client_map:
            raise LookupError("Client no longer exists.")
        allowed = {str(c["conversation_id"]): c for c in live_conversations if c["client_id"] == client_id}
        chunks = [chunk for chunk in chunks
                  if str(chunk.get("conversation_id")) in allowed
                  and chunk.get("client_id") == client_id
                  and chunk.get("channel") == allowed[str(chunk["conversation_id"])]["channel"]
                  and chunk.get("conversation_date") == (str(allowed[str(chunk["conversation_id"])].get("conversation_datetime") or "").strip()[:10] or "unknown")
                  and isinstance(chunk.get("snippet"), str) and bool(chunk["snippet"])
                  and chunk["snippet"] in allowed[str(chunk["conversation_id"])]["text"]]
    client_info = client_map[client_id]
    client_name = client_info.get("full_name") or client_id
    company_name = client_info.get("company_name") or ""

    if not chunks:
        return {
            "client_id": client_id,
            "client_name": client_name,
            "company_name": company_name,
            "question": clean_q,
            "answer": NOT_FOUND_TEXT,
            "citations": [],
            "data_source": source,
            "ai_mode": "gemini" if (use_gemini and has_live_gemini()) else "fallback",
        }

    if use_gemini and has_live_gemini():
        sources_text = "\n\n".join(
            f"[{c['conversation_id']} | Date: {c['conversation_date']} | Channel: {c['channel']}]\n{c['snippet']}"
            for c in chunks
        )
        relational_ctx = get_client_relational_context(client_id=client_id, db_path=db_path)
        prompt = f"""
You are CloudSwift's Cited Client Memory assistant.
Answer the question about client "{client_name}" ({company_name}, ID: {client_id}) using ONLY the client records below (sorted oldest to newest).

STRICT RULES:
1. Every factual claim MUST include an explicit citation in the exact format (YYYY-MM-DD, Channel), e.g. (2026-12-07, Call Notes) or (2026-11-16, WhatsApp).
2. Pay careful attention to dates:
   - "Original budget" = the earliest stated budget.
   - "Current budget" = the latest stated budget figure in the records (ignore earlier "not final" remarks if a newer message confirms or updates the amount). Reply {NOT_FOUND_TEXT} ONLY if no budget amount exists or the latest budget note explicitly says undecided / no budget yet.
   - "Budget changed" = compare earliest vs latest budget and cite both dates/channels.
   - "Previous sales call" = summarize the most recent Call Notes record with its citation.
   - "Follow-up" = include any `Follow-up:` action, callback request, or follow-up note in the records, resolve relative dates like "tomorrow" from that message's date (YYYY-MM-DD), and cite (YYYY-MM-DD, Channel).
3. NEVER invent facts, guess, or use external knowledge.
4. If the records do NOT contain the answer to the question, reply with ONLY this exact sentence:
{NOT_FOUND_TEXT}

Client Records (Chronological):
{sources_text}

Structured Relational Records (Deals / Tasks / Evidence):
{relational_ctx}

Question: {clean_q}
"""
        answer = _call_gemini_with_retry(prompt)
        if not answer or "not found in client records" in answer.lower():
            answer = NOT_FOUND_TEXT
            used_chunks = []
        else:
            used_chunks = _extract_cited_subset(answer, chunks)
        ai_mode = "gemini"
    else:
        answer, used_chunks = _fallback_cited_answer(
            clean_q, chunks, client_name=client_name
        )
        ai_mode = "fallback"

    citations = [
        {
            "conversation_id": c["conversation_id"],
            "conversation_date": c["conversation_date"],
            "channel": c["channel"],
            "supporting_text": c["snippet"],
        }
        for c in used_chunks
    ]

    return {
        "client_id": client_id,
        "client_name": client_name,
        "company_name": company_name,
        "question": clean_q,
        "answer": answer,
        "citations": citations,
        "data_source": source,
        "ai_mode": ai_mode,
    }


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def get_client_relational_context(client_id: str, db_path: Path | None = None) -> str:
    """Load client-scoped deals, tasks, and extraction_evidence from SQLite."""
    target_db = db_path or DEFAULT_DB_PATH
    if not crm_pg.enabled() and not target_db.exists():
        return ""

    sections: list[str] = []
    with closing(crm_pg.connect() if crm_pg.enabled() else sqlite3.connect(target_db)) as conn:
        conn.row_factory = sqlite3.Row
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        if "deals" in tables:
            deal_cols = _table_columns(conn, "deals")
            if "conversation_deals" in tables and "conversations" in tables:
                rows = conn.execute(
                    """
                    SELECT DISTINCT d.*, cd.conversation_id
                    FROM deals d
                    JOIN conversation_deals cd ON d.deal_id = cd.deal_id
                    JOIN conversations c ON cd.conversation_id = c.conversation_id
                    WHERE c.client_id = ?
                    """,
                    (client_id,),
                ).fetchall()
            elif "client_id" in deal_cols:
                rows = conn.execute("SELECT * FROM deals WHERE client_id = ?", (client_id,)).fetchall()
            else:
                rows = []
            if rows:
                lines = [
                    "- " + ", ".join(f"{k}={v}" for k, v in dict(r).items() if v is not None)
                    for r in rows[:15]
                ]
                sections.append("Deals:\n" + "\n".join(lines))

        if "tasks" in tables:
            task_cols = _table_columns(conn, "tasks")
            if "client_id" in task_cols:
                rows = conn.execute("SELECT * FROM tasks WHERE client_id = ?", (client_id,)).fetchall()
            elif "conversations" in tables and "conversation_id" in task_cols:
                rows = conn.execute(
                    """
                    SELECT t.* FROM tasks t
                    JOIN conversations c ON t.conversation_id = c.conversation_id
                    WHERE c.client_id = ?
                    """,
                    (client_id,),
                ).fetchall()
            else:
                rows = []
            if rows:
                lines = [
                    "- " + ", ".join(f"{k}={v}" for k, v in dict(r).items() if v is not None)
                    for r in rows[:15]
                ]
                sections.append("Tasks / Follow-ups:\n" + "\n".join(lines))

        if "extraction_evidence" in tables:
            ev_cols = _table_columns(conn, "extraction_evidence")
            if "client_id" in ev_cols:
                rows = conn.execute(
                    "SELECT * FROM extraction_evidence WHERE client_id = ?", (client_id,)
                ).fetchall()
            elif "conversations" in tables and "conversation_id" in ev_cols:
                rows = conn.execute(
                    """
                    SELECT e.* FROM extraction_evidence e
                    JOIN conversations c ON e.conversation_id = c.conversation_id
                    WHERE c.client_id = ?
                    """,
                    (client_id,),
                ).fetchall()
            else:
                rows = []
            if rows:
                lines = [
                    "- " + ", ".join(f"{k}={v}" for k, v in dict(r).items() if v is not None)
                    for r in rows[:20]
                ]
                sections.append("Extraction Evidence:\n" + "\n".join(lines))

    return "\n\n".join(sections)


def sync_from_paste_feed(
    last_version: int = 0,
    store: ClientMemoryStore | None = None,
    db_path: Path | None = None,
    state_file: Path | None = None,
    *, sqlite_only: bool = False,
) -> dict[str, Any]:
    """Incrementally sync ChromaDB using paste_sync.changes_after() without duplicates."""
    from paste_sync import changes_after

    target_db = db_path or DEFAULT_DB_PATH
    state_path = state_file or (DATA_DIR / "paste_sync_state.json")

    version = last_version
    if version == 0 and state_path.exists():
        try:
            version = int(json.loads(state_path.read_text(encoding="utf-8")).get("last_version", 0))
        except Exception:
            version = 0

    changes = changes_after(version=version, db_path=target_db)
    if not changes:
        return {"processed": 0, "last_version": version, "rebuilt": False}

    mem_store = store or ClientMemoryStore()
    needs_full_sync = any(ch.get("action") != "SAVED" for ch in changes)
    if needs_full_sync:
        sync_memory_index(store=mem_store, db_path=target_db, force_reset=False, sqlite_only=sqlite_only)
    else:
        clients, convs, _ = load_clients_and_conversations(db_path=target_db, sqlite_only=sqlite_only)
        client_map = {c["client_id"]: c for c in clients}
        conv_map = {str(c["conversation_id"]): c for c in convs}
        for ch in changes:
            conv_id = str(ch.get("conversation_id") or "")
            conv = conv_map.get(conv_id)
            if not conv:
                continue
            cinfo = client_map.get(conv["client_id"], {})
            raw_text = conv.get("text") or conv.get("raw_text") or ""
            conv_dt = conv.get("conversation_datetime") or ""
            digest = compute_conversation_hash(
                channel=conv["channel"],
                conversation_datetime=conv_dt,
                raw_text=raw_text,
                client_id=conv["client_id"],
                client_name=cinfo.get("full_name", ""),
                company_name=cinfo.get("company_name", ""),
            )
            mem_store.upsert_conversation(
                conversation_id=conv_id,
                client_id=conv["client_id"],
                channel=conv["channel"],
                conversation_datetime=conv_dt,
                raw_text=raw_text,
                client_name=cinfo.get("full_name", ""),
                company_name=cinfo.get("company_name", ""),
                content_hash=digest,
            )

    new_version = max(int(ch["version"]) for ch in changes)
    state_path.write_text(json.dumps({"last_version": new_version}), encoding="utf-8")
    return {"processed": len(changes), "last_version": new_version, "rebuilt": needs_full_sync}
