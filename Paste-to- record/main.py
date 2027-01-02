import crm_pg
import argparse
import json
import re
import sqlite3
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from database import check_duplicate, clean, fingerprint, get_connection, phone_key
from extraction import extract, read_sample

def task_dates(row, tasks):
    if row.channel == "Call Notes":
        for line in row.text.splitlines():
            quote = line.lstrip(" -*\t").rstrip()
            if not re.fullmatch(r"Client will (?:revert|confirm)\b.+; no date given\.?", quote, re.I):
                continue
            found = [t for t in tasks if t["source_text"] in quote or quote in t["source_text"]]
            if len(found) > 1:
                raise ValueError("Repeated commitment. Check the call notes.")
            task = found[0] if found else {"deal_number": None}
            if not found:
                tasks.append(task)
            task.update(source_text=quote, owner="CLIENT", due_phrase=None, due_date=None)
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

def deal_option(db, cid, deals, manual=False):
    options = db.execute("""SELECT deal_id,title FROM deals
        WHERE client_id=? AND (status IS NULL OR status='OPEN')""", (cid,)).fetchall()
    if not options and not deals and manual:
        return {"client_only": True}
    if len(options) != 1:
        return {"review_reason": "No single eligible deal. Check the deal separately."}
    did, title = options[0]
    if (not manual and len(deals) == 1 and title
            and clean(deals[0]["description"])
            and clean(deals[0]["description"]) != clean(title)
            and not deals[0]["budget_phrase"] and not deals[0]["deadline_phrase"]):
        return {
            "review_reason": "Confirm whether this is the existing deal.",
            "deal_to_review": {"deal_id": did, "title": title},
        }
    if deals and (len(deals) != 1 or not title or
                  clean(deals[0]["description"]) != clean(title) or
                  deals[0]["budget_phrase"] or deals[0]["deadline_phrase"]):
        return {"review_reason": "Check the new deal or changed terms separately."}
    return {"proposed_deal": {"deal_id": did, "title": title}}

def separate_allowed(db, row, contact):
    if not clean(contact.get("full_name")):
        return False
    email = clean(contact.get("email_raw"))
    phone = phone_key(contact.get("phone_raw"))
    if not (email or phone) or db.execute("""SELECT 1 FROM client_identifiers
        WHERE (kind='EMAIL' AND normalized_value=?) OR (kind='PHONE' AND normalized_value=?)""",
        (email, phone)).fetchone():
        return False
    if (contact.get("phone_raw") and not phone) or contact.get("other_customer_names"):
        return False
    if email and (not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                  or email.partition("@")[0] in {"info","sales","support","office","admin"}):
        return False
    return not re.search(r"(?im)^Contact:[^,\n]+(?: and | & )", row.text)

def match(db, row, data):
    action, cid, ids = check_duplicate(db, row, data["contact"])
    result = {"action": action, "client_id": cid, "candidate_ids": ids}
    if action == "AUTO_LINK":
        result.update(deal_option(db, cid, data["deals"]))
    if ids and action in ("MANUAL_REVIEW", "CREATE_NEW_CLIENT"):
        result["candidates"] = []
        for key in ids:
            person = db.execute("SELECT client_id,full_name,company_name FROM clients WHERE client_id=?",
                                (key,)).fetchone()
            identifiers = [r[0] for r in db.execute("""SELECT raw_value FROM client_identifiers
                WHERE client_id=? AND kind IN ('PHONE','EMAIL') AND is_current=1 ORDER BY kind,raw_value""", (key,))]
            result["candidates"].append({**dict(person), "contacts": identifiers,
                                         **deal_option(db, key, data["deals"], manual=True)})
        result["allow_separate"] = separate_allowed(db, row, data["contact"])
    return result


def classify_demo_activity(data):
    import re

    if len(data["deals"]) != 1:
        return
    deal = data["deals"][0]
    quotes = [q for q in [deal["description"], *deal["requirements"]] if q]
    demo = r"(?:a |the )?(?:product )?demo(?:nstration)?[.]?"
    if not quotes or not all(re.fullmatch(demo, q.strip(), re.I) for q in quotes):
        return
    if any(deal.get(k) for k in ("budget_phrase", "deadline_phrase", "objections", "competitors")):
        return
    if not any(re.search(r"\bdemo(?:nstration)?\b", t["source_text"], re.I) for t in data["tasks"]):
        return

    data["activities"] = list(dict.fromkeys(quotes))
    data["deals"] = []
    for task in data["tasks"]:
        task["deal_number"] = None


