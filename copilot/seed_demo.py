import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "demo_pipeline.db"

SCHEMA = """
DROP TABLE IF EXISTS deals;
CREATE TABLE deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deal_name TEXT NOT NULL,
    stage TEXT NOT NULL,
    amount REAL NOT NULL,
    lead_score INTEGER NOT NULL,
    risk_flag TEXT NOT NULL,
    owner TEXT NOT NULL,
    days_since_activity INTEGER NOT NULL
);

INSERT INTO deals (deal_name, stage, amount, lead_score, risk_flag, owner, days_since_activity) VALUES
    ('Northstar Logistics', 'Proposal', 45000, 82, 'Low', 'Aarav', 2),
    ('Harbor Freight Co', 'Negotiation', 90000, 64, 'High', 'Meera', 11),
    ('BluePeak Retail', 'Discovery', 25000, 75, 'Medium', 'Aarav', 6),
    ('Kaveri Cold Chain', 'Closed Won', 120000, 91, 'Low', 'Rohan', 1),
    ('Apex Warehousing', 'Proposal', 60000, 52, 'High', 'Meera', 14);
"""

def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    print(f"Seeded {DB_PATH}")

if __name__ == "__main__":
    init_db()