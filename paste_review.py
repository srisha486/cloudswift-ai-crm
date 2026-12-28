"""Local reviewer functions only. No HTTP routes. Use verified identities and a current revision."""
import json
from contextlib import closing
from uuid import uuid4
from paste_sync import publish, ensure
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from database import get_connection, phone_key



class Review(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True,frozen=True)
    reviewer: str = Field(min_length=1,max_length=100)
    reason: str = Field(min_length=1,max_length=500)
    confirm: StrictBool
    revision: int = Field(ge=0,strict=True)
    source_client_id: str = Field(min_length=1)

class Merge(Review):
    target_client_id: str

class Split(Review):
    conversation_ids: list[str] = Field(min_length=1,max_length=500)
    full_name: str = Field(min_length=1)
    company_name: str = Field(min_length=1)
    phone_raw: str | None = None

class Relink(Merge):
    conversation_id: str
    from_deal_id: str | None = None
    to_deal_id: str | None = None

class ContactChange(Review):
    conversation_id: str
    phone_raw: str = Field(min_length=1)
    verified: StrictBool = False

def require(condition, message):
    if not condition:
        raise ValueError(message)

def revision(db):
    ensure(db)
    return db.execute("SELECT coalesce(max(version),0) FROM paste_changes").fetchone()[0]

def record(db, cid):
    r = db.execute("SELECT * FROM clients WHERE client_id=?",(cid,)).fetchone()
    require(r,"Unknown client.")
    return dict(r)

def identifiers(db,cid):
    return [dict(r) for r in db.execute("SELECT * FROM client_identifiers WHERE client_id=?",(cid,))]


def begin(db, body):
    require(body.confirm,"Explicit confirmation is required.")
    db.execute("BEGIN IMMEDIATE")
    db.execute("PRAGMA defer_foreign_keys=ON")
    require(revision(db)==body.revision,"Records changed. Reload the client first.")
    return record(db,body.source_client_id)

def finish(db, body, action, **details):
    require(not db.execute("PRAGMA foreign_key_check").fetchone(),"Broken relationship. Change cancelled.")
    version = publish(db,action,{**body.model_dump(mode="json"),**details},
                      getattr(body,"conversation_id",None),
                      details.get("target_client_id",getattr(body,"target_client_id",body.source_client_id)))
    return dict(action=action,revision=version,target_client_id=details.get("target_client_id",getattr(body,"target_client_id",body.source_client_id)))

def move(db, conv, src, dst, new_deal=None):
    require(db.execute("SELECT 1 FROM conversations WHERE conversation_id=? AND client_id=?",(conv,src)).fetchone(),
            "Conversation does not belong to that client.")
    links = [r[0] for r in db.execute("SELECT deal_id FROM conversation_deals WHERE conversation_id=?",(conv,))]
    tasks = [r[0] for r in db.execute("SELECT task_id FROM tasks WHERE conversation_id=?",(conv,))]
    evidence = [dict(r) for r in db.execute("SELECT * FROM extraction_evidence WHERE conversation_id=?",(conv,))]
    db.execute("UPDATE conversations SET client_id=? WHERE conversation_id=?",(dst,conv))
    db.execute("UPDATE conversation_deals SET client_id=?,deal_id=coalesce(?,deal_id) WHERE conversation_id=?",(dst,new_deal,conv))
    db.execute("""UPDATE tasks SET client_id=?,deal_id=CASE WHEN deal_id IS NULL THEN NULL
                  ELSE coalesce(?,deal_id) END WHERE conversation_id=?""",(dst,new_deal,conv))
    # Rebind the exact immutable quotes with the same IDs, within this transaction only.
    for e in evidence:
        e["client_id"] = dst
        if new_deal and e["deal_id"]:
            e["deal_id"] = new_deal
        db.execute("DELETE FROM extraction_evidence WHERE evidence_id=?",(e["evidence_id"],))
        db.execute("""INSERT INTO extraction_evidence(evidence_id,conversation_id,client_id,deal_id,task_id,
                    field_name,extracted_value,supporting_text) VALUES(:evidence_id,:conversation_id,:client_id,
                    :deal_id,:task_id,:field_name,:extracted_value,:supporting_text)""",e)
    return dict(conversation_id=conv,old_deals=links,tasks=tasks,evidence_ids=[e["evidence_id"] for e in evidence])


