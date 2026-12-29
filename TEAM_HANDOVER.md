# CloudSwift AI CRM | Team handover

**29 December 2026 · PR #31 merged · Feature commit 6246ab1 · Session reviewer Kirthana**

Use synthetic customers only. This demo shares CRM data across sessions. The reviewer field is a display name, not a login. Keep the backend on loopback. Do not distribute API keys, the database or .env with the handover.

## Start the integrated app on Windows

From the repository root, use the project’s own Python executable. Avoid the parent Paste-to-Record environment. Start fresh PowerShell terminals so old overrides for ports 8001 or 8502 and the temporary database do not carry over.

For a fresh checkout only, prepare the environment and empty database. Use an approved local configuration for AI access before running extraction. Skip setup on the existing working installation.

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe crm_auth.py --init-local
    .\.venv\Scripts\python.exe database.py

Check module requirements if the diagnostic reports missing packages. Keep CLOUDSWIFT_API_KEY private and shared between server processes. Paste-to-Record reads GOOGLE_API_KEY from the root .env. Client Memory can use GEMINI_API_KEY. The service key and provider credentials have separate purposes. See SECURITY.md for details.

In terminal one, verify the database location and run FastAPI.

    .\.venv\Scripts\python.exe central_api.py
    .\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000

In terminal two, check for ready and run Streamlit.

    Invoke-RestMethod "http://127.0.0.1:8000/health"
    .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501

Open http://127.0.0.1:8501 on this computer. Keep both processes running. Stop with Ctrl+C in each respective terminal after the demo. An empty dashboard warrants a check of the database path and API URL before any import.

## Evidence from the original CRM

| Workflow | Result |
|---|---|
| Paste-to-Record | Backend confirmed Karthik Raj, one deal and two tasks. |
| Score & Risk | BlueOrbit Technologies, ₹3,50,000, 65/100, Warm, Low Risk. Check whether competing vendors should raise a flag. |
| Cited Client Memory | Correct budget, 30 seats, proposal by 5 January and demo on 8 January 2027. Citation matched the saved WhatsApp conversation. |
| Approval Queue | Karthik’s draft appeared with Due N/A. Verify the intended due-date rule. Aarav’s approved card showed kirthana. Karthik’s approval remains unconfirmed. |
| Pipeline Copilot | Open-deal report verified after correction. BlueOrbit was the only confirmed open deal, with score 65 and budget ₹3,50,000. Of 19 deals, 18 had no status. Review these individually using DEAL_STATUS.md. |
| Duplicate prevention | Existing client matched. Exact conversation replay remains unverified. Use identical text, channel and timestamp. Cancel if a second save is offered. |

The local tests-directory run before merging PR #31 passed 97 tests and 70 subtests with one warning. The eight capacity tests include simulated traffic. Repository-wide collection previously encountered errors outside that scope. No production certification is implied.

## Quick acceptance checks

1. Run the command below from a fresh project terminal with the original backend running. Expect two PASS lines. The test sends parallel GET requests with two HTTP sessions. It does not test authorization or concurrent saves.

       .\.venv\Scripts\python.exe check_two_clients.py

2. Open Approval Queue in regular and private windows. Enter kirthana and Maria as separate reviewer labels. Press Enter in each. Set different themes. Change one label and confirm the other window retains its label and theme after interacting with it. Avoid a full browser reload. Never approve or send a message during this check.
3. Open Client Memory in one window and Copilot in the other. Ask for BlueOrbit’s budget and “Show me all open deals and their lead scores” close together. Confirm both respond and each answer stays in its own window.
4. Switch between both themes. Check the Ask Copilot button. Inspect approval status, risk explanation, due labels and draft text. In Paste-to-Record type a dummy sentence and check the caret, placeholder and input contrast. No save needed.
5. After applying changes run the scoped suite from the project root.

       .\.venv\Scripts\python.exe -m pytest -q tests

| Check | Result and evidence |
|---|---|
| Two concurrent API reads | Passed. GET /scores returned HTTP 200 in 0.21 s and GET /memory/overview returned HTTP 200 in 0.20 s. |
| Separate reviewers, themes and answers | Two themes and separate responses observed. Repeat after the Copilot fix and verify reviewer labels independently. |
| Contrast on installed frontend | Passed. Kirthana confirmed readable text in both Light and Dark modes. |
| Regression after patch | Passed locally. 97 tests and 70 subtests passed in 10.53 s. One ChromaDB deprecation warning. |

## Before wider release

Confirm the theme branch has been merged and verify the deployed version separately. On the deployed demo, test health, both themes and a synthetic lookup. Record the deployment URL, commit and reviewer.

Before wider release, verify duplicate saves and concurrent writes on disposable data. Resolve any cross-session leakage before sharing access. Keep the missing due date and competition rule open until the team confirms their intended behavior.
