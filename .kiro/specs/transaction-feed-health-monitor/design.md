# Transaction Feed Health Monitor — Technical Design

## Stack

**Python + FastAPI + SQLite + React (Vite)**

| Layer | Choice | Rationale |
|---|---|---|
| Backend language | Python 3.11+ | First-class CSV parsing, clean state machine expression, fast to write correctly |
| API framework | FastAPI | Automatic request validation, async-ready, self-documenting via OpenAPI |
| Database | SQLite (via SQLAlchemy) | Zero infrastructure, file-on-disk, full relational model, survives process restarts |
| Frontend | React + Vite | Fast setup, component model suits two distinct views |
| CSV parsing | Python `csv` stdlib | No heavy dependencies; sufficient for the validation rules defined. Pandas excluded — validation rules are row-level checks the stdlib handles cleanly, and the dependency cost is not justified |
| Styling | Tailwind CSS | Utility-first, no design system overhead |

The entire system runs with two terminal commands: one for the backend, one for the frontend. No Docker, no message queue, no background scheduler.

---

## Simulated Time

All timestamps in the system use `simulated_now` from the relevant `submissions` row rather than the wall clock. This applies to:

- File receipt timestamps on `file_attempts`
- Notification `created_at` timestamps
- `transitioned_at` on `state_transitions`
- All deadline evaluations

`simulated_now` starts at `original_submitted_at` (which is set from the wall clock at initial ingestion) and advances only when the operator triggers a manual time advancement. This keeps the demo timeline internally coherent: a notification will never show a timestamp later than the state transition that caused it, and deadline evaluations always reflect the same clock the rest of the system uses.

`original_submitted_at` is the only value in the system set from the wall clock. It is written once at initial ingestion and never updated.

**Time-triggered transitions are stamped at the deadline.** When one advancement crosses a deadline, the transition and its notification are recorded at that deadline (`two_hour_deadline` or `four_hour_deadline`), while `simulated_now` stays at the end of the jump. A single +6 hour click therefore shows the release at hour 2, not hour 6. This is safe for ordering because a submission cannot reach a time-triggered state before its deadline has been crossed, so history stays chronological.

---

## Resend Timeout Protection

This is the design's most consequential decision.

**The bug it prevents:** A customer requests a resend, uploads an incomplete replacement at T+90 minutes, the state moves back to `HELD_AWAITING_CUSTOMER`, and the submission is automatically released at T+2h — bypassing the four-hour escalation path entirely.

**The fix:** A `resend_requested` boolean on the `submissions` row. It is set to `true` the first time the submission enters `AWAITING_REPLACEMENT` and is **never reset to false** for the lifetime of that submission.

The time-advancement logic evaluates the two-hour timeout only when **all three** conditions hold:
1. Current state is `HELD_AWAITING_CUSTOMER`
2. `simulated_now >= two_hour_deadline`
3. `resend_requested = false`

If `resend_requested` is true, the two-hour timeout does not fire regardless of the current state. Instead, the four-hour escalation governs the submission from that point forward, and it applies to both `HELD_AWAITING_CUSTOMER` and `AWAITING_REPLACEMENT`. A coverage-gap replacement received before the two-hour mark moves the submission back to `HELD_AWAITING_CUSTOMER`, but the four-hour deadline still fires from that state once `simulated_now` reaches it — the submission cannot become stuck.

The complete and exhaustive set of time-triggered transitions is:

| Condition | Transition |
|---|---|
| State = `HELD_AWAITING_CUSTOMER` AND `simulated_now >= two_hour_deadline` AND `resend_requested = false` | → `RELEASED_TIMEOUT` |
| (State = `HELD_AWAITING_CUSTOMER` OR State = `AWAITING_REPLACEMENT`) AND `resend_requested = true` AND `simulated_now >= four_hour_deadline` | → `ESCALATED` |

No other state is affected by time advancement.

---

## Data Model

Four tables.

### `submissions`