def recover_sales_followup(row, data):
    """Suggest one unambiguous dated promise in a WhatsApp preview."""
    from datetime import datetime
    import re

    if row.channel != "WhatsApp" or data["tasks"] or len(data["deals"]) != 1:
        return
    lines = [line.strip() for line in row.text.splitlines() if line.strip()]
    if not lines or sum(line.casefold().startswith("cloudswift:") for line in lines) != 1:
        return
    match = re.fullmatch(
        r"CloudSwift:\s*(?P<quote>(?:I|We)(?: will|['’]ll) "
        r"(?:send|share|email) (?:you )?(?:the |a |our )?"
        r"(?:(?:detailed|updated|revised|final|product) )?"
        r"(?:proposal|quote|quotation|demo link|brochure|pricing sheet) "
        r"by (?P<due>[0-9]{1,2} [A-Za-z]{3,9} [0-9]{4})[.!]?)",
        lines[-1], re.IGNORECASE,
    )
    if not match:
        return
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            due = datetime.strptime(match["due"], fmt).date().isoformat()
            break
        except ValueError:
            continue
    else:
        return
    data["tasks"].append({
        "source_text": match["quote"],
        "owner": "SALESPERSON",
        "due_phrase": match["due"],
        "due_date": due,
        "deal_number": 1,
    })
    data["review_required"] = True


def preview(row):
    with closing(get_connection()) as db:
        old = db.execute("SELECT conversation_id,client_id FROM conversations WHERE fingerprint=?",
                         (fingerprint(row),)).fetchone()
        if old:
            return {"action": "SKIP_DUPLICATE_INTERACTION",
                    "original_conversation_id": old[0], "client_id": old[1]}
        data = extract(row)
        recover_sales_followup(row, data)
        classify_demo_activity(data)
        task_dates(row, data["tasks"])
        data["matching"] = match(db, row, data)
        return data

def can_save(matching):
    return (matching["action"] == "CREATE_NEW_CLIENT" and not matching["candidate_ids"]) or (
        matching["action"] == "AUTO_LINK" and "proposed_deal" in matching
    )

def review(matching):
    people = matching["candidates"]
    print("Choose only a verified match. Enter cancels.")
    for n, person in enumerate(people, 1):
        print(n, person["full_name"], "|", person["company_name"], "|", person["client_id"])
    if matching["allow_separate"]:
        print("NEW  Reject suggestions and create a separate client")
    choice = input("Your choice: ").strip().lower()
    if choice == "new" and matching["allow_separate"]:
        selected = "new"
    elif choice in [str(i) for i in range(1, len(people)+1)]:
        person = people[int(choice)-1]
        if "review_reason" in person:
            print(person["review_reason"])
            return None
        selected = person["client_id"]
    else:
        return None
    reviewer = input("Your name or salesperson ID: ").strip()
    return (selected, reviewer) if reviewer else None

def resolve(matching, decision):
    if not decision:
        if not can_save(matching):
            raise ValueError("Manual review required. Nothing saved.")
        return matching["client_id"], matching.get("proposed_deal"), None, None
    key, reviewer = decision
    people = matching.get("candidates", [])
    if not people or not reviewer.strip():
        raise ValueError("Missing candidates or reviewer.")
    if key == "new" and matching["allow_separate"]:
        cid, deal = None, None
        action = ("REJECT_DUPLICATE_SUGGESTION" if matching["action"] == "MANUAL_REVIEW"
                  else "CREATE_SEPARATE_CLIENT")
    else:
        person = next((p for p in people if p["client_id"] == key), None)
        if not person or "review_reason" in person:
            raise ValueError("Invalid client or unresolved deal. Nothing saved.")
        cid, deal = key, person.get("proposed_deal")
        action = "CONFIRM_DUPLICATE" if len(people) == 1 else "SELECT_EXISTING_CLIENT"
    reason = json.dumps({"action": action, "candidate_ids": matching["candidate_ids"]})
    return cid, deal, reviewer, reason

