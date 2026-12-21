import re
import sqlite3
from typing import Any

FORBIDDEN_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|REPLACE|TRUNCATE|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


def validate_select_sql(sql: str, default_limit: int = 50) -> str:
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        raise ValueError("Empty SQL query.")

    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only read-only SELECT/WITH queries are allowed.")

    if FORBIDDEN_PATTERN.search(cleaned):
        raise ValueError("Forbidden SQL keyword detected.")

    if not re.search(r"\bLIMIT\b", cleaned, re.IGNORECASE):
        cleaned = f"{cleaned} LIMIT {default_limit}"

    return cleaned


def run_readonly_query(db_path: str, sql: str) -> dict[str, Any]:
    safe_sql = validate_select_sql(sql)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.execute(safe_sql)
        rows = [dict(row) for row in cursor.fetchall()]
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        return {"sql": safe_sql, "columns": columns, "rows": rows}
    finally:
        conn.close()