The record for one initial upload of an institution's daily feed. At most one non-`REJECTED` row exists per institution and feed date. A `REJECTED` row is kept for audit and may be followed by a corrected upload, which becomes a new row with its own `original_submitted_at` and deadlines. The rule is enforced in `process_file_upload`, not by a database constraint, because a unique constraint would prevent preserving the rejected row. The preferred longer-term model groups every attempt under one daily submission (see README, Future Improvements).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `institution_id` | string | Preconfigured; `"first_bank"` for MVP |
| `submission_date` | date | The business date the file covers |
| `original_submitted_at` | datetime | Set at first ingestion from wall clock; **never updated**; anchors all deadlines |
| `current_state` | enum | One of the eight defined states |
| `coverage_expectation` | JSON | e.g. `["debit", "credit"]`; copied from institution config at submission time |
| `coverage_gaps` | JSON | e.g. `["credit"]`; null if no gap detected on the most recent valid file |
| `two_hour_deadline` | datetime | Computed once: `original_submitted_at + 2h`; stored for display and evaluation |
| `four_hour_deadline` | datetime | Computed once: `original_submitted_at + 4h`; stored for display and evaluation |
| `simulated_now` | datetime | The system's current demo time; starts at `original_submitted_at`; advances via operator action |
| `resend_requested` | boolean | Set to `true` the first time the submission enters `AWAITING_REPLACEMENT`; never reset; gates the two-hour timeout |

### `file_attempts`

One row per file received — initial submission and every replacement. Decouples file-level outcomes from submission state, preserving the full history of what was submitted.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `submission_id` | UUID | Foreign key → `submissions` |
| `received_at` | datetime | Uses `simulated_now` at time of upload |
| `attempt_number` | integer | 1 for initial; increments per replacement |
| `file_name` | string | Original filename |
| `validation_status` | enum | `VALID`, `REJECTED`, `COVERAGE_GAP` |
| `validation_errors` | JSON | List of error objects; null if valid |
| `coverage_gaps` | JSON | Missing types found in this specific file; null if none |

### `state_transitions`

Append-only log. Every state change writes a row here. Provides the full audit trail for the internal dashboard.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `submission_id` | UUID | Foreign key → `submissions` |
| `from_state` | enum | Previous state |
| `to_state` | enum | New state |
| `transitioned_at` | datetime | Uses `simulated_now` from the submission at the moment of transition |
| `trigger` | string | Human-readable: `"file_upload"`, `"customer_confirmed"`, `"customer_resend_requested"`, `"time_advanced"` |

### `notifications`

Simulated notifications. One row per notification event, used to render the notification panel and generate customer response links.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key; doubles as the token in the customer response URL (`/respond/{id}`) |
| `submission_id` | UUID | Foreign key → `submissions` |
| `notification_type` | enum | `CUSTOMER_COVERAGE_GAP`, `CUSTOMER_TIMEOUT_RELEASE`, `INTERNAL_ESCALATION` |
| `created_at` | datetime | Uses `simulated_now` |
| `is_active` | boolean | Only the most recent `CUSTOMER_COVERAGE_GAP` notification for a submission is active; all prior ones are set to `false` when a new one is created |

The `is_active` flag enforces REQ-NOTIF-11: when a customer follows a stale link, the notification record is inactive, and the page renders in read-only mode regardless of the current submission state.

---

## Key Components

### Backend

**`validator.py`**
Pure function. Accepts file bytes, returns `{status, errors, rows}`. File-level checks (encoding, empty, header, missing columns, no data rows) run first. If the header is valid, all row-level checks (field count, blank required values, date, amount, settlement, transaction id uniqueness) run in a single pass so every problem is reported together. Errors carry a `check` name, a 1-indexed data row, and a field. Output is capped at 50 errors per check with a summary entry for the remainder. No database access. This is the most testable unit in the system.

**`coverage.py`**
Pure function. Accepts validated rows and a coverage expectation list, returns `{has_gap, missing_types}`. Never called on a rejected file. Checks for zero rows with a matching `settlement` value per type.

