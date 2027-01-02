"""Run with python -m streamlit run frontend.py alongside api:app."""
from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import quote

import base64
import re
import requests
import streamlit as st

# Also support launching this frontend directly from its module directory.
from pathlib import Path
import sys
root = str(Path(__file__).resolve().parent.parent)
if root not in sys.path:
    sys.path.insert(0, root)
from cloudswift_api import (
    limit_message,
    ReceiptUnavailable, backend_ready, fetch_receipt, get_api_url, post_ingestion,
)
from crm_frontend import render_sync_status

st.set_page_config(page_title="Paste-to-Record · CloudSwift", layout="wide", initial_sidebar_state="auto")
try:
    API = get_api_url()
except ValueError as exc:
    st.error(str(exc))
    st.stop()
IST = timezone(timedelta(hours=5, minutes=30))
state = st.session_state
state.setdefault("pending", None)
# Do not send a pending decision or verify a receipt on a different server.
previous_api = state.get("paste_api_base", API)
if previous_api != API and (state.pending or "receipt_id" in state):
    st.error("Backend URL changed during an active review or receipt. Restore the previous URL to verify the record before opening a new session.")
    st.stop()
state.paste_api_base = API
state.setdefault("message", "")
state.setdefault("channel", "WhatsApp")
now = datetime.now(IST)
state.setdefault("day", now.date())
state.setdefault("clock", now.time().replace(second=0, microsecond=0))

def draw(markup):
    def picture(match):
        svg = match[0].replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ').replace("currentColor", "#c6b6ff" if dark else "#5b39c6")
        encoded = base64.b64encode(svg.encode()).decode()
        return f'<img alt="" src="data:image/svg+xml;base64,{encoded}">'
    st.html(re.sub(r"<svg .*?</svg>", picture, markup, flags=re.S))


def style_workspace(dark, reviewing):
    colors = (
        "--page:#111322;--surface:#1c2033;--field:#14182a;--line:#373e58;"
        "--ink:#f4f5ff;--muted:#bcc4dd;--edge:#616c8a;--primary:#6841dc;"
        "--accent:#c6b6ff;--tint:#362c5a;--teal:#7de6cf;--sea:#153c3c;"
        "--warn:#ffd18d;--shadow:#05071540;"
        if dark else
        "--page:#f5f6fc;--surface:#ffffff;--field:#f8f9fe;--line:#dce0ef;"
        "--ink:#20253f;--muted:#525e78;--edge:#adb6d0;--primary:#6741d9;"
        "--accent:#5b39c6;--tint:#f0ebff;--teal:#086a60;--sea:#def7ef;"
        "--warn:#93440d;--shadow:#2723550b;"
    )
    colors += (
        "--page:#141126;--surface:#211d38;--field:#19162f;--line:#423959;--ink:#fff6ff;--muted:#c0b9d6;--accent:#c6afff;--primary:#8555de;--tint:#3b2d61;--pink:#ffafd5;--sky:linear-gradient(116deg,#30254e 20%,#52317a 63%,#773f75);--rose:#482845;--gold:#ffd987;--honey:#483123;--edge:#61537e;"
        if dark else
        "--page:#f8f5ff;--surface:#fffefe;--field:#fbf9ff;--line:#e4dcf1;--ink:#2e2148;--muted:#635878;--accent:#6940b1;--tint:#eee6ff;--pink:#ac2968;--sky:linear-gradient(115deg,#e8deff 20%,#ffdaef 66%,#ffe3be);--rose:#ffe5f0;--gold:#884412;--honey:#fff0d7;--edge:#c6b7dd;"
    )
    css = Path(__file__).with_name("paste_workspace.css").read_text(encoding="utf-8")
    css = css.replace("PALETTE",colors).replace("MODE","dark" if dark else "light")
    st.html("<style>" + css.replace("MAXWIDTH", "1340px" if reviewing else "960px") + "</style>")


def rupees(amount):
    digits = str(amount)
    if len(digits) <= 3 or not digits.isdigit():
        return "₹" + digits
    prefix = digits[:-3]
    pairs = []
    while prefix:
        pairs.insert(0,prefix[-2:])
        prefix = prefix[:-2]
    return "₹" + ",".join(pairs + [digits[-3:]])


