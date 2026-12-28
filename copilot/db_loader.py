import sqlite3
from contextlib import closing
from pathlib import Path
from copilot.sql_guard import run_readonly_query
from database import DB_PATH


def ensure_seeded(db_path: str | Path = DB_PATH) -> None:
    """Create the database folder/tables and insert sample records if empty."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(db_path))) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS clients (
            client_id TEXT PRIMARY KEY,
            full_name TEXT,
            company_name TEXT,
            job_title TEXT,
            city TEXT,
            industry TEXT,
            assigned_salesperson_id TEXT
        );

        CREATE TABLE IF NOT EXISTS deals (
            deal_id TEXT PRIMARY KEY,
            client_id TEXT,
            title TEXT,
            stage TEXT,
            status TEXT,
            original_budget_inr INTEGER,
            current_budget_inr INTEGER,
            budget_status TEXT,
            deadline TEXT
        );

        CREATE TABLE IF NOT EXISTS deal_scores (
            deal_id TEXT PRIMARY KEY,
            conversation_id TEXT,
            lead_score INTEGER,
            lead_tier TEXT,
            risk_level TEXT,
            explanation TEXT,
            inputs_json TEXT,
            result_json TEXT,
            scored_at TEXT
        );
        """)

        deal_count = conn.execute("SELECT COUNT(*) FROM deals").fetchone()[0]
        if deal_count == 0:
            conn.executescript("""
            INSERT OR REPLACE INTO clients VALUES
                ("C001", "Aarav Mehta", "Brightwave Logistics", "VP Operations", "Bengaluru", "Logistics", "SP_ROHAN"),
                ("C002", "Meera Nair", "Kaveri Cold Chain", "Procurement Head", "Chennai", "Supply Chain", "SP_ANANYA"),
                ("C003", "Vikram Rao", "Apex Warehousing", "Director", "Hyderabad", "Warehousing", "SP_ROHAN");

            INSERT OR REPLACE INTO deals VALUES
                ("D001", "C001", "Warehouse Automation CRM", "Proposal", "OPEN", 500000, 500000, "CONFIRMED", "2027-01-15"),
                ("D002", "C002", "Fleet Tracking Suite", "Negotiation", "OPEN", 900000, 850000, "TENTATIVE", "2027-01-10"),
                ("D003", "C003", "Inventory Analytics Hub", "Discovery", "OPEN", 350000, 350000, "CONFIRMED", "2027-02-01");

            INSERT OR REPLACE INTO deal_scores VALUES
                ("D001", "CONV001", 84, "Hot", "Low", "Strong budget confirmation and active engagement", "{}", "{}", "2026-12-28T10:00:00Z"),
                ("D002", "CONV002", 58, "Warm", "High", "Budget revised downward and delayed response", "{}", "{}", "2026-12-28T10:30:00Z"),
                ("D003", "CONV003", 71, "Warm", "Medium", "Early discovery stage with clear timeline", "{}", "{}", "2026-12-28T11:00:00Z");
            """)
        conn.commit()


def table_exists(table_name: str, db_path: str | Path = DB_PATH) -> bool:
    ensure_seeded(db_path)
    path = str(db_path)
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None


def load_deals_summary(limit: int = 50, db_path: str | Path = DB_PATH) -> dict:
    ensure_seeded(db_path)
    sql = (
        "SELECT d.deal_id, d.title, d.stage, d.status, d.current_budget_inr, "
        "c.full_name AS client_name, c.company_name, "
        "s.lead_score, s.lead_tier, s.risk_level "
        "FROM deals d "
        "LEFT JOIN clients c ON d.client_id = c.client_id "
        "LEFT JOIN deal_scores s ON d.deal_id = s.deal_id "
        f"LIMIT {int(limit)}"
    )
    return run_readonly_query(str(db_path), sql)