**`state_machine.py`**
Single module that owns all transition logic. No transition logic lives outside this module. Exposes one function per trigger:

- `process_file_upload(submission_id, file_path)` — runs validation, coverage, applies REQ-STATE-03's ordered rules, writes transition, creates notifications
- `process_customer_response(notification_id, action)` — validates the notification is active, applies the customer's choice, writes transition
- `advance_time(submission_id, minutes)` — increments `simulated_now`, evaluates both time-triggered transitions: (1) two-hour timeout with `resend_requested = false` guard → `RELEASED_TIMEOUT`; (2) four-hour escalation from either `HELD_AWAITING_CUSTOMER` or `AWAITING_REPLACEMENT` when `resend_requested = true` → `ESCALATED`; writes any resulting transition and notifications

**`routers/`**
Three FastAPI routers:
- `ingestion.py` — `POST /submissions` (initial upload), `POST /submissions/{id}/replacement` (replacement upload)
- `customer.py` — `GET /respond/{notification_id}`, `POST /respond/{notification_id}`
- `internal.py` — `GET /submissions`, `GET /submissions/{id}`, `POST /submissions/{id}/advance-time`

**`config.py`**
Single institution config: name, `institution_id`, coverage expectation (`["debit", "credit"]`). The coverage expectation here is what the system validates against.

### Frontend

**`InternalDashboard`**
Lists all submissions with current state, deadlines, coverage gaps, and state transition history. Contains the Advance Time controls and the simulated notification log. The internal specialist's primary view.

**`CustomerResponsePage`**
Rendered at `/respond/:notificationId`. Fetches notification and submission state from the backend. Renders in one of four modes:
1. Active notification + `HELD_AWAITING_CUSTOMER` → show gap details, deadline, two action buttons
2. Active notification + any other state → read-only status (action already taken via another path)
3. Inactive notification + `AWAITING_REPLACEMENT` → read-only "resend requested" message (REQ-NOTIF-11)
4. Inactive notification + terminal state → read-only outcome summary with appropriate message (REQ-NOTIF-09/10)

**`ValidationErrorPanel`**
Reusable component used in both views. Renders structured validation errors from `file_attempts`, grouped by check type with row references.

**`NotificationLog`**
Panel in the internal dashboard listing all simulated notifications with type, timestamp, and a copyable customer link for `CUSTOMER_COVERAGE_GAP` notifications. Makes the simulated email delivery tangible during a demo.

---

## Tradeoffs

**SQLite over in-memory store.** An in-memory dict would be simpler but loses all state on process restart, which is disruptive during a demo. SQLite adds almost no complexity and makes the demo robust.

**`resend_requested` as a boolean rather than a count.** A count of resend requests would support future analytics but adds no value for MVP logic. The boolean is the minimal correct representation of "has a resend ever been requested."

**Deadlines stored on the row rather than computed on read.** `two_hour_deadline` and `four_hour_deadline` are computed once at submission time and stored. This avoids recomputing them on every read and makes the values explicit in the database for debugging. The tradeoff is a small denormalization, which is acceptable at this scale.

**Rejected-file recovery is application-level.** Allowing a corrected initial upload after a rejection means two submission rows can share a feed date. This keeps the audit record and avoids a dead end, at the cost of a slightly looser data model than one row per day. Grouping attempts under one daily submission would remove the compromise.

**No authentication on the customer page.** Accepted per requirements. The notification UUID in the URL is the access mechanism. The page displays the demo-only disclaimer per REQ-NOTIF-08.

**Single backend process.** No worker, no queue. `advance_time` runs the state machine inline. Correct for one institution and a manual demo trigger. Would not scale to concurrent institutions with real timers, but that is explicitly out of scope.

---

## Implementation Sequence

Prioritized to deliver a working end-to-end vertical slice first, then deepen validation, then handle edge cases, then polish.

