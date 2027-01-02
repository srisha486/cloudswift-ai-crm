# CloudSwift AI-CRM

CloudSwift turns a customer conversation into a reviewed sales record. Sales teams can trace a budget back to the original message, see why a deal received its score and review a proposed reply before anyone sends it.

[Open the demo app](https://cloudswift-ai-crm.onrender.com/) · [Watch the 10-minute walkthrough](docs/demo/CloudSwift_Executive_Demo.mp4) · [Read the transcript](docs/demo/CloudSwift_Executive_Narration.txt) · [Workflow checks](docs/WORKFLOW.md)

> **Use synthetic data only.** The demo workspace has no individual sign-in. Saving a review changes shared data. The hosted service may take a moment to wake up.

[![CloudSwift workspace with all five modules](docs/workspace.jpg)](docs/demo/CloudSwift_Executive_Demo.mp4)

## Follow one customer through five modules

Rohan Iyer of BluePeak Technologies needs CRM software for 50 employees. He has an approved budget of ₹6,50,000. Our team promises a proposal by 5 January. That date is our deadline for the proposal. The customer has yet to confirm a purchase date.

| Video | Module | What the team sees | What the backend does |
|---|---|---|---|
| 00:44 | Paste-to-Record | Review the client, deal, supporting text and follow-up before saving. | Validates Gemini extraction, checks for repeats and links the reviewed conversation to CRM records. |
| 03:49 | Score & Risk | Inspect a score of 65, its contributing factors and risk flags. | Adds 15 points for a confirmed budget to a baseline of 50 in this example. Checks the saved revision before accepting an edit. |
| 05:43 | Cited Client Memory | Ask “What is Rohan Iyer’s approved budget?” and open the dated WhatsApp citation. | Searches indexed passages for the selected client and retains the source reference. |
| 07:18 | Approval Queue | Review the rejected draft and the reason it missed the proposal commitment. | Checks the version and pending state, then records the decision and audit entry together. Approval and delivery are separate. |
| 08:37 | Pipeline Copilot | Compare both BluePeak opportunities by title, stage and budget. | Validates reporting queries and runs them against a restricted read-only snapshot. |

### Duplicate handling

- **02:54 · Exact replay.** The same channel, timestamp and conversation text identify a repeated submission. The backend returns the existing reference.
- **03:07 · Automatic match.** A new conversation can link to an existing client when a current personal email or phone identifies one person and the other details agree. Deal matching is a separate decision.
- **03:21 · Manual verification.** When the example includes only a name and company, the reviewer checks the suggested profile under **Verify client**. Leave the review unsaved if the identity is uncertain.

## Architecture of the recorded PostgreSQL demo

The Streamlit workspace calls an internal FastAPI service. PostgreSQL stores the shared records. A worker uses change events and separate checkpoints to refresh deal information and the ChromaDB index. A reviewer can compare the checkpoints with the latest event to check whether both have caught up.

```mermaid
flowchart LR
  UI[Streamlit] --> API[FastAPI]
  API --> G[Gemini]
  API --> DB[(Supabase PostgreSQL)]
  DB --> W[Sync worker]
  W --> D[Deal scores]
  W --> M[(ChromaDB)]
  M --> C[Cited answers]
  DB --> S[Read-only reporting snapshot]
  S --> P[Pipeline Copilot]
```

## Try the workflow

Open **Paste-to-Record**, select WhatsApp, set the conversation date to 31 December 2026 and paste this fictional exchange. Select **Extract details** and compare the preview with the text. Cancel the review to avoid adding a record.

```text
Customer: I'm Rohan Iyer from BluePeak Technologies. My email is rohan.iyer@example.com.
We need CRM software for 50 employees with WhatsApp integration and automated reminders.
Our approved budget is ₹650000. We will decide after reviewing the proposal.
CloudSwift: We will send the proposal by 5 January 2027.
```

For a manual verification example, remove the email sentence and extract again. The suggested matches depend on the clients currently stored. An approved budget alone does not establish payment.

## Repository guide

The recording shows the PostgreSQL demo build. The source on this branch retains the team's existing layout and configuration. Check the [previous setup instructions](docs/previous-README.md) for the original local workflow. Interpret its relative paths from the repository root.

| Area | Source |
|---|---|
| Workspace and API | [Streamlit](app.py) and [FastAPI](central_api.py) |
| Paste and review | [Paste-to-Record](Paste-to-%20record/) |
| Deal scoring | [Score and Risk](src/) |
| Retrieval | [Client Memory](client_memory/) |
| Review and audit | [Approval Queue](approval_queue/) |
| Reports | [Pipeline Copilot](copilot/) |
| Verification | [Tests](tests/) and [workflow checklist](docs/WORKFLOW.md) |

**Project team** · Kirthana · Srisha · Maria · Katerina · Sanju

[Demo files](docs/demo/) · [GitHub repository](https://github.com/srisha486/cloudswift-ai-crm)

If GitHub shows a file page for the video, use its download button to play the MP4 locally.

[Repository map and team guides](docs/REPOSITORY.md)

[Docker build and PostgreSQL prerequisites](deploy/README.md)
