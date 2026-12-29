"""Common reports use fixed SQL, subject to the same read-only guard."""
from copilot.secure_query import run_readonly_query, format_rows

OPEN = "show me all open deals and their lead scores"
TOP = "how many deals are currently in the pipeline? show the highest-value deals"
ACTIVE = """(status = 'OPEN' AND
    lower(trim(coalesce(stage,''))) NOT IN ('closed won','closed lost','won','lost','closed'))"""


def deal_report(question, db_path):
    intent = " ".join(question.casefold().split()).rstrip("?.!")
    if intent not in (OPEN, TOP):
        return None
    fields = "d.deal_id, d.title, c.company_name"
    if intent == OPEN:
        fields += ", s.lead_score"
    fields += ", d.current_budget_inr"
    join = "LEFT JOIN deal_scores s ON d.deal_id=s.deal_id" if intent == OPEN else ""
    order = "s.lead_score DESC" if intent == OPEN else "d.current_budget_inr DESC"
    # Always keep a summary row, even if there are no qualifying details.
    sql = f"""SELECT details.*, totals.* FROM
      (SELECT count(deal_id) AS total_deals,
              count(CASE WHEN {ACTIVE} THEN 1 END) AS open_count,
              count(CASE WHEN status IS NULL THEN 1 END) AS unclassified_count
       FROM deals) totals
      LEFT JOIN (
        SELECT {fields} FROM deals d
        LEFT JOIN clients c ON c.client_id=d.client_id
        {join}
        WHERE {ACTIVE}
        ORDER BY {order}, d.deal_id LIMIT {100 if intent == OPEN else 5}
      ) details ON 1=1
      ORDER BY details.{'lead_score' if intent == OPEN else 'current_budget_inr'} DESC,
               details.deal_id"""
    result = run_readonly_query(db_path, sql)
    first = result["rows"][0]
    answer = (f"{first['total_deals']} total deals. {first['open_count']} confirmed open. "
              f"{first['unclassified_count']} missing status, excluded from open results.")
    if first["open_count"]:
        rows = [{k:v for k,v in row.items() if k not in
                 ('total_deals','open_count','unclassified_count')} for row in result['rows']]
        label = "Open deals by lead score" if intent == OPEN else "Open deals by current budget (INR)"
        answer += f"\n\n{label}, showing {len(rows)} of {first['open_count']}.\n\n" + format_rows(rows)
    return {"answer":answer, **result}
