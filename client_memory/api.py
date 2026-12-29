"""FastAPI router and standalone API for Cited Client Memory."""

from typing import Any

from crm_auth import ServiceKey
from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel, Field

from client_memory.memory_service import (
    ask_client_memory,
    get_gemini_model,
    has_live_gemini,
    load_clients_and_conversations,
    sync_memory_index,
)
from client_memory.memory_store import ClientMemoryStore

router = APIRouter(prefix="/memory", tags=["Cited Client Memory"])
_store: ClientMemoryStore | None = None


def get_store() -> ClientMemoryStore:
    global _store
    if _store is None:
        _store = ClientMemoryStore()
    return _store


class MemoryQueryRequest(BaseModel):
    client_id: str = Field(..., min_length=1, description="Client ID, e.g., CL-001")
    question: str = Field(..., min_length=2, description="Plain-English question about the client")
    top_k: int = Field(default=12, ge=1, le=25)


class CitationItem(BaseModel):
    conversation_id: str
    conversation_date: str
    channel: str
    supporting_text: str


class MemoryQueryResponse(BaseModel):
    client_id: str
    client_name: str
    company_name: str
    question: str
    answer: str
    citations: list[CitationItem]
    data_source: str
    ai_mode: str


@router.get("/health")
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
    return {"source": source, "clients": clients}


@router.post("/index")
def rebuild_memory_index(reset: bool = False) -> dict[str, Any]:
    return sync_memory_index(store=get_store(), force_reset=reset)


@router.post("/query", response_model=MemoryQueryResponse)
def query_memory(payload: MemoryQueryRequest) -> dict[str, Any]:
    try:
        return ask_client_memory(
            client_id=payload.client_id.strip(),
            question=payload.question.strip(),
            store=get_store(),
            top_k=payload.top_k,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Client Memory error: {exc}") from exc


app = FastAPI(
    title="CloudSwift | Cited Client Memory API",
    version="1.0.0",
    description="Source-cited client Q&A powered by ChromaDB, SQLite, and Gemini.",
)
app.add_middleware(ServiceKey)

app.include_router(router)


@app.get("/health")
def root_health() -> dict[str, Any]:
    return memory_health()
