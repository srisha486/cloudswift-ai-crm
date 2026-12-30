"""Read-only audit. Run locally, keep record IDs private. No customer text output."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from src.score_risk_data import has_vendor_comparison

def audit(path, detail=False):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        missing = list(db.execute("SELECT deal_id FROM deals WHERE status IS NULL ORDER BY deal_id"))
        ambiguous = list(db.execute("""
          SELECT task_id FROM tasks WHERE status='OPEN' AND
          (due_date IS NULL OR owner IS NULL OR deal_id IS NULL) ORDER BY task_id"""))
        vendors = [r[0] for r in db.execute("""
          SELECT DISTINCT d.deal_id,c.raw_text FROM deals d JOIN conversation_deals l
          ON l.deal_id=d.deal_id JOIN conversations c ON c.conversation_id=l.conversation_id
          WHERE c.state='LINKED' AND NOT EXISTS (SELECT 1 FROM extraction_evidence e
            WHERE e.deal_id=d.deal_id AND e.field_name='competitors')""")
          if has_vendor_comparison(r[1])]
        result = {"Unclassified deals":len(missing),"Open tasks missing date, actor or link":len(ambiguous),
                  "Vendor comparison without structured competitor evidence":len(set(vendors))}
        if detail:
            for label,rows in [('Unclassified deal',missing),('Check task',ambiguous)]:
                for row in rows:
                    print(label,repr(row[0]))
            for key in sorted(set(vendors)):
                print('Check competing vendors for deal',repr(key))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='approval_queue'").fetchone():
            drafts = list(db.execute("""
              SELECT q.id, MIN(t.due_date) FROM approval_queue q LEFT JOIN tasks t
              ON t.conversation_id=q.conversation_id AND t.deal_id=q.deal_id
              AND t.owner='SALESPERSON' AND t.status='OPEN'
              WHERE q.status='Pending' AND trim(coalesce(q.due_date,''))=''
              GROUP BY q.id ORDER BY q.id"""))
            result["Pending drafts missing due dates"]=len(drafts)
            result["Of these, with a dated open sales task"]=sum(bool(r[1]) for r in drafts)
            if detail:
                for key,due in drafts:
                    print("Draft",key,"earliest linked sales date",repr(due) if due else "requires review")
        else:
            result["Draft check"]="unavailable (no approval_queue table)"
        return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--details",action="store_true",help="Show private local IDs for manual review")
    parser.add_argument("--db",type=Path,default=Path(__file__).resolve().parent/"data"/"cloudswift.db")
    args=parser.parse_args()
    for name,value in audit(args.db,args.details).items():
        print(name, "=", value)
