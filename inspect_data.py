
from data_bridge import _connect

c = _connect()

tables = ["deals", "crm_records"]

for table in tables:
    print("\n" + "=" * 60)
    print(f"TABLE: {table}")
    print("=" * 60)

    count = c.execute(
        f"SELECT COUNT(*) FROM {table}"
    ).fetchone()[0]

    print("Total records:", count)

    if table == "deals":
        query = """
            SELECT deal_id, client_id, title, stage, status,
                   original_budget_inr, current_budget_inr,
                   budget_status, deadline
            FROM deals
            LIMIT 10
        """
    else:
        query = """
            SELECT record_id, deal_name, company, stage, value,
                   sentiment, budget_status, urgent, delayed,
                   competitor, budget_objection, missed_followup,
                   approval_status
            FROM crm_records
            LIMIT 10
        """

    rows = c.execute(query).fetchall()

    for row in rows:
        print(dict(row) if hasattr(row, "keys") else row)

    print("\nDistinct field values:")

    fields = (
        ["stage", "status", "budget_status"]
        if table == "deals"
        else ["stage", "sentiment", "budget_status", "approval_status"]
    )

    for field in fields:
        values = c.execute(
            f"SELECT DISTINCT {field} FROM {table}"
        ).fetchall()

        print(field, ":", [r[0] for r in values])

c.close()
