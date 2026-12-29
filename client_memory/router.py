"""FastAPI APIRouter for Cited Client Memory."""

from typing import Any
"""FastAPI APIRouter for Cited Client Memory."""

from typing import Any
import sqlite3
from functools import wraps

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from client_memory.memory_service import (
    ask_client_memory,
    index_lock,
    get_gemini_model,
    has_live_gemini,
    load_clients_and_conversations,
    sync_from_paste_feed,
    sync_memory_index,
)
from client_memory.memory_store import ClientMemoryStore

router = APIRouter(prefix="/memory", tags=["Cited Client Memory"])
_store: ClientMemoryStore | None = None


def _serialized(func):
    @wraps(func)
    def guarded(*args, **kwargs):
        with index_lock:
            return func(*args, **kwargs)
    return guarded


@_serialized
def get_store() -> ClientMemoryStore:
    global _store
    if _store is None:
        _store = ClientMemoryStore()
    return _store


class MemoryAskRequest(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=200, description="Client ID, e.g., CL-001")
    question: str = Field(..., min_length=2, max_length=2000, description="Plain-English question about the client")
    top_k: int = Field(default=12, ge=1, le=25)


class CitationItem(BaseModel):
    conversation_id: str
    conversation_date: str
    channel: str
    supporting_text: str


class MemoryAskResponse(BaseModel):
    client_id: str
    client_name: str
    company_name: str
    question: str
    answer: str
    citations: list[CitationItem]
    data_source: str
    ai_mode: str


@router.get("/health")
@_serialized
def memory_health() -> dict[str, Any]:
    store = get_store()
    return {
        "status": "ok",
        "ai_mode": "gemini" if has_live_gemini() else "fallback",
        "gemini_model": get_gemini_model(),
        "indexed_chunks": store.count(),
    }


@router.get("/clients")
def list_memory_clients() -> dict[str, Any]:
    clients, _, source = load_clients_and_conversations()
def _live_records():
    try:
        return load_clients_and_conversations(sqlite_only=True)
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Shared CRM memory records unavailable.") from None


@router.get("/overview")
@_serialized
def overview():
    clients, conversations, source = _live_records()
    try:
        return {"source": source, "clients": clients,
                "conversation_count": len(conversations), "indexed_chunks": get_store().count(),
                "ai_mode": "gemini" if has_live_gemini() else "fallback",
                "gemini_model": get_gemini_model()}
    except Exception:
        raise HTTPException(503, "Memory index status unavailable.") from None


@router.get("/clients")
def list_memory_clients() -> dict[str, Any]:
    clients, _, source = _live_records()
    return {"source": source, "clients": clients}


@router.get("/{client_id}/conversations")
def list_client_conversations(client_id: str) -> dict[str, Any]:
    clean_id = client_id.strip()
    clients, conversations, source = load_clients_and_conversations()
    clients, conversations, source = _live_records()

    matched_client = next(
        (c for c in clients if str(c.get("client_id", "")).strip() == clean_id),
        None,
    )
    if matched_client is None:
        raise HTTPException(status_code=404, detail=f"Client '{clean_id}' not found.")

    client_convos = [
        conv for conv in conversations if str(conv.get("client_id", "")).strip() == clean_id
    ]
    return {
        "source": source,
        "client_id": clean_id,
        "client": matched_client,
        "conversations": client_convos,
    }


@router.post("/sync")
def sync_memory(force_reset: bool = False) -> dict[str, Any]:
    store = get_store()
    paste_sync = sync_from_paste_feed(store=store)
    index_sync = sync_memory_index(store=store, force_reset=force_reset)
@_serialized
def sync_memory(force_reset: bool = False) -> dict[str, Any]:
    _live_records()
    store = get_store()
    paste_sync = sync_from_paste_feed(store=store, sqlite_only=True)
    index_sync = sync_memory_index(store=store, force_reset=force_reset, sqlite_only=True)
    return {
        "paste_sync": paste_sync,
        "index_sync": index_sync,
    }


def _run_ask(payload: MemoryAskRequest) -> dict[str, Any]:
    try:
        return ask_client_memory(
            client_id=payload.client_id.strip(),
            question=payload.question.strip(),
            store=get_store(),
            top_k=payload.top_k,
            sqlite_only=True,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Client Memory error: {exc}") from exc
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Shared CRM memory records unavailable.") from None
    except Exception:
        raise HTTPException(502, "Client Memory service could not answer.") from None


@router.post("/ask", response_model=MemoryAskResponse)
def ask_memory(payload: MemoryAskRequest) -> dict[str, Any]:
    return _run_ask(payload)


@router.post("/query", response_model=MemoryAskResponse)
def query_memory_alias(payload: MemoryAskRequest) -> dict[str, Any]:
    return _run_ask(payload)

@router.post("/index")
@_serialized
def rebuild_memory_index(reset: bool = False):
    _live_records()
    return sync_memory_index(
        store=get_store(),
        force_reset=reset, sqlite_only=True
    )
