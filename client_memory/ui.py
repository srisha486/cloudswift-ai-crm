"""Streamlit UI for CloudSwift AI-Native CRM — Feature 3: Cited Client Memory."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st

from client_memory.memory_service import (
    NOT_FOUND_TEXT,
    ask_client_memory,
    get_gemini_model,
    has_live_gemini,
    load_clients_and_conversations,
    sync_memory_index,
)
from client_memory.memory_store import ClientMemoryStore

st.set_page_config(page_title="Cited Client Memory", layout="wide")


@st.cache_resource
def get_cached_store() -> ClientMemoryStore:
    store = ClientMemoryStore()
    if store.count() == 0:
        sync_memory_index(store=store)
    return store


store = get_cached_store()
clients, conversations, data_source = load_clients_and_conversations()

st.title("Cited Client Memory")
st.caption(
    "Ask questions about any client across WhatsApp, Email, and Call Notes. "
    "Every answer cites (Date, Channel) or returns 'Not found in client records.'"
)

with st.sidebar:
    st.header("Memory Status")
    if has_live_gemini():
        st.success(f"Gemini Live ({get_gemini_model()})")
    else:
        st.warning("Fallback Mode (add GEMINI_API_KEY in .env for live Gemini)")

    st.write(f"**Data source:** `{data_source}`")
    st.write(f"**Clients loaded:** {len(clients)}")
    st.write(f"**Conversations:** {len(conversations)}")
    st.write(f"**ChromaDB chunks:** {store.count()}")

    if st.button("Rebuild ChromaDB Index", use_container_width=True):
        with st.spinner("Re-indexing client conversations into ChromaDB..."):
            stats = sync_memory_index(store=store, force_reset=True)
            st.success(
                f"Indexed {stats['conversations_indexed']} conversations ({stats['chunks_indexed']} chunks)."
            )
            st.rerun()

if not clients:
    st.info("No client records found yet. Add conversations or seed synthetic data first.")
    st.stop()

client_options = {
    f"{c.get('full_name') or 'Unknown'} — {c.get('company_name') or 'Independent'} [{c['client_id']}]": c
    for c in clients
}

selected_label = st.selectbox("Select Client", list(client_options.keys()))
selected_client = client_options[selected_label]
selected_cid = selected_client["client_id"]
selected_name = selected_client.get("full_name") or selected_cid

st.subheader("Try a Sample Question")
samples = [
    f"What is {selected_name}'s current budget?",
    f"Has {selected_name}'s budget changed?",
    f"What are {selected_name}'s project requirements?",
    f"What was discussed during the previous sales call with {selected_name}?",
    f"What is {selected_name}'s home address?",
]

if "memory_question" not in st.session_state:
    st.session_state.memory_question = samples[0]

btn_cols = st.columns(3)
for idx, sample_q in enumerate(samples):
    if btn_cols[idx % 3].button(sample_q, key=f"sample_mem_{idx}", use_container_width=True):
        st.session_state.memory_question = sample_q

question = st.text_input(
    "Ask a question about this client",
    key="memory_question",
    placeholder="e.g., What objections did they raise?",
)

if st.button("Ask Client Memory", type="primary"):
    if not question.strip():
        st.warning("Please enter a question.")
    else:
        try:
            with st.spinner("Searching ChromaDB records and verifying citations..."):
                res = ask_client_memory(
                    client_id=selected_cid,
                    question=question.strip(),
                    store=store,
                )

            st.subheader("Answer")
            if res["answer"] == NOT_FOUND_TEXT:
                st.warning(NOT_FOUND_TEXT)
            else:
                st.success(res["answer"])

            if res["citations"]:
                st.subheader(f"Source Citations ({len(res['citations'])})")
                for idx, cit in enumerate(res["citations"], 1):
                    label = (
                        f"Source {idx}: ({cit['conversation_date']}, {cit['channel']}) "
                        f"[{cit['conversation_id']}]"
                    )
                    with st.expander(label, expanded=(idx == 1)):
                        st.write(cit["supporting_text"])
            elif res["answer"] != NOT_FOUND_TEXT:
                st.info("No citation snippets returned.")
        except Exception as exc:
            st.error(f"Could not answer question: {exc}")
