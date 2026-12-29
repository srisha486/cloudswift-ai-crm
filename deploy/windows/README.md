# CloudSwift on one Windows server

For a synthetic, no-login demonstration. Anyone reaching the site can read and change records, approve drafts under an unverified name and consume Gemini quota. The subdomain owner does not control visitor identity. Prefer an allowlist of team IPs at the hosting firewall during testing. Keep only synthetic records, disable real sends, and restrict access again after the demo. Use a separate Gemini project with monitored usage. Never send keys to teammates in chat.

## 1. Prepare and review

- Test the patch on a branch first. Review git diff and the new files, then merge a reviewed pull request. Omit local archives, data, .env and logs.
- Confirm an always-on Windows server with a persistent local disk, administrative setup access, control of a DNS hostname, and inbound web connectivity. If a proxy or IIS already owns ports 80/443, coordinate with its owner instead of replacing it. Keep admin access restricted to a VPN or approved addresses.
- Create a non-administrator service account. Install Git and a compatible 64-bit Python version matching the team's tested environment (3.11+ required by this patch). Make the account able to read the app and write only the data, runtime cache and log locations it needs. Keep runtime files outside any static web root.
- On the server, run in PowerShell after the reviewed merge. Use a new folder. If already cloned, verify the commit and clean worktree before updating.

~~~powershell
git clone https://github.com/srisha486/cloudswift-ai-crm.git C:\CloudSwift\crm
Set-Location C:\CloudSwift\crm
git log -1 --oneline
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
~~~

Stop for installation failures. Privately create C:\CloudSwift\crm\.env on the server with GOOGLE_API_KEY and GEMINI_API_KEY as used by this project and CLOUDSWIFT_API_URL=http://127.0.0.1:8000. Restrict read access to the service account and administrators. Check git check-ignore .env and confirm git ls-files -- .env prints nothing. Verify the model names, available RPM, TPM and daily limits in AI Studio. Configure GEMINI_MODEL and GEMINI_FALLBACK_MODELS only for models available to the project. Supply those model settings in the process environment if needed. Extra keys in the same project do not create quota.

## 2. Persistent storage

The app uses C:\CloudSwift\crm\data\cloudswift.db and data\chroma_client_memory. Keep the whole data folder on persistent local storage at that path across releases. Never use a network share, OneDrive, or one independent database per teammate. Keep one Uvicorn worker for shared state.

For the existing demo, finish pending reviews first. Stop writes and shut down both Python processes cleanly on the source and destination. Back up both data folders separately. Transfer the reviewed synthetic data folder privately to an empty target, including SQLite sidecar files if present and the full Chroma directory. Match Chroma versions. Never overwrite an existing database with a blank one. For a fresh empty demo only, run .\.venv\Scripts\python.exe database.py followed by the repository's module initialization steps. In both cases run .\.venv\Scripts\python.exe central_api.py and resolve missing tables or dependencies before launch. Confirm scores, approvals and memory work before accepting changes. Cut over to one writable host only.

Create scheduled, versioned backups of the complete folder while services are stopped in a maintenance window, or use a verified application-consistent backup system. Protect backups off-host. Restore one backup in isolation and compare records and citations. Do not back up secrets into the repo.

## 3. Start and verify locally

Run each Python command in a separate server terminal from C:\CloudSwift\crm. Run the check in a third terminal after startup.

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000 --workers 1
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
.\deploy\windows\check.ps1
~~~

## 4. DNS and HTTPS

The DNS owner points an A record for the chosen host to the server's public IPv4 address. Only publish AAAA if IPv6 works. For this direct setup, route TCP 80 and 443 to Caddy at both the provider and Windows firewall. Keep 8000 and 8501 private. Keep outbound HTTPS and DNS available. Ensure the server is reachable for certificate validation. Use the official Caddy Windows executable in C:\CloudSwift\proxy. Copy Caddyfile.example to that folder as Caddyfile and replace crm.example.com with the real hostname. Preserve Caddy's certificate storage under the same account across restarts.

~~~powershell
Set-Location C:\CloudSwift\proxy
.\caddy.exe validate --config Caddyfile --adapter caddyfile
.\caddy.exe run --config Caddyfile --adapter caddyfile
~~~

Only forward Streamlit. Leave Streamlit CORS and XSRF protections enabled. Run .\deploy\windows\check.ps1 -PublicHost crm.example.com from the repo with the actual host. Also test the browser from another network. If the network lacks NAT loopback, the external check may only work off-network.

## 5. Survive logout and reboot

After testing, stop manual copies. In Windows Task Scheduler create three separate startup tasks under the dedicated account with Run whether user is logged on or not. Grant log-on-as-batch-job permission as appropriate. For each, set the program to its absolute executable, arguments to the portion after the executable above, and Start in to the repo for Python or proxy directory for Caddy. Use caddy run, not validate. Start the backend first, delay Streamlit 30 seconds and Caddy 60 seconds. Choose restart on failure, prevent duplicate instances, disable the default run-duration cutoff, and enable task history. Arrange protected log capture and health monitoring. Verify the account can access required files and Caddy storage. Reboot in a maintenance window, sign out, then check HTTPS and persisted data externally with the laptop and tunnel off.

## 6. Concurrent acceptance test

Use five browser sessions on separate laptops where possible. Start with one known synthetic client and note the existing deal count. During one coordinated round:

1. Paste-to-Record saves one new synthetic client with a unique test ID. Confirm exactly one saved receipt. Repeat the same conversation once to verify duplicate handling.
2. Score & Risk watches for the new deal, checks the score, risk and reason, and compares totals. Refresh the editable snapshot when safe.
3. Client Memory asks about the known client's budget, opens its dated citation and tries an unsupported question. Refresh selection and verify the new client once indexed.
4. Approval Queue edits and approves one synthetic draft, rejects a different draft with a reason and verifies audit history. Check that nothing was sent.
5. Copilot queries the pipeline count and budget. Compare raw SQL rows with stored values before and after saving.

Record elapsed seconds and HTTP status per action. Repeat with users swapping roles. Require no lost edits, duplicate records, incorrect citations, unexpected sends or unexplained 429/5xx errors. For a shared draft, verify a stale review cannot silently overwrite a later decision. Confirm data remains after service restart. Record commit, device, time, module and outcome without secrets. Keep the old release and backup. For rollback stop tasks, restore the previous reviewed commit and compatible data after reconciling new writes, and recheck health.

References: https://caddyserver.com/docs/automatic-https and https://ai.google.dev/gemini-api/docs/rate-limits