def merge(body: Merge):
    src,dst = body.source_client_id,body.target_client_id
    with closing(get_connection()) as db, db:
        old = begin(db,body)
        record(db,dst)
        require(src!=dst,"Choose distinct clients.")
        require(src.startswith("PCL-"), "Only provisional clients may be merged.")
        ids = identifiers(db,src)
        for i in ids:
            db.execute("""INSERT INTO client_identifiers VALUES(:dst,:kind,:normalized_value,:raw_value,:is_shared,:is_current)
                ON CONFLICT(client_id,kind,normalized_value) DO UPDATE SET
                is_shared=max(is_shared,excluded.is_shared),is_current=max(is_current,excluded.is_current)""",
                dict(i,dst=dst))
        db.execute("DELETE FROM client_identifiers WHERE client_id=?",(src,))
        deals = [r[0] for r in db.execute("SELECT deal_id FROM deals WHERE client_id=?",(src,))]
        db.execute("UPDATE deals SET client_id=? WHERE client_id=?",(dst,src))
        convs = db.execute("SELECT conversation_id FROM conversations WHERE client_id=?",(src,)).fetchall()
        moves = [move(db,r[0],src,dst) for r in convs]
        db.execute("DELETE FROM clients WHERE client_id=?",(src,))
        return finish(db,body,"MERGE_CLIENTS",retired=old,retired_identifiers=ids,
                      retired_as="MERGED_INTO:"+dst,deals=deals,moves=moves)


def split(body: Split):
    src,dst = body.source_client_id,"CLT-"+uuid4().hex
    with closing(get_connection()) as db, db:
        begin(db,body)
        selected=set(body.conversation_ids)
        originals=dict(db.execute("SELECT conversation_id,raw_text FROM conversations WHERE client_id=?",(src,)))
        require(bool(selected),"Select a conversation.")
        require(len(selected)==len(body.conversation_ids) and selected < set(originals),
                "Choose a distinct subset and leave at least one source behind.")
        texts=[originals[k] for k in selected]
        require(all(any(value in t for t in texts) for value in (body.full_name,body.company_name)),
                "Use name and company quoted in selected sources.")
        groups={}
        for c,d in db.execute("SELECT conversation_id,deal_id FROM conversation_deals WHERE client_id=?",(src,)):
            groups.setdefault(d,set()).add(c)
        db.execute("INSERT INTO clients(client_id,full_name,company_name) VALUES(?,?,?)",(dst,body.full_name,body.company_name))
        if body.phone_raw:
            phone=phone_key(body.phone_raw)
            require(phone and any(body.phone_raw in t for t in texts),"Phone missing from sources.")
            owners = list(db.execute("SELECT client_id,is_shared FROM client_identifiers WHERE kind='PHONE' AND normalized_value=?",(phone,)))
            require(all(r[0]==src and not r[1] for r in owners),"Shared or conflicting phone.")
            if owners:
                db.execute("UPDATE client_identifiers SET client_id=? WHERE kind='PHONE' AND normalized_value=?",(dst,phone))
            else:
                db.execute("INSERT INTO client_identifiers VALUES(?,'PHONE',?,?,0,0)",(dst,phone,body.phone_raw))
        for d,refs in groups.items():
            if refs & selected:
                require(refs<=selected,"A deal spans both groups. Review its links first.")
                db.execute("UPDATE deals SET client_id=? WHERE deal_id=?",(dst,d))
        moves=[move(db,c,src,dst) for c in sorted(selected)]
        return finish(db,body,"SPLIT_CLIENT",target_client_id=dst,moves=moves)


def relink(body: Relink):
    src,dst,c = body.source_client_id,body.target_client_id,body.conversation_id
    with closing(get_connection()) as db, db:
        begin(db,body)
        record(db,dst)
        links=[r[0] for r in db.execute("SELECT deal_id FROM conversation_deals WHERE conversation_id=?",(c,))]
        if links:
            require(links==[body.from_deal_id] and body.to_deal_id!=body.from_deal_id and db.execute(
                "SELECT 1 FROM deals WHERE client_id=? AND deal_id=?",(dst,body.to_deal_id)).fetchone(),
                "Specify the single original deal and a different deal owned by the target.")
        else:
            require(src!=dst and not body.from_deal_id and not body.to_deal_id,"Choose another client only.")
        moved=move(db,c,src,dst,body.to_deal_id)
        return finish(db,body,"RELINK_DEAL" if links else "RELINK_CONVERSATION",moved=moved)


def contact_change(body: ContactChange):
    with closing(get_connection()) as db, db:
        begin(db,body)
        cid,phone=body.source_client_id,phone_key(body.phone_raw)
        require(phone and db.execute("""SELECT 1 FROM conversations WHERE client_id=? AND conversation_id=?
              AND instr(raw_text,?)>0""",(cid,body.conversation_id,body.phone_raw)).fetchone(),"Check source phone.")
        owners=list(db.execute("SELECT client_id,is_current,is_shared FROM client_identifiers WHERE kind='PHONE' AND normalized_value=?",(phone,)))
        require(not any(r[0]==cid and (r[1] or r[2] or not body.verified) for r in owners),"Already recorded or shared.")
        require(not body.verified or all(r[0]==cid for r in owners),"Conflicting phone must remain unverified.")
        db.execute("""INSERT INTO client_identifiers VALUES(?,'PHONE',?,?,0,?)
                   ON CONFLICT(client_id,kind,normalized_value) DO UPDATE SET is_current=excluded.is_current""",
                   (cid,phone,body.phone_raw,body.verified))
        return finish(db,body,"CORRECT_CONTACT",change="VERIFY_PHONE" if body.verified else "ADD_UNVERIFIED_SECONDARY")