def heading(step, online):
    steps = []
    for number, label in enumerate(("Paste", "Review", "Save"), 1):
        status = "past" if number < step else "here" if number == step else ""
        marker = "✓" if number < step else number
        steps.append(f'<span class="{status}"><b>{marker}</b>{label}</span>')
    draw(f"""
    <div class="pt-top">
      <div class="pt-sky">
      <div class="pt-kicker">✦ &nbsp; CloudSwift</div>
      <h1 class="pt-title" aria-label="Paste-to-Record">Paste <em>to</em> <span>Record</span></h1>
      <div class="pt-subtitle">Turn chats into deals and follow-up tasks.</div>
      <svg viewBox="0 0 340 195" fill="none">
<defs>
<linearGradient id="violet" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#a481f9"/><stop offset="1" stop-color="#6642c0"/></linearGradient>
<linearGradient id="sheet" x1="0" y1="0" x2=".3" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#f8f4ff"/></linearGradient>
</defs>
<g stroke-linecap="round" stroke-linejoin="round">
<g transform="translate(18 37)">
<path d="M14 0H91Q105 0 105 14V40Q105 54 91 54H35L17 66V54H14Q0 54 0 40V14Q0 0 14 0Z" fill="url(#violet)" stroke="#d6c5ff" stroke-width="1.5"/>
<path d="M18 19H85M18 32H62" stroke="white" stroke-width="5"/>
<path d="M52 65H105Q118 65 118 78V90Q118 103 105 103H103V114L87 103H52Q39 103 39 90V78Q39 65 52 65Z" fill="url(#sheet)" stroke="#e3d6fc" stroke-width="1.5"/>
<g fill="#9367d9"><circle cx="65" cy="84" r="4"/><circle cx="79" cy="84" r="4"/><circle cx="93" cy="84" r="4"/></g>
</g>
<path d="M138 64H145Q156 64 156 75V84Q156 95 167 95H182M174 87L182 95 174 103" stroke="#a180e4" stroke-width="4"/>
<rect x="195" y="28" width="116" height="141" rx="16" fill="url(#sheet)" stroke="#e1d1fc" stroke-width="2"/>
<circle cx="224" cy="58" r="17" fill="#e1d6ff"/>
<circle cx="224" cy="54" r="5" fill="#7551c4"/>
<path d="M215 67a9 7 0 0 1 18 0" fill="#7551c4"/>
<path d="M251 53H293" stroke="#624594" stroke-width="6"/>
<path d="M251 65H278" stroke="#c1aedf" stroke-width="5"/>
<path d="M210 84H296" stroke="#e2d7ed" stroke-width="2"/>
<rect x="210" y="96" width="12" height="12" rx="4" fill="#ad92f9"/>
<rect x="210" y="117" width="12" height="12" rx="4" fill="#fb9ac1"/>
<rect x="210" y="138" width="12" height="12" rx="4" fill="#ffc275"/>
<path d="M233 102H289M233 123H272M233 144H259" stroke="#c8b9e7" stroke-width="6"/>
<circle cx="300" cy="151" r="23" fill="#8ae6ce" stroke="white" stroke-width="4"/>
<path d="M290 151L297 158 310 144" stroke="#196954" stroke-width="4.5"/>
</g></svg>
</div>
      <div class="pt-track">{'<i></i>'.join(steps)}
      <span class="pt-status {'' if online else 'off'}">{'API online' if online else 'API offline'}</span></div>
    </div>""")


def input_error(channel, day, clock, text):
    if channel not in ("Email", "WhatsApp", "Call Notes"):
        return "Choose a channel."
    if not day or not clock:
        return "Enter the conversation date and time in IST."
    if not text.strip() or not any(c.isalnum() for c in text):
        return "Enter the conversation text, including the customer’s message."
    if len(text) > 30000:
        return "The API accepts up to 30,000 characters. Shorten the conversation."
    if "\x00" in text:
        return "Remove the invalid null character and try again."
    return ""

