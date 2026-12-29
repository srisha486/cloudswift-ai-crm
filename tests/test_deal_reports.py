import sqlite3
from contextlib import closing
from copilot.deal_reports import deal_report, OPEN, TOP
from database import initialize_database
from review_deal_status import review


def test_pipeline_reports(tmp_path):
    db = tmp_path / "demo.db"
    initialize_database(db)
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("INSERT INTO clients(client_id) VALUES ('C')")
        con.executemany("INSERT INTO deals(deal_id,client_id) VALUES (?,'C')",
                        [(str(i),) for i in range(19)])
    for q in (OPEN,TOP):
        row = deal_report(q,db)["rows"][0]
        assert (row["total_deals"], row["unclassified_count"], row["open_count"]) == (19,19,0)
    review(db,["0"],tmp_path / "backups")
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("UPDATE deals SET status='WON' WHERE deal_id='1'")
        con.execute("UPDATE deals SET status='LOST' WHERE deal_id='2'")
        con.execute("UPDATE deals SET stage='Closed Won' WHERE deal_id='3'")
    for closed in ('1','2','3'):
        try:
            review(db, ['4',closed],tmp_path / "backups")
        except ValueError:
            pass
        else:
            raise AssertionError("Unreviewable deal updated")
    rows = deal_report(OPEN,db)["rows"]
    assert len(rows)==1 and rows[0]["deal_id"]=="0" and rows[0]["lead_score"] is None
    assert deal_report("Other question",db) is None
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("UPDATE deals SET status='OPEN',current_budget_inr=350000 WHERE deal_id='5'")
        con.execute("INSERT INTO conversations(conversation_id,channel,raw_text,fingerprint,client_id,state) VALUES ('X','Email','Test','fp','C','LINKED')")
        con.execute("INSERT INTO conversation_deals VALUES ('X','5','C')")
        con.execute("INSERT INTO deal_scores VALUES ('5','X',65,'Warm','Low','demo','{}','{}','2026-12-29')")
    assert deal_report(TOP,db)["rows"][0]["deal_id"]=="5"
    assert deal_report(OPEN,db)["rows"][0]["lead_score"]==65
