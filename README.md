# Transaction Feed Health Monitor

A lightweight validation layer for daily SFTP transaction files from financial institutions. It rejects files with schema or row errors, holds files that are missing expected debit or credit coverage, and asks the customer whether to proceed or resend. Unresolved cases escalate internally. Specialists track all of it on one dashboard.

This is an MVP built for a three-hour take-home exercise. SFTP ingestion, customer email, and the downstream analytics partner are simulated. All data is synthetic.

![Internal dashboard](docs/screenshots/dashboard.png)

**Contents:** [Why](#why) · [Quick start](#quick-start) · [Demo walkthrough](#demo-walkthrough) · [How it works](#how-it-works) · [Architecture](#architecture) · [Tests](#tests) · [Assumptions](#assumptions) · [Limitations](#limitations) · [Documentation](#documentation) · [How this was built](#how-this-was-built) · [Future improvements](#future-improvements)

---

## Why

In a pilot of an AI audience-segmentation product for financial institutions, one customer's daily feed was missing its credit transactions. Nothing flagged it. The analytics partner produced weaker audiences, and three teams spent time investigating by hand.

This MVP catches that kind of gap at ingestion. It also separates two different problems:

- A **broken file** is rejected with errors the institution can act on.
- A **structurally valid file that is missing expected data** is held, and the customer decides what to do. It is not rejected automatically.

---

## Quick start

Tested with Python 3.9 and Node.js 20.11 on macOS. You need two terminals.

**Backend** (http://localhost:8000, API docs at http://localhost:8000/docs)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --port 8000
```

The SQLite database (`backend/feed_monitor.db`) is created on first start. One institution is preconfigured in `backend/config.py`.

**Frontend** (http://localhost:5173)

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. Customer response pages open from **Copy customer link** in a submission's detail view.

**Reset demo data:** stop the backend, delete `backend/feed_monitor.db`, and start it again.

---

## Demo walkthrough

Upload files from [`demo-files/`](demo-files/) using the dashboard. Use a different feed date for each walkthrough. Step-by-step instructions are in [`demo-files/README.md`](demo-files/README.md).

| # | Walkthrough | Ends in |
|---|---|---|
| 1 | Clean file | Valid |
| 2 | Rejected file, then a corrected upload for the same feed date | Rejected record kept; corrected upload Valid |
| 3 | Coverage gap; customer confirms | Released — Confirmed |
| 4 | Coverage gap; customer requests resend; bad replacement, then good one | Valid |
| 5 | Coverage gap; resend; replacement still incomplete; advance 2 h, then 2 h | Escalated, never auto-released |
| 6 | Coverage gap; no response; advance 2 h | Released — Timeout |

Walkthrough 5 shows the key rule: after a customer requests a resend, the file is never released on a timeout.

For specialists, the [Internal Specialist Quick Start Guide](docs/internal-user-guide.md) covers uploading, statuses, history, customer responses, and the demo clock.

| Submission history | Customer response page |
|---|---|
| ![Expanded submission history](docs/screenshots/submission-history.png) | ![Customer response page](docs/screenshots/customer-response.png) |

---

## How it works

| Situation | Result |
|---|---|
| Valid file with expected debit and credit | **Valid**: ready for downstream processing |
| Invalid file or missing required columns | **Rejected** with row-level errors. A corrected initial file may be uploaded for the same feed date. |
| Valid file missing debit or credit | **Held — Awaiting Customer**; customer notified |
| Customer confirms limited coverage | **Released — Confirmed** |
| Customer requests a resend | **Awaiting Replacement** |
| No response by 2 hours, and no resend ever requested | **Released — Timeout**, with a follow-up to the customer |
| Resend requested and unresolved at 4 hours | **Escalated** internally. The file is not released. |

Rules that matter:

- **Deadlines never move.** Both windows are measured from when the original file was received. Replacement files do not restart them.
- **A resend request permanently disables the 2-hour timeout.** This holds even if a replacement that is still incomplete puts the feed back into Held. From then on, only the 4-hour escalation applies.
- **Every replacement is fully validated.** An invalid replacement is recorded with its errors and the feed keeps waiting. A valid one with full coverage resolves the feed at once.
- **One initial submission per feed date.** A duplicate upload is refused with a link to the existing feed. The exception is a rejected feed: a corrected file may be uploaded, and the rejected record is kept for audit.
- **Time is simulated.** There is no background scheduler. **Advance time** buttons on held and awaiting cards move that feed's clock. Crossing a deadline applies it immediately, and the change is recorded at the deadline itself.

The 2-hour and 4-hour windows are product assumptions to validate with customers.

---

## Architecture

**Stack:** Python 3.9, FastAPI, SQLite (SQLAlchemy), React 18 (Vite), Tailwind CSS.

```
backend/
  validator.py      Pure function: CSV structure and row checks, errors with row numbers
  coverage.py       Pure function: debit/credit gap detection
  state_machine.py  All state transitions, deadlines, and simulated notifications
  serializers.py    API response shape
  routers/          ingestion (uploads), customer (response page), internal (dashboard, clock)
  database.py       Four tables: submissions, file_attempts, state_transitions, notifications
  config.py         The single preconfigured institution
frontend/src/
  App.jsx                   Dashboard: Needs attention / Resolved, routing to customer pages
  CustomerResponsePage.jsx  Customer view for every state
  components/               Submission card, error panel, time controls, uploads
demo-files/         18 synthetic CSVs, manifest.json, walkthroughs
e2e/                Real-browser verification script
docs/               Specialist guide and screenshots
.kiro/specs/        Requirements, design, and tasks
```

Design choices:

- **All transition logic is in `state_machine.py`.** It checks every transition against an explicit allow-list.
- **Validation and coverage are pure functions**, with no database access, so they are easy to test on their own.
- **Two write-once values on each submission.** `original_submitted_at` anchors both deadlines. The `resend_requested` flag disables the 2-hour timeout once set.
- **`simulated_now` per submission** timestamps file receipts, notifications, and transitions, so a demo timeline stays consistent.

The full design, including the data model and trade-offs, is in [`design.md`](.kiro/specs/transaction-feed-health-monitor/design.md).

---

## Tests

**Backend: 256 tests**

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

Coverage includes:

- each validation rule and edge case
- coverage detection
- every state transition and deadline rule, including the resend timeout protection
- duplicate and corrected uploads
- the API

Every fixture in `demo-files/` is checked against its documented outcome in `manifest.json`. A CSV that is not documented there fails the suite.

**Browser: 67 checks**

[`e2e/`](e2e/) drives a real Chrome through all six walkthroughs, the customer pages, and a mobile viewport. It also checks for console errors. It needs the app running against an empty database. See [`e2e/README.md`](e2e/README.md).

```bash
cd e2e && npm ci && npm test
```

---

## Assumptions

**File contract** (based on a sample of the real integration file)

- Required columns: `uid`, `amountnum`, `date`, `original_description`, `transactionid`, `accountType`, `settlement`, `accountid`, `identifiers`, `accountOwnershipType`.
  - Column names are case-sensitive.
  - Extra columns are allowed.
- `settlement` is treated as the card transaction type: `debit` or `credit`. This is an explicit simplification for the simulated integration. Matching is case-insensitive.
- `original_description` and `identifiers` must be present but may be blank. `accountType` accepts any non-blank value.
- `date` must be ISO 8601 (`YYYY-MM-DD`, optionally with a time).
- `amountnum` must be a plain number greater than zero.
- `transactionid` must be unique within the file.
- Files must be UTF-8. A byte-order mark is allowed.

**Product**

- Coverage is binary: a gap means zero rows of an expected type. There are no minimum counts, dollar thresholds, or percentages.
- Each institution's expected coverage is set during onboarding. Here it is preconfigured as both debit and credit.
- The institution sends one authoritative file per feed date.

---

## Limitations

These are deliberate demo-only simplifications, not production behaviour.

- **Customer links need no login.** Having the link is the only access control. This is not a production authorization model.
- **Future-dated feeds are accepted.** The feed date is not checked against today, so walkthroughs can use a fresh date each time.
- **Most of the system is simulated:** SFTP, email, the downstream partner, and time.
- **One preconfigured institution.** There is no sign-in or roles for the internal dashboard.
- **Escalated feeds cannot be resolved inside the tool.**

Known issues:

- `npm audit` reports two advisories in the Vite 4 dev server, in `vite` and `esbuild`. They affect only the local development server. Fixing them requires Vite 8 and a newer Node.js than this project was tested with.
- The backend tests print two FastAPI deprecation warnings about `on_event` startup hooks. They are harmless.

---

## Documentation

- [Internal Specialist Quick Start Guide](docs/internal-user-guide.md)
- [Fixtures and demo walkthroughs](demo-files/README.md)
- [Browser verification](e2e/README.md)
- [Kiro conversation](ai-collaboration-history/kiro-conversation.md)
- [Requirements](.kiro/specs/transaction-feed-health-monitor/requirements.md) · [Design](.kiro/specs/transaction-feed-health-monitor/design.md) · [Tasks](.kiro/specs/transaction-feed-health-monitor/tasks.md)

---

## How this was built

This project used Kiro's requirements-first, spec-driven workflow. Requirements, design, and tasks were drafted, reviewed, and revised before code was written. The application was then built in five reviewed phases. Product decisions made during review are recorded in the spec files above.

**→ [Read the full Kiro conversation](ai-collaboration-history/kiro-conversation.md)**

The conversation file holds all 26 prompts and Kiro's 146 visible replies, in order, with timestamps. A script ([`export_conversation.py`](ai-collaboration-history/export_conversation.py)) generated it from Kiro's official **Export Chat** file.

- **Wording:** copied verbatim. The script checks that every line traces back to the export.
- **Omitted, with a marker wherever it happens:** tool calls and their output, hidden reasoning, and images.
- **Redacted:** the local home path and browser tracking parameters.

The raw export is not published.

A Kiro hook ([`.kiro/hooks/`](.kiro/hooks/)) also logs each prompt to [`ai-collaboration-history/session-log.md`](ai-collaboration-history/session-log.md). An early version of the hook captured no prompt text for most of the build. The audit note at the top of that log explains this. For what was said, use the conversation file above.

---

## Future improvements

- **Institution-level navigation with daily feed history.** Browse an institution and see its feed day by day, instead of one flat list.
- **Group all file attempts under one authoritative submission per institution and feed date.** Today a rejected initial file and its corrected upload are separate records. A single daily submission would give one audit trail.
- **Revisit submission-card highlighting and selection.** Every visual highlight should communicate one clear meaning, such as selection, recent activity, or operational urgency. Today a yellow border marks "needs attention", and a temporary blue ring marks the card a duplicate-upload error points to. The two were not designed together.
- **Business-date validation.** Reject future-dated feeds unless the institution's processing rules explicitly allow them.
- Real authentication for customers, with signed, expiring links.
- Real SFTP ingestion, email delivery, and partner integration.
- Response and escalation windows configurable per institution.
- Historical volume anomaly detection.