def review_errors(preview, new_client):
    contact = preview["contact"]
    email = (contact.get("email_raw") or "").strip()
    phone = (contact.get("phone_raw") or "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s/:]+\.[^@\s/:]+", email):
        yield "Check the extracted email against the original message."
    if phone and not re.fullmatch(r"(?:\+?91)?[0-9]{10}", re.sub(r"[ ().\-]", "", phone)):
        yield "Check the phone. Use 10 Indian digits with an optional +91 prefix."
    if new_client and (not (contact.get("full_name") or "").strip() or not (email or phone)):
        yield "A new client needs a verified name and a phone number or email."
    for i, deal in enumerate(preview["deals"], 1):
        amount = deal.get("budget_inr")
        if (deal.get("budget_phrase") and amount is None) or (
            amount is not None and (type(amount) is not int or not 0 <= amount < 2**63)
        ):
            yield f"Deal {i} needs a clear INR amount. Check the quoted budget."
    for i, task in enumerate(preview["tasks"], 1):
        if preview["deals"] and task.get("deal_number") not in range(1,len(preview["deals"])+1):
            yield f"Follow-up {i} has no clear deal. Check its placement in the source."

def receipt(key):
    try:
        return fetch_receipt(API, key)
    except ReceiptUnavailable:
        return None


def connected():
    return backend_ready(API)


def submit(path, payload):
    status = None
    uncertain = False
    try:
        response = post_ingestion(API, path, payload, read_timeout=100)
        status = response.status_code
        if status == 429:
            st.error(limit_message(response))
            return {}
        if status == 200:
            data = response.json()
            if isinstance(data, dict):
                return data
            uncertain = True
    except (requests.RequestException, ValueError):
        uncertain = True

    # A decision may have committed before its HTTP response was lost.
    # Only a receipt from this same backend can confirm a saved record.
    if path and (uncertain or status == 404 or (status is not None and status >= 500)):
        key = state.pending["ingest_id"]
        try:
            stored = fetch_receipt(API, key)
        except ReceiptUnavailable:
            st.error("Could not verify the decision on the backend. Keep this review open and check the server before retrying.")
            return {}
        if stored is not None:
            return {"state": "SAVED", "conversation_id": key}
        if status == 404:
            finish("info", "Preview expired or already handled. No saved receipt was found. Check the record before retrying.")
            return {}

    if uncertain:
        st.error("Could not confirm the result. Check the FastAPI server and saved records before retrying.")
        return {}
    messages = {
        401: "CRM service key rejected. Check both server configurations.",
        403: "Access denied. Check your backend permissions.",
        404: "The preview expired or was already handled. Check the record and extract again.",
        409: "The match changed or needs review. Check your selection or extract again.",
        422: "Check the conversation, timestamp and required review fields.",
        503: "Service temporarily unavailable. Check the API terminal and retry later.",
    }
    st.error(messages.get(status, f"API error {status}. Check the server terminal."))
    return {}


def clear_form():
    state.message = ""
    state.pop("receipt_id", None)
    stamp = datetime.now(IST)
    state.day = stamp.date()
    state.clock = stamp.time().replace(second=0, microsecond=0)

def sample():
    state.channel = "WhatsApp"
    stamp = datetime(2026, 12, 21, 10, 30)
    state.day, state.clock = stamp.date(), stamp.time()
    state.message = (
        "Customer number: +91 00000 10035\n"
        "Imran Qureshy: Hi, this is Imran Qureshy from Greenfields Agri Tech. "
        "We need a product demonstration.\n\n"
        "CloudSwift: I will share the product demo link by 24 December 2026."
    )

def finish(kind, message):
    state.pending = None
    state.notice = (kind, message)
    st.rerun()

def section(title, fields):
    rows = []
    for label, value in fields.items():
        if isinstance(value, list):
            value = "\n".join(value)
        value = "—" if value is None or value == "" else str(value)
        accent = 'pt-money' if label == "Budget" else ''
        rows.append(f'<div class="pt-row"><dt>{escape(label)}</dt><dd class="{accent}">{escape(value)}</dd></div>')
    tone = 'mint' if title.startswith(("Follow-up", "Saved", "Contact")) else ''
    draw(f'<div class="pt-group"><div class="pt-badge {tone}">{escape(title)}</div><dl>' + "".join(rows) + "</dl></div>")