### Phase 1 — Vertical Slice (complete the happy path end-to-end)
*Goal: upload a valid file, see it reach `VALID`, view it in the dashboard.*

1. Project scaffold: FastAPI backend, React+Vite frontend, SQLite schema, `config.py` with preconfigured institution
2. `validator.py`: column presence check and `settlement` value check only (enough for a valid/invalid distinction)
3. `coverage.py`: binary gap detection against institution config
4. `state_machine.py`: `process_file_upload` for the `PENDING → VALID` and `PENDING → HELD_AWAITING_CUSTOMER` paths only
5. `POST /submissions` endpoint wired to validator + state machine
6. `GET /submissions` endpoint returning current state
7. `InternalDashboard`: file upload control, submission list with state badge

**Checkpoint:** Upload a valid file → see `VALID`. Upload a file missing credits → see `HELD_AWAITING_CUSTOMER`.

### Phase 2 — Customer Response Loop
*Goal: complete the hold → customer response → release/resend cycle.*

8. `notifications` table and notification creation in `process_file_upload`
9. `GET /respond/{notification_id}` and `POST /respond/{notification_id}` endpoints
10. `process_customer_response` in `state_machine.py` for confirm and resend actions
11. `POST /submissions/{id}/replacement` endpoint
12. `process_file_upload` replacement path: REQ-STATE-03 ordered rules, `resend_requested` flag set on first `AWAITING_REPLACEMENT` entry
13. `CustomerResponsePage`: active notification mode with two action buttons, read-only modes for stale/terminal links

**Checkpoint:** Upload coverage-gap file → open customer link → confirm → see `RELEASED_CONFIRMED`. Repeat with resend → upload replacement → see `VALID` or back to `HELD_AWAITING_CUSTOMER`.

### Phase 3 — Time Advancement and Escalation
*Goal: demonstrate both deadline-triggered outcomes.*

14. `simulated_now` advancement endpoint and `advance_time` state machine function
15. Two-hour timeout logic with `resend_requested` guard → `RELEASED_TIMEOUT`
16. Four-hour escalation logic → `ESCALATED`
17. `INTERNAL_ESCALATION` and `CUSTOMER_TIMEOUT_RELEASE` notification creation
18. Advance Time controls in `InternalDashboard`
19. `state_transitions` log displayed in dashboard

**Checkpoint:** Advance time past two hours with no response → `RELEASED_TIMEOUT`. Request resend, advance past two hours without submitting a replacement → submission stays in `AWAITING_REPLACEMENT` (not released). Advance past four hours → `ESCALATED`. Upload a coverage-gap replacement before two hours (back to `HELD_AWAITING_CUSTOMER`), then advance past four hours → `ESCALATED`, never `RELEASED_TIMEOUT`.

### Phase 4 — Validation Depth
*Goal: all ten column checks, row-level error reporting.*

20. Complete `validator.py`: all REQ-VAL-02 through REQ-VAL-06 checks (blank dates, positive amounts, duplicate `transactionid`)
21. `ValidationErrorPanel` component with row-indexed error display
22. `PENDING → REJECTED` path in state machine and dashboard display
23. Replacement rejection path: errors displayed, submission stays in `AWAITING_REPLACEMENT`

**Checkpoint:** Upload a file with duplicate transaction IDs, blank dates, and bad amounts → see rejection with specific row-level errors. Upload a structurally invalid replacement → see errors, submission stays in `AWAITING_REPLACEMENT`.

### Phase 5 — Polish and Demo Hardening
*Goal: coherent demo experience, correct edge case display.*

25. `NotificationLog` panel in dashboard with copyable customer links
26. Customer page read-only modes: timeout message with next-upload recommendation (REQ-NOTIF-10), stale-link resend message (REQ-NOTIF-11)
27. Synthetic test files covering each workflow path (valid, rejected, coverage gap, duplicate IDs)
28. Demo-only disclaimer on customer page (REQ-NOTIF-08)
29. Final UI pass: state badge colors, deadline display, transition history timestamps


