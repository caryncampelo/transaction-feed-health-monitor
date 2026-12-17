# Transaction Feed Health Monitor

## Internal Specialist Quick Start Guide

## Purpose

Identify missing transaction data before it reaches downstream processing, communicate with the institution, and track resolution.

The dashboard is at http://localhost:5173 once the application is running (see the [README](../README.md)).

---

## 1. Upload a transaction file

1. In **Upload Transaction File**, choose the CSV.
2. Confirm the **Submission Date**. This is the feed's business date, not the day you upload it.
3. Click **Upload**.

The system checks the file structure, each individual record, and debit/credit coverage, then places the feed in one of three outcomes:

| Outcome | What it means |
|---|---|
| **Valid** | Structure is correct and both debit and credit are present. |
| **Held, awaiting customer** | Structure is correct but debit or credit is missing. The customer is notified and chooses what to do. |
| **Rejected** | The file failed validation. The errors tell you what to fix. |

**One initial file per feed date.** If a feed date already has a submission, the upload is refused and the message links to the existing one. Corrected files for a held feed come through the resend workflow, not the main upload form. The exception is a **rejected** feed: upload the corrected file for the same feed date and it becomes the current submission. The rejected file stays on record.

**Reading validation errors.** Errors are grouped by type, and each names the row. Row 1 is the first data row; the header is not counted. All problems in a file are reported together, so fix everything before re-uploading.

---

## 2. Review submissions requiring attention

Start with the **Needs attention** section. The header shows how many feeds are in it.

Each card has a line stating what is happening, why, and what happens next. The most urgent feeds are at the top: escalated, then awaiting replacement, then held, then rejected and not yet corrected.

Feeds that need no action are listed under **Resolved**.

---

## 3. Understand what happens next

| Status | Meaning | Specialist action |
|---|---|---|
| **Rejected** | File failed validation | Request a corrected file |
| **Held — Awaiting Customer** | Coverage gap; awaiting customer | Monitor response deadline |
| **Awaiting Replacement** | Customer requested resend | Monitor for corrected upload |
| **Escalated** | Unresolved at escalation deadline | Investigate and coordinate resolution |
| **Valid** | Complete file accepted | No action |
| **Released — Confirmed** | Customer approved limited coverage | No action |
| **Released — Timeout** | No response before release deadline | Review warning as needed |

Details that affect what you do:

- **Awaiting Replacement:** upload the corrected file on the card itself, using **Upload Replacement File**. A replacement that fails validation is recorded with its errors and the feed keeps waiting. You can submit another.
- **Held again:** a replacement that still has a gap, received before the response deadline, puts the feed back to **Held** with a new customer link. After the response deadline it stays in **Awaiting Replacement** and the customer is not notified again.
- **Escalated:** the file is never released automatically. This MVP has no in-app "resolve" action, so resolution happens outside the tool.

---

## 4. Inspect submission history

Click **View detail** on a card to see:

- **File attempts.** Every file received, labelled **Initial upload** or **Replacement upload**, with its result and any validation errors. If the same file is sent twice, both attempts are listed.
- **State history.** Each status change with the time and the reason, such as "Customer requested a resend" or "Response window expired".
- **Simulated notifications.** What the system "sent", including the customer link for coverage-gap notifications. Use **Copy customer link** to open the customer's view.
- **Deadlines.** The response deadline (2 hours) and the escalation deadline (4 hours), both counted from when the original file was received.

If a feed was rejected and then corrected, the current card carries a **Corrected upload** tag. Use **Show earlier rejected upload** to see what was wrong with the first file.

---

## 5. Understand customer responses

Customers open a link from the simulated notification. It shows the feed date, the missing transaction type, the response deadline, and two choices:

| Customer choice | Result |
|---|---|
| **Confirm limited coverage** | Feed becomes **Released — Confirmed**. The file goes downstream as it is. |
| **Request a resend** | Feed becomes **Awaiting Replacement**. A corrected file is expected. |

After a feed is resolved, the same link shows a read-only status with no buttons. A link replaced by a newer notification says it is no longer current.

If the customer does not respond, **Released — Timeout** applies, with one exception. **Once a customer has requested a resend, the feed is never released on a timeout.** It stays open until it is resolved or escalated at the 4-hour deadline.

---

## 6. Test a workflow with the demo clock

Held and awaiting-replacement cards show **Demo: advance time** with **+30 min**, **+1 hr**, **+2 hr** and **+4 hr** buttons. Each card has its own clock. The clock does not represent real elapsed time.

| Situation | At 2 hours | At 4 hours |
|---|---|---|
| Held, no resend ever requested | Released with a warning (**Released — Timeout**) | Not applicable |
| Resend requested (held or awaiting replacement) | Nothing happens | **Escalated** |

Advancing past a deadline applies it immediately. The history records the change at the deadline, even if you jumped well beyond it. Resolved feeds have no clock controls.

Sample files and six step-by-step walkthroughs are in [`demo-files/README.md`](../demo-files/README.md).

---

## 7. Understand the limitations

This is an MVP demonstration.

- Data is synthetic. SFTP ingestion, email delivery, and the downstream partner are simulated.
- Customer links need no login. This is a demo-only simplification, not a production authorization model.
- The internal dashboard has no sign-in or roles.
- One institution is preconfigured. It expects both debit and credit in every file.
- The 2-hour and 4-hour windows are product assumptions to validate.
- The feed date is not checked against today's date, so future-dated files are accepted on purpose for testing.
- Time is simulated and set per feed. There is no background scheduler.
- Escalated feeds cannot be resolved inside the tool.
- The dashboard refreshes every 10 seconds, or immediately when you click **Refresh**.