def review(item):
    preview = item["preview"]
    contact = preview["contact"]
    section("Contact", {"Name":contact.get("full_name"), "Company":contact.get("company_name"),
                         "Phone":contact.get("phone_raw"), "Email":contact.get("email_raw"), **({"Role":contact["job_title"]} if contact.get("job_title") else {})})
    if preview.get("activities"):
        section("Activities", {"Requested":preview["activities"]})
    for i, deal in enumerate(preview["deals"], 1):
        budget = deal.get("budget_inr")
        fields = {"Opportunity":deal.get("description"), "Budget":rupees(budget) if budget is not None else deal.get("budget_phrase"),
                  "Certainty":deal.get("budget_certainty"), "Deadline":deal.get("deadline") or deal.get("deadline_phrase")}
        for name in ("requirements","objections","competitors","budget_evidence"):
            if deal.get(name):
                fields[name.replace("_"," ").title()] = deal[name]
        section(f"Deal {i}", fields)
    for i, task in enumerate(preview["tasks"], 1):
        section(f"Follow-up {i}", {"Commitment":task["source_text"],"Owner":(task.get("owner") or "—").title(),
                                   "Due":task.get("due_date") or task.get("due_phrase"),**({"Deal number":task["deal_number"]} if task.get("deal_number") else {})})
    match = preview["matching"]
    body = {"confirm": True}
    ready = True
    key = item["ingest_id"]
    candidates = {p["client_id"]:p for p in match.get("candidates", [])}
    selected = match
    if candidates:
        labels = {cid: " · ".join(str(v) for v in [p.get("full_name"),p.get("company_name"),cid] if v) for cid,p in candidates.items()}
        if match.get("allow_separate"):
            labels["NEW"] = "Create a separate client"
        choice = st.selectbox("Verify client", list(labels), index=None, format_func=labels.get, key="client"+key)
        if choice in candidates:
            selected_client = candidates[choice]
            section("Selected client", {"Name": selected_client.get("full_name"), "Company": selected_client.get("company_name"), "Client ID": choice})
        ready = bool(choice)
        selected = candidates.get(choice, {})
        if choice:
            body["choice"] = choice
            if selected.get("contacts"):
                section("Verify identifiers", {"Contacts":selected["contacts"]})
    elif match["action"] == "CREATE_NEW_CLIENT":
        st.info("Saving will create a new client.")
    elif match["action"] == "AUTO_LINK":
        st.success("Matched existing client · " + match["client_id"])
    else:
        st.warning("Identity needs manual review. Check the source and add a verified identifier.")
        ready = False
    proposed = selected.get("proposed_deal")
    if proposed:
        section("Proposed deal", {"Deal":f'{proposed.get("title")} · {proposed["deal_id"]}'})
    option = selected.get("deal_to_review")
    if option:
        ready = st.checkbox(f"Confirm existing deal · {option.get('title')} ({option['deal_id']})", key="deal"+key) and ready
        body["deal_id"] = option["deal_id"]
    elif selected.get("review_reason"):
        st.warning(selected["review_reason"])
        ready = False
    if candidates or option:
        body["reviewer"] = st.text_input("Reviewer name or ID",max_chars=100,key="reviewer"+key).strip()
        ready = ready and bool(body["reviewer"])
    creating = body.get("choice") == "NEW" or (not candidates and match["action"] == "CREATE_NEW_CLIENT")
    for problem in review_errors(preview, creating):
        st.warning(problem + " Cancel the review to edit the input.")
        ready = False
    if any(t.get("due_phrase") and not t.get("due_date") for t in preview["tasks"]):
        st.info("An unclear follow-up date will stay empty. Check the source before saving.")
    if any(d.get("deadline_phrase") and not d.get("deadline") for d in preview["deals"]):
        st.info("An unresolved deal deadline will stay empty.")
    save, cancel = st.columns(2)
    confirm = save.button("Save record",type="primary",width="stretch",disabled=not (online and ready), key="save"+key)
    discard = cancel.button("Cancel review",width="stretch",key="cancel"+key)
    if confirm or discard:
        result = submit("/"+quote(key,safe="")+"/decision", body if confirm else {"confirm":False})
        if result.get("state") == "SAVED":
            if result.get("conversation_id",key) != key:
                st.error("The API returned a different conversation ID. Check the database before retrying.")
                return
            state.receipt_id = key
            state.pending = None
            st.rerun()
        elif result.get("state") == "CANCELLED":
            finish("info","Review cancelled. You can edit the conversation.")
