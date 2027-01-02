# Workflow and review checklist

Use synthetic data in a dedicated test database. Before a test write, take a baseline of the client, deal, task and change counts. Capture the conversation ID from the saved receipt. Do not send a customer message during this test.

| Step | Action | Expected evidence |
|---|---|---|
| Capture | Paste the sample and inspect the extracted contact and task. | The proposal date belongs to the salesperson's task. A missing phone stays empty. |
| Save | Confirm the client, review the deal and save once. | A receipt identifies the conversation and client. Check the linked deal and task. |
| Replay | Submit the identical channel, time and text again. | The saved reference is reused. No extra deal, task or change event appears. |
| Auto | Change the conversation time and add a new message with the same unique email. | The existing client is matched if the identity checks agree. Check the deal separately. |
| Manual | Re-extract without the email using the same client name. | Inspect Verify client when a candidate is offered. Cancel if unverified. |
| Score | Locate the product and open the score explanation. | Inspect the contributing factors, stage and risk independently. |
| Memory | Ask for the approved budget, then for evidence of payment. | The budget has a dated citation. The sample contains no payment confirmation. |
| Review | Find the draft and review the decision history. | Check the explanation and status without sending anything. |
| Report | Ask for titles, stages and budgets for BluePeak Technologies. | Compare each row with the underlying deal. Keep the two products separate. |
| Persistence | Recreate the isolated test container against the same database. | Verify the receipt, counts and citations once both checkpoints catch up. |

## Troubleshooting

- A temporary 502 during startup can occur while Streamlit is starting. Check the container logs and retry the UI health check after startup.
- A 404 on a second decision can follow an earlier successful save. Check the receipt for the same ingestion ID before submitting anything again.
- A 422 requires checking the conversation, timestamp and review fields. Do not bypass validation.
- If database authentication fails, confirm the runtime role and password privately. Keep TLS certificate validation enabled.
- If memory looks stale, compare the two checkpoints with the latest version and inspect sync errors before starting any additional process.
