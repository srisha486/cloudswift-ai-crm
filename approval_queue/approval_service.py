import sqlite3
from datetime import datetime

DB_PATH = "approval_queue/demo_approvals.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS approval_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deal_name TEXT NOT NULL,
            recipient TEXT NOT NULL,
            channel TEXT DEFAULT 'Email',
            draft_message TEXT NOT NULL,
            deal_score INTEGER DEFAULT 70,
            risk_status TEXT DEFAULT 'Medium',
            status TEXT DEFAULT 'Pending',
            reviewed_by TEXT DEFAULT '',
            reviewer_note TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def add_draft(
    deal_name,
    recipient,
    draft_message,
    channel="Email",
    deal_score=70,
    risk_status="Medium",
):
    conn = get_connection()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn.execute(
        """
        INSERT INTO approval_queue
            (deal_name, recipient, channel, draft_message, deal_score, risk_status, status, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?)
        """,
        (deal_name, recipient, channel, draft_message, deal_score, risk_status, now),
    )
    conn.commit()
    conn.close()


def get_all_drafts():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM approval_queue ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_status(draft_id, new_status, edited_message=None, reviewed_by="", reviewer_note=""):
    conn = get_connection()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    if edited_message is not None:
        conn.execute(
            """
            UPDATE approval_queue
            SET draft_message = ?, status = ?, reviewed_by = ?, reviewer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (edited_message, new_status, reviewed_by, reviewer_note, now, draft_id),
        )
    else:
        conn.execute(
            """
            UPDATE approval_queue
            SET status = ?, reviewed_by = ?, reviewer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_status, reviewed_by, reviewer_note, now, draft_id),
        )
    conn.commit()
    conn.close()


def seed_demo_data():
    init_db()
    if len(get_all_drafts()) == 0:
        add_draft(
            "Website Development Project",
            "Narmada MedTech",
            "Hi team, just checking in on the website proposal we shared. Happy to hop on a quick call this week!",
            "Email",
            deal_score=85,
            risk_status="Medium",
        )
        add_draft(
            "Fleet Tracking Portal",
            "Vindhya Logistics",
            "Hello! Following up on the fleet tracking demo. Do you have any questions about the pricing?",
            "WhatsApp",
            deal_score=74,
            risk_status="Medium",
        )
        add_draft(
            "Payment Gateway CRM Sync",
            "Kaveri FinTech Pvt Ltd",
            "Hi team, checking in on the payment gateway sync proposal. Let us know if you need any technical details!",
            "Email",
            deal_score=88,
            risk_status="Low",
        )


if __name__ == "__main__":
    seed_demo_data()
    print("Done! Updated Approval Queue demo database is ready.")