import sqlite3
from contextlib import closing
from pathlib import Path
from copilot.sql_guard import run_readonly_query
from database import DB_PATH


def table_exists(table_name: str, db_path: str | Path = DB_PATH) -> bool:
    path = str(db_path)
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None


def load_deals_summary(limit: int = 50, db_path: str | Path = DB_PATH) -> dict:
    if table_exists("deal_scores", db_path):
        sql = (
            "SELECT d.deal_id, d.title, d.stage, d.status, d.current_budget_inr, "
            "c.full_name AS client_name, c.company_name, "
            "s.lead_score, s.lead_tier, s.risk_level "
            "FROM deals d "
            "LEFT JOIN clients c ON d.client_id = c.client_id "
            "LEFT JOIN deal_scores s ON d.deal_id = s.deal_id "
            f"LIMIT {int(limit)}"
        )
    else:
        sql = (
            "SELECT d.deal_id, d.title, d.stage, d.status, d.current_budget_inr, "
            "c.full_name AS client_name, c.company_name, "
            "NULL AS lead_score, NULL AS lead_tier, NULL AS risk_level "
            "FROM deals d "
            "LEFT JOIN clients c ON d.client_id = c.client_id "
            f"LIMIT {int(limit)}"
        )
    return run_readonly_query(str(db_path), sql)