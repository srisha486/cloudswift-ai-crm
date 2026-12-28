import os
from dotenv import load_dotenv
from google import genai
from database import DB_PATH
from copilot.sql_guard import run_readonly_query
from copilot.db_loader import ensure_seeded

load_dotenv()

DEFAULT_DB_PATH = str(DB_PATH)

SCHEMA_TEXT = """
Table clients (
    client_id TEXT PRIMARY KEY,
    full_name TEXT,
    company_name TEXT,
    job_title TEXT,
    city TEXT,
    industry TEXT,
    assigned_salesperson_id TEXT
)

Table deals (
    deal_id TEXT PRIMARY KEY,
    client_id TEXT, -- FK to clients.client_id
    title TEXT,
    stage TEXT,
    status TEXT, -- 'OPEN', 'WON', 'LOST'
    original_budget_inr INTEGER,
    current_budget_inr INTEGER,
    budget_status TEXT, -- 'CONFIRMED', 'TENTATIVE', 'UNKNOWN'
    deadline TEXT
)

Table deal_scores (
    deal_id TEXT PRIMARY KEY, -- FK to deals.deal_id
    conversation_id TEXT,
    lead_score INTEGER, -- 0 to 100
    lead_tier TEXT,
    risk_level TEXT,
    explanation TEXT,
    inputs_json TEXT,
    result_json TEXT,
    scored_at TEXT
)

Relationships:
- Join deals to clients using: deals.client_id = clients.client_id
- Join deals to deal_scores using: LEFT JOIN deal_scores ON deals.deal_id = deal_scores.deal_id
  (Use LEFT JOIN so newly saved deals without a score yet still appear.)
"""


def ask_pipeline_copilot(question: str, db_path: str = DEFAULT_DB_PATH) -> dict:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    sql_prompt = f"""
You are a SQLite query generator for a CRM pipeline.
Schema:
{SCHEMA_TEXT}

Rules:
- Return ONLY a single SQLite SELECT query. No markdown, no backticks, no explanation.
- Use exact table and column names from the schema.
- Use LEFT JOIN when joining deals with deal_scores so unscored deals are included.
- If the question cannot be answered from the schema, return: SELECT 'UNSUPPORTED' AS status;

Question: {question}
"""
    sql_resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=sql_prompt,
    )
    raw_sql = (sql_resp.text or "").strip().strip("`")
    if raw_sql.lower().startswith("sql"):
        raw_sql = raw_sql[3:].strip()

    ensure_seeded(db_path)
    query_result = run_readonly_query(db_path, raw_sql)

    if not query_result["rows"]:
        return {
            "answer": "No matching records were found in the pipeline.",
            "sql": query_result["sql"],
            "rows": [],
        }

    answer_prompt = f"""
Answer the user's question using ONLY the SQL rows below. Do not invent numbers.
Question: {question}
SQL Executed: {query_result["sql"]}
Rows: {query_result["rows"]}
"""
    ans_resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=answer_prompt,
    )

    return {
        "answer": (ans_resp.text or "").strip(),
        "sql": query_result["sql"],
        "rows": query_result["rows"],
    }
