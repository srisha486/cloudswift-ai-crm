import os
from dotenv import load_dotenv
from google import genai
from gemini_service import generate, http_options
from database import DB_PATH
from copilot.secure_query import run_readonly_query, format_rows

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
    scored_at TEXT
)

Relationships:
- Join deals to clients using: deals.client_id = clients.client_id
- Join deals to deal_scores using: LEFT JOIN deal_scores ON deals.deal_id = deal_scores.deal_id
  (Use LEFT JOIN so newly saved deals without a score yet still appear.)
"""


def ask_pipeline_copilot(question: str, db_path: str = DEFAULT_DB_PATH) -> dict:
    from copilot.deal_reports import deal_report
    report = deal_report(question, db_path)
    if report is not None:
        return report

    key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("Gemini API key is not configured.")

    sql_prompt = f"""
You are a SQLite query generator for a CRM pipeline.
Schema:
{SCHEMA_TEXT}

Rules:
- Return ONLY a single SQLite SELECT query. No markdown, no backticks, no explanation.
- NULL status means unclassified. Never infer OPEN from a missing value.
- For open deals require status='OPEN' and exclude closed stages, including Closed Won and Closed Lost.
- For all deals include every status, including NULL. Do not silently filter by stage.
- Use exact table and column names from the schema.
- Use SQL aggregates for numerical questions. Do not invent answer values.
- For lists, return no more than 100 rows using an appropriate LIMIT.
- Use LEFT JOIN when joining deals with deal_scores so unscored deals are included.
- If the question cannot be answered from the schema, return: SELECT 'UNSUPPORTED' AS status;

Question: {question}
"""
    with genai.Client(http_options=http_options(), api_key=key) as client:
        sql_resp = generate(client, shared=True, contents=sql_prompt)
    raw_sql = (sql_resp.text or "").strip().strip("`")
    if raw_sql.lower().startswith("sql"):
        raw_sql = raw_sql[3:].strip()

    query_result = run_readonly_query(db_path, raw_sql)
    return {"answer": format_rows(query_result["rows"]), **query_result}