online = connected()
pending = state.pending
dark = state.get("theme_mode", "Light") == "Dark"
style_workspace(dark, bool(pending))
with st.container(key="csp"):
    stored = receipt(state.receipt_id) if "receipt_id" in state else None
    heading(2 if pending else 3 if stored else 1, online)
    with st.container(key="ptSync"), st.expander("Connection & sync details", expanded=False):
        render_sync_status(API)
    if "receipt_id" in state:
        saved_id = state.receipt_id
        if stored:
            cid, name, links, count = stored
            st.success(f"Saved and verified by backend · {links} linked deal(s) · {count} follow-up task(s)")
            with st.container(key="receipt"):
                section("Saved record", {"Client":name,"Client ID":cid,"Conversation ID":saved_id})
        else:
            st.warning("The API reported a save, but the backend receipt could not be verified. Check the connection and verify this ID before retrying.")
            st.code(saved_id)
            if st.button("Check saved record again"):
                st.rerun()
    if "notice" in state:
        kind, notice = state.pop("notice")
        getattr(st,kind)(notice)
    if not online:
        st.warning("Check that the configured FastAPI backend is running, then refresh the connection.")
        if st.button("Reconnect"):
            st.rerun()

    if pending:
        with st.container(key="ptReview"):
            left, right = st.columns([1,1.08], gap="medium")
    else:
        left = st.container()
    with left, st.container(border=True,key="source"):
        draw("""<div class="pt-heading"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M6 3h12a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3H9l-6 4V6a3 3 0 0 1 3-3Z"/><path d="M7 9h10M7 13h6"/></svg>Conversation</div>""")
        locked = bool(pending)
        channel = st.segmented_control("Channel", ["WhatsApp","Email","Call Notes"], key="channel",disabled=locked,width="stretch")
        first, second = st.columns(2)
        day = first.date_input("Date",key="day",disabled=locked,format="DD/MM/YYYY")
        clock = second.time_input("Time (IST)",key="clock",disabled=locked,step=60)
        message = st.text_area("Conversation text",key="message",height=310 if locked else 164,disabled=locked,
                               placeholder="Paste a WhatsApp chat, email or call note here…")
        if not locked:
            error = input_error(channel, day, clock, message)
            if error and (message or not channel or not day or not clock):
                st.warning(error)
            st.caption(f"{len(message):,} / 30,000 characters · Use synthetic data only")
            sample_col, clear_col = st.columns(2)
            sample_col.button("Try a sample",icon=":material/experiment:",on_click=sample,disabled=bool(message),width="stretch")
            clear_col.button("New conversation" if "receipt_id" in state else "Clear text",icon=":material/restart_alt:",on_click=clear_form,disabled=not message,width="stretch")
            if st.button("Extract details",icon=":material/auto_awesome:",type="primary",width="stretch",
                         disabled=bool(error) or not online):
                with st.spinner("Extracting details…"):
                    result = submit("",dict(channel=channel,occurred_at=datetime.combine(day,clock,IST).isoformat(),text=message))
                if result.get("action") == "SKIP_DUPLICATE_INTERACTION":
                    st.info("Already saved · "+result.get("original_conversation_id",""))
                elif result.get("state") == "REVIEW" and result.get("preview") and result.get("ingest_id"):
                    state.pop("receipt_id", None)
                    state.pending = result
                    st.rerun()
        draw('<div class="pt-note">You’re in control. Review before saving.</div>')

    if not pending:
        st.stop()

    with right, st.container(border=True,key="record"):
        draw("""<div class="pt-heading"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>Record preview</div>""")
        review(pending)
