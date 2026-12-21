import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from copilot.sql_guard import run_readonly_query

load_dotenv()

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent / "demo_pipeline.db")

SCHEMA_TEXT = """
Table deals(
    id INTEGER,
    deal_name TEXT,
    stage TEXT,
    amount REAL,
    lead_score INTEGER,
    risk_flag TEXT,
    owner TEXT,
    days_since_activity INTEGER
)
"""


def ask_pipeline_copilot(question: str, db_path: str = DEFAULT_DB_PATH) -> dict:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    sql_prompt = f"""
You are a SQLite query generator for a CRM pipeline.
Schema:
{SCHEMA_TEXT}

Rules:
- Return ONLY a single SQLite SELECT query. No markdown, no backticks, no explanation.
- Use exact column names from the schema.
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