def sync_deal_to_crm_records(db, row, contact, deal, deal_id):
    """Sync one saved relational deal into the shared CRM table."""

    objections = deal.get("objections") or []
    competitors = deal.get("competitors") or []
    requirements = deal.get("requirements") or []

    budget_keywords = ("budget", "price", "cost", "expensive", "afford")
    budget_objection = any(
        keyword in objection.lower()
        for objection in objections
        for keyword in budget_keywords
    )

    budget_status = deal.get("budget_certainty") or "UNKNOWN"
    value = deal.get("budget_inr") or 0

    deal_name = deal.get("description") or f"Unnamed deal {deal_id[-8:]}"
    company = contact.get("company_name") or "Unknown Client"

    summary_parts = []
    if requirements:
        summary_parts.append("Requirements: " + "; ".join(requirements))
    if objections:
        summary_parts.append("Objections: " + "; ".join(objections))
    if competitors:
        summary_parts.append("Competitors: " + "; ".join(competitors))

    summary = " | ".join(summary_parts) or "No additional deal details extracted."

    recorded_at = (
        row.conversation_datetime
        or datetime.now(timezone.utc).isoformat()
    )

    # Use an existing relational stage if one has been recorded.
    stage_row = db.execute(
        "SELECT stage FROM deals WHERE deal_id = ?",
        (deal_id,)
    ).fetchone()

    stage = (stage_row["stage"] if stage_row else None) or "Discovery"

    record = {
        "record_id": deal_id,
        "deal_name": deal_name,
        "company": company,
        "channel": row.channel,
        "stage": stage,
        "value": value,
        "sentiment": "Neutral",
        "budget_status": budget_status,
        "urgent": 0,
        "delayed": 0,
        "competitor": int(bool(competitors)),
        "budget_objection": int(budget_objection),
        "missed_followup": 0,
        "summary": summary,
        "raw_text": row.text,
        "recorded_at": recorded_at,
        "approval_status": "pending",
        "draft_followup": "",
    }

    if not crm_pg.enabled():
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS crm_records (
                record_id TEXT PRIMARY KEY,
                deal_name TEXT NOT NULL,
                company TEXT NOT NULL,
                channel TEXT DEFAULT 'Call Notes',
                stage TEXT DEFAULT 'Discovery',
                value REAL DEFAULT 0,
                sentiment TEXT DEFAULT 'Neutral',
                budget_status TEXT DEFAULT 'UNKNOWN',
                urgent INTEGER DEFAULT 0,
                delayed INTEGER DEFAULT 0,
                competitor INTEGER DEFAULT 0,
                budget_objection INTEGER DEFAULT 0,
                missed_followup INTEGER DEFAULT 0,
                summary TEXT DEFAULT '',
                raw_text TEXT DEFAULT '',
                recorded_at TEXT NOT NULL,
                approval_status TEXT DEFAULT 'pending',
                draft_followup TEXT DEFAULT '',
                payload_json TEXT NOT NULL
            )
            """
        )

    db.execute(
        """
        INSERT INTO crm_records (
            record_id, deal_name, company, channel, stage, value,
            sentiment, budget_status, urgent, delayed, competitor,
            budget_objection, missed_followup, summary, raw_text,
            recorded_at, approval_status, draft_followup, payload_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(record_id) DO UPDATE SET
            deal_name = excluded.deal_name,
            company = excluded.company,
            channel = excluded.channel,
            stage = excluded.stage,
            value = excluded.value,
            sentiment = excluded.sentiment,
            budget_status = excluded.budget_status,
            urgent = excluded.urgent,
            delayed = excluded.delayed,
            competitor = excluded.competitor,
            budget_objection = excluded.budget_objection,
            missed_followup = excluded.missed_followup,
            summary = excluded.summary,
            raw_text = excluded.raw_text,
            recorded_at = excluded.recorded_at,
            approval_status = CASE
                WHEN crm_records.approval_status != 'pending'
                     AND excluded.approval_status = 'pending'
                THEN crm_records.approval_status
                ELSE excluded.approval_status
            END,
            draft_followup = COALESCE(
                NULLIF(excluded.draft_followup, ''),
                crm_records.draft_followup
            ),
            payload_json = excluded.payload_json
        """,
        (
            record["record_id"],
            record["deal_name"],
            record["company"],
            record["channel"],
            record["stage"],
            record["value"],
            record["sentiment"],
            record["budget_status"],
            record["urgent"],
            record["delayed"],
            record["competitor"],
            record["budget_objection"],
            record["missed_followup"],
            record["summary"],
            record["raw_text"],
            record["recorded_at"],
            record["approval_status"],
            record["draft_followup"],
            json.dumps(record, ensure_ascii=False),
        ),
    )

def save_reviewed(row, data, decision=None, *, deal_id=None, deal_reviewer=None, transaction=None):
    contact, matching = data["contact"], data["matching"]
    conv = row.conversation_id
    if conv != data["conversation_id"]:
        raise ValueError("Conversation changed. Nothing saved.")
    # An API decision already holds the write lock and owns the commit.
    if transaction is not None and not transaction.in_transaction:
        raise RuntimeError("An active transaction is required.")
    own = transaction is None
    with (closing(get_connection()) if own else nullcontext(transaction)) as db, (
        db if own else nullcontext()
    ):
        if own:
            db.execute("BEGIN IMMEDIATE")
        current = match(db, row, data)
        if current != matching:
            return f"{current['action']}. Matching changed. Nothing saved. Run the preview again."
        if deal_id is None:
            cid, existing, reviewer, reason = resolve(current, decision)
        else:
            option = current.get("deal_to_review")
            reviewer = (deal_reviewer or "").strip()
            if (current["action"] != "AUTO_LINK" or decision is not None or not option
                    or deal_id != option["deal_id"] or not reviewer):
                raise ValueError("Invalid deal confirmation. Nothing saved.")
            cid = current["client_id"]
            existing = option
            reason = json.dumps({"action": "CONFIRM_EXISTING_DEAL", "deal_id": deal_id})
        reviewed = datetime.now(timezone.utc).isoformat() if reviewer else None
        client_only = cid is not None and not existing
        if cid is None:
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
            (conversation_id,channel,conversation_datetime,raw_text,fingerprint,client_id,state,review_reason,reviewed_by,reviewed_at)
            VALUES(?,?,?,?,?,?,'LINKED',?,?,?)""",
            (conv, row.channel, row.conversation_datetime, row.text, fingerprint(row), cid, reason, reviewer, reviewed))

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
        for quote in data.get("activities", []):
            evidence("activity", quote, quote, existing["deal_id"] if existing else None)
        for d in data["deals"]:
            budget = d["budget_inr"]
            if existing:
                did = existing["deal_id"]
            else:
                did = "DEAL-" + uuid4().hex
                db.execute("""INSERT INTO deals
                    (deal_id,client_id,title,original_budget_inr,current_budget_inr,budget_status,deadline,stage,status)
                    VALUES(?,?,?,?,?,?,?,'Discovery','OPEN')""",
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
            sync_deal_to_crm_records(db, row, contact, d, did)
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
        from paste_sync import publish_save
        publish_save(db, conv, cid)
    summary = "Linked existing deal" if existing else f"New deals: {len(deals)}"
    if client_only:
        summary = "Linked client without a deal"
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
    else:
        matching = data["matching"]
        decision = None
        if matching.get("candidates"):
            decision = review(matching)
            if not decision:
                print("Cancelled. Nothing saved.")
                return
            cid, deal, _, _ = resolve(matching, decision)
            print("Client:", cid or "Create separate client")
            if deal:
                print("Link to deal:", deal["title"], deal["deal_id"])
            elif cid:
                print("Link to this client without a deal.")
        elif not can_save(matching):
            print("Manual review required. Nothing saved.")
            return
        if input("Save this reviewed preview to SQLite? [y/N] ").strip().lower() == "y":
            print(save_reviewed(row, data, decision))
        else:
            print("Cancelled. Nothing saved.")

if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Cancelled.") from None
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped: {error}") from None