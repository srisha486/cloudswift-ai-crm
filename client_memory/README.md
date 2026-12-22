# Cited Client Memory (`client_memory/`)

Feature 3 of the **CloudSwift AI-Native CRM** — answers plain-English questions about any client across **WhatsApp**, **Email**, and **Call Notes** with strict `(YYYY-MM-DD, Channel)` source citations, or returns `"Not found in client records."`.

---

## What It Does & Why It Matters

- **The Problem:** Client commitments, budgets, objections, and call details are buried across WhatsApp chats, emails, and call notes. Normal AI chatbots guess answers without proof, so sales reps don't trust them.
- **How It Works:**
  1. **ChromaDB Indexing (`memory_store.py`):** Conversations are chunked and stored in ChromaDB tagged with `client_id`, `conversation_date`, `channel`, and `conversation_id`.
  2. **Strict Client Isolation & Chronology (`memory_service.py`):** Queries filter strictly by `client_id` (so clients with identical names such as *Rahul Sharma* `CL-007` vs `CL-031` never mix) and sort retrieved chunks oldest → newest so budget changes and latest calls stay accurate.
  3. **Grounded Gemini Answering:** Gemini answers **only** from the retrieved chunks with `(YYYY-MM-DD, Channel)` citations, or returns exact `"Not found in client records."` when absent.
  4. **Seamless Integration:** Reads `LINKED` conversations from the team's shared `database.py` (`data/cloudswift.db`) when available, or local synthetic dataset files in `data/`, or the built-in 100% synthetic `sample_seed.json`.

---

## 5-Minute Quickstart

1. Install dependencies:
   ```bash
   pip install -r client_memory/requirements.txt
   ```
2. Add your `GEMINI_API_KEY` to `.env` in the repo root (never commit `.env`).
3. Run the Streamlit UI:
   ```bash
   streamlit run client_memory/ui.py
   ```
4. (Optional) Run the FastAPI server:
   ```bash
   uvicorn client_memory.api:app --reload --port 8001
   ```
5. Run automated tests:
   ```bash
   pytest tests/test_client_memory.py -v
   ```
