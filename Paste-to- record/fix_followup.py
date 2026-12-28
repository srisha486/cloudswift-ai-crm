"""Run from the Paste-to-Record project folder. No live Gemini requests or CRM writes."""
import ast
from contextlib import closing
from pathlib import Path
import shutil
import sys
import tempfile
from uuid import uuid4

ROOT = Path.cwd()
HELPER = r'''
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

'''

def check(ok, message):
    if not ok:
        raise SystemExit("Stopped: " + message)

def patch(source):
    tree = ast.parse(source)
    functions = {f.name:f for f in tree.body if isinstance(f,ast.FunctionDef)}
    check("preview" in functions and "task_dates" in functions, "Different main.py version. No edit made.")
    if "recover_sales_followup" in functions:
        check(HELPER.strip() in source, "Another recovery function exists. Review it first.")
        return source
    preview = functions["preview"]
    lines = source.splitlines(keepends=True)
    anchors = [i for i in range(preview.lineno-1,preview.end_lineno)
               if lines[i].strip()=="data = extract(row)"]
    check(len(anchors)==1 and "task_dates(" in ast.get_source_segment(source,preview),
          "Could not identify the preview path. No edit made.")
    i = anchors[0]
    indent = lines[i][:len(lines[i])-len(lines[i].lstrip())]
    lines.insert(i+1,indent+"recover_sales_followup(row, data)\n")
    lines.insert(preview.lineno-1,HELPER+"\n")
    result = "".join(lines)
    compile(result,"main.py","exec")
    return result

def test(stage):
    import os
    from unittest.mock import patch as replace
    os.environ["CLOUDSWIFT_DB_PATH"] = str(stage/"data"/"cloudswift.db")
    sys.path.insert(0,str(stage))
    import database, main, api
    from extraction import validate_preview
    from fastapi.testclient import TestClient
    import json
    from types import SimpleNamespace
    check(Path(database.DB_PATH).resolve()==stage/"data"/"cloudswift.db","Test storage is not isolated.")
    database.initialize_database()
    promise = "I will send the detailed proposal by 26 December 2026."
    text = """Customer number: +91 00000 10987

Ananya Rao: Hi, I am Ananya Rao, Sales Manager at BlueNova Technologies.
My email is ananya.rao@example.org.
We need a CRM system with automated follow-up reminders.
Our approved budget is INR 8,00,000.
We want implementation completed by 15 February 2027.

CloudSwift: """ + promise
    def simulate(row):
        contact = dict(full_name="Ananya Rao",company_name="BlueNova Technologies",job_title="Sales Manager",
                       email_raw="ananya.rao@example.org",phone_raw="+91 00000 10987")
        deal = dict(description="CRM system",requirements=["automated follow-up reminders"],objections=[],
                    competitors=[],budget_phrase="INR 8,00,000",budget_certainty="CONFIRMED",
                    budget_evidence="Our approved budget is INR 8,00,000.",deadline_phrase="15 February 2027")
        return validate_preview(row,json.dumps(dict(contact=contact,deals=[deal],tasks=[])))
    row = SimpleNamespace(channel="WhatsApp",text=text)
    for last in ["I may send it tomorrow.", "I will send the proposal by 31 February 2026.",
                 "I will not send the proposal by 26 December 2026.",promise+"\nActually, cancel that."]:
        data = {"deals":[{}],"tasks":[]}
        main.recover_sales_followup(SimpleNamespace(channel="WhatsApp",text=text.replace(promise,last)),data)
        check(not data["tasks"],"Unexpected suggestion.")
    for count in [0,2]:
        data={"deals":[{}]*count,"tasks":[]}
        main.recover_sales_followup(row,data)
        check(not data["tasks"],"Ambiguous deal.")
    data={"deals":[{}],"tasks":[{"source_text":promise}]}
    main.recover_sales_followup(row,data)
    check(len(data["tasks"])==1,"Duplicate suggestion.")
    url="/api/v1/ingestions"
    payload=dict(channel="WhatsApp",occurred_at="2026-12-21T10:30:00+05:30",text=text)
    with replace.object(main,"extract",simulate),TestClient(api.app) as client,closing(database.get_connection()) as db:
        preview=client.post(url,json=payload).json()
        check(preview.get("state")=="REVIEW","Review response missing.")
        tasks=preview["preview"]["tasks"]
        check(len(tasks)==1 and tasks[0]["source_text"]==promise,"Expected one quoted proposal task.")
        check(db.execute("SELECT count(*) FROM tasks").fetchone()[0]==0,"Premature save.")
        key=preview["ingest_id"]
        result=client.post(url+"/"+key+"/decision",json={"confirm":True})
        check(result.json().get("state")=="SAVED","Test decision failed.")
        replay=client.post(url,json=payload).json()
        check(replay.get("action")=="SKIP_DUPLICATE_INTERACTION","Replay failed.")
        saved=db.execute("""SELECT t.owner,t.due_date,t.source_text,d.title FROM tasks t
            JOIN deals d USING(client_id,deal_id) WHERE t.conversation_id=?""",(key,)).fetchall()
        check([tuple(r) for r in saved]==[("SALESPERSON","2026-12-26",promise,"CRM system")],"Wrong task link.")
        check(db.execute("SELECT 1 FROM extraction_evidence WHERE conversation_id=? AND supporting_text=?",
              (key,promise)).fetchone(),"Task evidence missing.")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(),"Relationship check failed.")
    print("PASS - preview, approval, SQLite task, evidence, replay and safeguards (temporary database).")

def install():
    path=ROOT/"main.py"
    files=["database.py","api.py","extraction.py","main.py"]
    check(all((ROOT/f).is_file() for f in files),"Run from the folder containing main.py and api.py.")
    raw=path.read_bytes()
    text=raw.decode("utf-8-sig").replace("\r\n","\n")
    updated=patch(text)
    with tempfile.TemporaryDirectory() as temp:
        stage=Path(temp).resolve()
        (stage/"data").mkdir()
        for f in files+["corrections.py","app.py"]:
            if (ROOT/f).is_file():
                shutil.copyfile(ROOT/f,stage/f)
        (stage/"main.py").write_text(updated,encoding="utf-8")
        test(stage)
    if updated==text:
        print("Already installed.")
        return
    check(path.read_bytes()==raw,"main.py changed during checks.")
    backup=ROOT/("main_before_followup_"+uuid4().hex[:8]+".bak")
    backup.write_bytes(raw)
    temp=backup.with_suffix(".tmp")
    if b"\r\n" in raw:
        updated=updated.replace("\n","\r\n")
    temp.write_bytes(updated.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"))
    temp.replace(path)
    print("Updated main.py. Backup:",backup.name)

if __name__=="__main__":
    install()
