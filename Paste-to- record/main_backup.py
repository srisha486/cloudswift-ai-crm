import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from uuid import uuid4
from database import check_duplicate, clean, fingerprint, get_connection, phone_key
from extraction import extract, read_sample

def task_dates(row, tasks):
    start = datetime.fromisoformat(row.conversation_datetime).date()
    offsets = {"tomorrow": 1, "after three days": 3, "in two weeks": 14,
               "in 2 weeks": 14, "next monday": 7 - start.weekday()}
    for task in tasks:
        phrase = clean(task["due_phrase"]).rstrip(".")
        if phrase in offsets:
            task["due_date"] = (start + timedelta(days=offsets[phrase])).isoformat()
            task["date_confidence"] = "RELATIVE_RESOLVED"
        elif task["due_date"]:
            task["date_confidence"] = "EXPLICIT"
        else:
            task["date_confidence"] = "AMBIGUOUS" if phrase else "MISSING"

def match(db, row, data):
    action, cid, ids = check_duplicate(db, row, data["contact"])
    result = {"action": action, "client_id": cid, "candidate_ids": ids}
    if action == "AUTO_LINK":
        options = db.execute("""SELECT deal_id,title FROM deals
            WHERE client_id=? AND (status IS NULL OR status='OPEN')""", (cid,)).fetchall()
        if len(options) != 1:
            result["review_reason"] = "Choose the correct existing deal before saving."
        else:
            did, title = options[0]
            deals = data["deals"]
            if deals and (len(deals) != 1 or not title or
                          clean(deals[0]["description"]) != clean(title) or
                          deals[0]["budget_phrase"] or deals[0]["deadline_phrase"]):
                result["review_reason"] = "Review the new deal or changed terms before saving."
            else:
                result["proposed_deal"] = {"deal_id": did, "title": title}
    return result

def preview(row):
    with closing(get_connection()) as db:
        old = db.execute("SELECT conversation_id,client_id FROM conversations WHERE fingerprint=?",
                         (fingerprint(row),)).fetchone()
        if old:
            return {"action": "SKIP_DUPLICATE_INTERACTION",
                    "original_conversation_id": old[0], "client_id": old[1]}
        data = extract(row)
        task_dates(row, data["tasks"])
        data["matching"] = match(db, row, data)
        return data

def can_save(matching):
    return matching["action"] == "CREATE_NEW_CLIENT" or (
        matching["action"] == "AUTO_LINK" and "proposed_deal" in matching
    )

def save_reviewed(row, data):
    contact, matching = data["contact"], data["matching"]
    conv = row.conversation_id
    if not can_save(matching) or conv != data["conversation_id"]:
        raise ValueError("Review the client and deal before saving.")
    with closing(get_connection()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = match(db, row, data)
        if current != matching:
            return f"{current['action']}. Matching changed. Nothing saved. Run the preview again."
        existing = matching.get("proposed_deal")
        if existing:
            cid = matching["client_id"]
        else:
            cid = "CLT-" + uuid4().hex
            db.execute("INSERT INTO clients(client_id,full_name,company_name,job_title) VALUES(?,?,?,?)",
                       (cid, contact["full_name"], contact["company_name"], contact["job_title"]))
            for kind, raw, normalize in [("PHONE", contact["phone_raw"], phone_key),
                                         ("EMAIL", contact["email_raw"], clean)]:
                if raw:
                    db.execute("""INSERT INTO client_identifiers
                        (client_id,kind,normalized_value,raw_value) VALUES(?,?,?,?)""",
                        (cid, kind, normalize(raw), raw))
        db.execute("""INSERT INTO conversations
            (conversation_id,channel,conversation_datetime,raw_text,fingerprint,client_id,state)
            VALUES(?,?,?,?,?,?,'LINKED')""",
            (conv, row.channel, row.conversation_datetime, row.text, fingerprint(row), cid))

        def evidence(field, value, quote, deal=None, task=None):
            if quote:
                db.execute("""INSERT INTO extraction_evidence
                    (conversation_id,client_id,deal_id,task_id,field_name,extracted_value,supporting_text)
                    VALUES(?,?,?,?,?,?,?)""", (conv, cid, deal, task, field, value, quote))

        for field, value in contact.items():
            evidence(field, value, value)
        deals = {}
        if existing:
            db.execute("INSERT INTO conversation_deals(conversation_id,deal_id,client_id) VALUES(?,?,?)",
                       (conv, existing["deal_id"], cid))
        for d in data["deals"]:
            budget = d["budget_inr"]
            if existing:
                did = existing["deal_id"]
            else:
                did = "DEAL-" + uuid4().hex
                db.execute("""INSERT INTO deals
                    (deal_id,client_id,title,original_budget_inr,current_budget_inr,budget_status,deadline)
                    VALUES(?,?,?,?,?,?,?)""",
                    (did, cid, d["description"], budget, budget, d["budget_certainty"], d["deadline"]))
                db.execute("INSERT INTO conversation_deals(conversation_id,deal_id,client_id) VALUES(?,?,?)",
                           (conv, did, cid))
            deals[d["deal_number"]] = did
            evidence("description", d["description"], d["description"], did)
            evidence("budget_inr", budget, d["budget_evidence"], did)
            evidence("deadline", d["deadline"], d["deadline_phrase"], did)
            for field in ("requirements", "objections", "competitors"):
                for quote in d[field]:
                    evidence(field, quote, quote, did)
        for t in data["tasks"]:
            did = existing["deal_id"] if existing else deals.get(t["deal_number"])
            if deals and not did:
                raise ValueError("A task has no clear deal. Nothing saved.")
            tid = "TASK-" + uuid4().hex
            source, due = t["source_text"], t["due_date"]
            confidence = t["date_confidence"]
            db.execute("""INSERT INTO tasks
                (task_id,conversation_id,client_id,deal_id,description,owner,source_text,due_date,date_confidence)
                VALUES(?,?,?,?,?,?,?,?,?)""", (tid, conv, cid, did, source, t["owner"], source, due, confidence))
            evidence("task", source, source, task=tid)
            evidence("due_date", due, t["due_phrase"], task=tid)
    summary = "Linked existing deal" if existing else f"New deals: {len(deals)}"
    return f"Saved {conv} for {cid}. {summary}. Tasks: {len(data['tasks'])}."

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("conversation_id", nargs="?", default="CONV-001")
    parser.add_argument("--save", action="store_true", help="Review and confirm this conversation")
    args = parser.parse_args()
    row = read_sample(args.conversation_id)
    data = preview(row)
    print(json.dumps(data, indent=2, ensure_ascii=False))
    if "matching" not in data:
        print("Already recorded. Nothing saved.")
    elif not args.save:
        print("Preview only. No records were saved.")
    elif not can_save(data["matching"]):
        print("Manual review required. Nothing saved.")
    elif input("Save this exact preview to SQLite? [y/N] ").strip().lower() == "y":
        print(save_reviewed(row, data))
    else:
        print("Cancelled. Nothing saved.")

if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Cancelled.") from None
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped: {error}") from None