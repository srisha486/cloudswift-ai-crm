"""Run from the combined CRM root. Read-only. Checks the three Aditi test saves only."""
import sqlite3, json
from pathlib import Path
from contextlib import closing

client = "CLT-146795b70a444d3fab3b9a61005f5e1e"
deal = "DEAL-08bc549cd64e42d5a3ab14d6358e47b3"
ids = ("CONV-5c7a27a5dd7a4c328b93a16f3fc20188","CONV-d39fd0aff1bf4e3292338ba75e5bc04c","CONV-05c434bab3734a628ceac4ac207abafc")
path = Path("data/cloudswift.db").resolve()
print("Reading",path)
if not path.is_file():
    raise SystemExit("Missing data/cloudswift.db. Run from the CRM root. No database created.")
def check(ok, label):
    print("PASS" if ok else "CHECK",label)
    if not ok:
        raise SystemExit("Check this database copy and its seed records before testing the other modules.")
try:
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        def rows(sql,*args):
            return db.execute(sql,args).fetchall()
        check(rows("PRAGMA quick_check")==[("ok",)] and not rows("PRAGMA foreign_key_check"),"SQLite integrity and foreign keys")
        record=rows("SELECT c.full_name,d.current_budget_inr FROM clients c JOIN deals d USING(client_id) WHERE c.client_id=? AND d.deal_id=?",client,deal)
        check(len(record)==1 and record[0][0]=="Aditi Rao","Aditi Rao and linked CRM deal")
        print("Copilot comparison: count this deal once. Current budget INR",record[0][1])
        seen=set()
        for i,cid in enumerate(ids,1):
            link=rows("SELECT channel,reviewed_by,review_reason FROM conversations JOIN conversation_deals USING(conversation_id,client_id) WHERE conversation_id=? AND client_id=? AND deal_id=? AND state='LINKED'",cid,client,deal)
            check(len(link)==1,"Conversation "+str(i)+" linked to same client and deal")
            tasks=rows("SELECT task_id,due_date FROM tasks WHERE conversation_id=? AND client_id=? AND deal_id=?",cid,client,deal)
            check(len(tasks)==1 and tasks[0][0] not in seen,"One distinct follow-up")
            tid,due=tasks[0]
            seen.add(tid)
            events=rows("SELECT version,details FROM paste_changes WHERE action='SAVED' AND conversation_id=? AND client_id=?",cid,client)
            check(len(events)==1,"One save event")
            v,raw=events[0]
            info=json.loads(raw)
            check(info.get("deal_ids")==[deal] and info.get("task_ids")==[tid],"Feed IDs match SQLite")
            print("Event",v,link[0][0],"due",due,tid)
            if i==3:
                channel,reviewer,reason=link[0]
                check(channel=="Call Notes" and reviewer=="kirthana" and json.loads(reason or "{}").get("action")=="CONFIRM_DUPLICATE","Manual review audit")
                check(due=="2027-01-12","Call Notes demo link deadline")
        if rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deal_scores'"):
            print("Score snapshot (may be stale):",rows("SELECT lead_score,lead_tier,risk_level,conversation_id FROM deal_scores WHERE deal_id=?",deal) or "No score yet")
        print("Paste checks complete. Separately verify the four team screens.")
except (sqlite3.Error,ValueError,TypeError,AttributeError) as exc:
    raise SystemExit("CHECK database schema or records: "+str(exc))
