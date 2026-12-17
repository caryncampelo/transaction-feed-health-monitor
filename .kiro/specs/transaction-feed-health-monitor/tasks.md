# Transaction Feed Health Monitor — Implementation Tasks

Tasks are ordered by phase. Complete each phase checkpoint and review before starting the next.

---

## Phase 1 — Vertical Slice
*Deliver the happy path end-to-end: upload a file, see it validate, view its state in the dashboard.*

- [x] 1. **Project scaffold**
  - Create `/backend` with FastAPI app, SQLAlchemy, SQLite database file, and Alembic (or inline schema creation)
  - Create `/frontend` with Vite + React + Tailwind CSS
  - Add a root `README.md` with instructions to run both servers
  - Acceptance: both servers start without errors; `GET /` returns a health response from the backend

- [x] 2. **Database schema**
  - Define all four tables: `submissions`, `file_attempts`, `state_transitions`, `notifications`
  - Include `resend_requested` boolean on `submissions`, defaulting to `false`
  - Include `simulated_now`, `two_hour_deadline`, `four_hour_deadline`, `original_submitted_at` on `submissions`
  - Acceptance: schema creates cleanly on first run; all columns and types match the design doc

- [x] 3. **Institution config**
  - Create `config.py` with a single preconfigured institution: name, `institution_id`, coverage expectation (`["debit", "credit"]`)
  - Acceptance: config is importable and returns the correct institution record

- [x] 4. **`validator.py` — column presence and `settlement` value check**
  - Validate that the file is a well-formed CSV
  - Validate that all ten required columns are present
  - Validate that `settlement` values are `debit` or `credit`
  - Return `{status: "VALID" | "REJECTED", errors: []}` with row-indexed errors
  - Acceptance: returns `VALID` for a correct file; returns `REJECTED` with correct error messages for a file missing columns or with an invalid `settlement` value

- [x] 5. **`coverage.py` — binary gap detection**
  - Accept validated rows and coverage expectation list
  - Return `{has_gap: bool, missing_types: []}` based on whether any expected `settlement` value is completely absent
  - Acceptance: correctly identifies missing `credit`, missing `debit`, or neither, against the configured expectation

- [x] 6. **`state_machine.py` — `process_file_upload` for initial submission (happy path only)**
  - `PENDING → VALID` when file passes validation and has full coverage
  - `PENDING → HELD_AWAITING_CUSTOMER` when file passes validation but has a coverage gap
  - Write a `state_transitions` row for each transition
  - Create a `file_attempts` row for the submission; set `received_at` to `simulated_now`
  - Set `simulated_now` to `original_submitted_at` on `submissions` creation; compute and store `two_hour_deadline` and `four_hour_deadline`
  - Acceptance: correct state transitions written to DB; `file_attempts` row created; `simulated_now` equals `original_submitted_at` on creation

- [x] 7. **`POST /submissions` ingestion endpoint**
  - Accept multipart file upload
  - Call validator, coverage check, and state machine
  - Return submission ID, current state, and any validation errors or coverage gaps
  - Acceptance: uploading a valid file returns `VALID`; uploading a coverage-gap file returns `HELD_AWAITING_CUSTOMER`

- [x] 8. **`GET /submissions` and `GET /submissions/{id}` endpoints**
  - Return all submissions with current state, institution, submission date, deadlines, coverage gaps, and state transition history
  - Acceptance: response includes all fields needed to render the internal dashboard

- [x] 9. **`InternalDashboard` — file upload and submission list**
  - File upload control that calls `POST /submissions`
  - Submission list showing institution name, submission date, current state (with color-coded badge), coverage gaps
  - Acceptance: upload a valid file → state badge shows `VALID`; upload a coverage-gap file → badge shows `HELD_AWAITING_CUSTOMER`

**Phase 1 checkpoint:** Upload a valid file → `VALID`. Upload a file missing credits → `HELD_AWAITING_CUSTOMER`. Both visible in dashboard.

---

## Phase 2 — Customer Response Loop
*Complete the hold → customer response → release or resend cycle.*

- [x] 10. **Notification creation in `state_machine.py`**
  - When transitioning to `HELD_AWAITING_CUSTOMER`, create a `CUSTOMER_COVERAGE_GAP` notification row
  - Set `is_active = true` on the new notification; set `is_active = false` on any prior `CUSTOMER_COVERAGE_GAP` notifications for the same submission
  - Set `created_at` to `simulated_now`
  - Acceptance: one active notification exists per `HELD_AWAITING_CUSTOMER` entry; prior notifications are deactivated

- [x] 11. **`GET /respond/{notification_id}` endpoint**
  - Return notification record (active/inactive), current submission state, institution name, submission date, missing types, and deadline
  - Acceptance: returns correct data for an active notification; returns inactive flag for a stale notification ID

- [x] 12. **`POST /respond/{notification_id}` endpoint**
  - Accept action `"confirm"` or `"resend"`
  - Reject if notification is not active or submission is not in `HELD_AWAITING_CUSTOMER`
  - Call `process_customer_response` in state machine
  - Acceptance: `confirm` on an active notification transitions to `RELEASED_CONFIRMED`; `resend` transitions to `AWAITING_REPLACEMENT`; inactive notification returns an error

- [x] 13. **`process_customer_response` in `state_machine.py`**
  - `HELD_AWAITING_CUSTOMER → RELEASED_CONFIRMED` on confirm
  - `HELD_AWAITING_CUSTOMER → AWAITING_REPLACEMENT` on resend; set `resend_requested = true` on the submission
  - Write `state_transitions` row using `simulated_now`
  - Acceptance: correct state written; `resend_requested` is `true` after resend action; prior notification deactivated

- [x] 14. **`POST /submissions/{id}/replacement` endpoint**
  - Accept multipart file upload; reject if submission is not in `AWAITING_REPLACEMENT`
  - Call `process_file_upload` replacement path in state machine
  - Return updated submission state and any errors
  - Acceptance: rejected if submission is not in `AWAITING_REPLACEMENT`; correct state transition applied for valid, rejected, and coverage-gap replacements

- [x] 15. **`process_file_upload` replacement path in `state_machine.py`**
  - Apply REQ-STATE-03 ordered rules:
    1. Invalid replacement → record rejected `file_attempts` row, submission stays in `AWAITING_REPLACEMENT`
    2. Valid, full coverage → `VALID`
    3. Valid, coverage gap, before two-hour deadline → `HELD_AWAITING_CUSTOMER`; create new active notification; deactivate prior
    4. Valid, coverage gap, after two-hour deadline → submission stays in `AWAITING_REPLACEMENT`; no notification
  - All deadline checks use `simulated_now`
  - Acceptance: each of the four rules produces the correct state and notification behavior

- [x] 16. **`CustomerResponsePage` — active notification mode**
  - Render at `/respond/:notificationId`
  - Fetch notification and submission data from `GET /respond/{notification_id}`
  - If notification is active and submission is in `HELD_AWAITING_CUSTOMER`: show institution, date, missing types, deadline, and two action buttons
  - On button click: call `POST /respond/{notification_id}`, then show confirmation and resulting state
  - Demo-only disclaimer visible on the page
  - Acceptance: confirm button → page updates to show `RELEASED_CONFIRMED`; resend button → page updates to show `AWAITING_REPLACEMENT`

- [x] 17. **`CustomerResponsePage` — read-only modes**
  - Inactive notification + `AWAITING_REPLACEMENT` → "A resend has been requested. No further action is available via this link." (REQ-NOTIF-11)
  - Inactive notification + terminal state → show outcome summary (REQ-NOTIF-09)
  - `RELEASED_TIMEOUT` → explain file released with limited coverage; recommend including missing type in next daily upload (REQ-NOTIF-10)
  - Any other terminal state → show current state with plain-language explanation
  - Acceptance: each read-only mode renders the correct message for its state

**Phase 2 checkpoint:** Upload coverage-gap file → open customer link → confirm → `RELEASED_CONFIRMED`. Repeat with resend → upload valid replacement → `VALID`. Upload coverage-gap replacement before two hours → back to `HELD_AWAITING_CUSTOMER` with new active link; old link shows read-only resend message.

---

## Phase 3 — Time Advancement and Escalation
*Demonstrate both deadline-triggered outcomes and validate the resend timeout protection.*

- [x] 18. **`advance_time` in `state_machine.py`**
  - Increment `simulated_now` by the given minutes
  - Evaluate time-triggered transitions using the exhaustive two-rule table:
    - Rule 1: state = `HELD_AWAITING_CUSTOMER` AND `simulated_now >= two_hour_deadline` AND `resend_requested = false` → `RELEASED_TIMEOUT`
    - Rule 2: (state = `HELD_AWAITING_CUSTOMER` OR `AWAITING_REPLACEMENT`) AND `resend_requested = true` AND `simulated_now >= four_hour_deadline` → `ESCALATED`
  - On `RELEASED_TIMEOUT`: create `CUSTOMER_TIMEOUT_RELEASE` notification
  - On `ESCALATED`: create `INTERNAL_ESCALATION` notification
  - Write `state_transitions` row using updated `simulated_now`
  - Acceptance: Rule 1 fires correctly; Rule 2 fires from both `HELD_AWAITING_CUSTOMER` and `AWAITING_REPLACEMENT`; neither rule fires when its conditions are not met

- [x] 19. **`POST /submissions/{id}/advance-time` endpoint**
  - Accept `minutes` parameter
  - Call `advance_time`; return updated submission state and any new notifications
  - Acceptance: state and `simulated_now` update correctly; triggered transitions are reflected in response

- [x] 20. **Advance Time controls in `InternalDashboard`**
  - Buttons or input to advance time by configurable increments (suggested: +30 min, +1 hr, +2 hr, +4 hr)
  - Display `simulated_now` and both deadlines clearly
  - Acceptance: advancing time updates the displayed state and simulated clock; deadlines shown as absolute times

- [x] 21. **State transition history in `InternalDashboard`**
  - For each submission, show the full `state_transitions` log with `from_state`, `to_state`, trigger, and `transitioned_at` timestamp
  - Acceptance: every transition recorded in DB is visible in the dashboard in chronological order

**Phase 3 checkpoint:** No-response scenario: advance past two hours → `RELEASED_TIMEOUT`. Resend scenario: request resend, advance past two hours → stays in `AWAITING_REPLACEMENT` (not released). Advance past four hours → `ESCALATED`. Stuck-state scenario: request resend, upload coverage-gap replacement before two hours (back to `HELD_AWAITING_CUSTOMER`), advance past four hours → `ESCALATED`, not `RELEASED_TIMEOUT`.

---

## Phase 4 — Validation Depth
*All ten column checks with row-level error reporting; replacement rejection behavior.*

- [x] 22. **Complete `validator.py` — all REQ-VAL-02 through REQ-VAL-06 checks**
  - `date`: blank or missing values are errors (REQ-VAL-03 updated rule)
  - `amountnum`: zero, negative, or non-numeric values are errors (REQ-VAL-04)
  - `settlement`: any value other than `debit` or `credit` is an error (REQ-VAL-05)
  - `transactionid`: duplicate values within the file are errors (REQ-VAL-06)
  - `uid`, `accountid`, `accountOwnershipType`, `accountType`: non-empty checks
  - `original_description`, `identifiers`: column must be present; value may be blank
  - All errors include row number and field name
  - Acceptance: each check independently produces a correctly formatted error; a file with multiple error types returns all of them in one pass

- [x] 23. **`ValidationErrorPanel` component**
  - Reusable component accepting a list of validation error objects
  - Renders errors grouped by check type with row references
  - Used in both `InternalDashboard` (for `REJECTED` submissions and failed replacement attempts) and optionally surfaced to customer if needed
  - Acceptance: renders all error types with correct row numbers; handles empty error list cleanly

- [x] 24. **`PENDING → REJECTED` path and dashboard display**
  - State machine already handles this via `process_file_upload`; confirm validation errors are stored on the `file_attempts` row
  - `InternalDashboard` shows validation errors for `REJECTED` submissions using `ValidationErrorPanel`
  - Acceptance: upload a structurally invalid file → `REJECTED` state with errors visible in dashboard

- [x] 25. **Replacement rejection display**
  - When a replacement fails structural validation, the submission stays in `AWAITING_REPLACEMENT`
  - Dashboard shows the failed replacement's errors alongside the submission's current state
  - Replacement upload UI in dashboard remains available
  - Acceptance: upload an invalid replacement → errors shown; state stays `AWAITING_REPLACEMENT`; another replacement can be submitted

- [x] 25a. **Synthetic fixtures and fixture-driven tests**
  - 18 documented CSV files in `/demo-files` (3 valid, 2 coverage gap, 13 rejected) with `manifest.json` and `README.md`
  - `test_fixtures.py` verifies each file at validator, coverage, API, and replacement level
  - Acceptance: a CSV added without a manifest entry and README mention fails the suite

- [x] 25b. **Decisions applied during Phase 4**
  - A corrected initial upload is allowed after a `REJECTED` submission; the rejected record is preserved (REQ-ING-05, REQ-ING-06)
  - Time-triggered transitions are recorded at the deadline crossed (REQ-STATE-07)

**Phase 4 checkpoint:** Upload a file with duplicate `transactionid` values, blank `date` values, and negative `amountnum` → `REJECTED` with specific row-level errors for each. Upload a structurally invalid replacement → errors shown, submission stays in `AWAITING_REPLACEMENT`, valid replacement still accepted afterward.

---

## Phase 5 — Polish and Demo Hardening
*Coherent demo experience, correct edge cases, and synthetic test files.*

- [x] 26. **`NotificationLog` panel in `InternalDashboard`**
  - List all notifications with type, `created_at` timestamp, and submission reference
  - For `CUSTOMER_COVERAGE_GAP` notifications, display the customer response URL as a copyable link
  - Acceptance: all notifications visible; customer links are correct and functional

- [x] 27. **Synthetic test CSV files**
  - Create a `/demo-files` directory with named CSV files covering each workflow path:
    - `valid-full-coverage.csv` — passes all checks, both debit and credit present
    - `valid-missing-credit.csv` — structurally valid, no credit transactions
    - `valid-missing-debit.csv` — structurally valid, no debit transactions
    - `rejected-missing-columns.csv` — missing required columns
    - `rejected-invalid-values.csv` — bad `settlement` values, blank `date`, duplicate `transactionid`, negative `amountnum`
  - All files use synthetic data only; no real customer data or credentials
  - Acceptance: each file produces the expected outcome when uploaded

- [x] 28. **UI polish pass**
  - State badge colors consistently applied across all eight states
  - Deadline display shows both absolute time and time remaining (or "expired")
  - Empty states handled gracefully (no submissions yet, no notifications yet)
  - Responsive layout for the customer response page
  - Acceptance: no broken layouts; all states have distinct visual treatment; empty states show a helpful message

- [x] 29. **Demo-only disclaimers**
  - Customer response page includes visible notice: "This link is for demonstration purposes only and does not represent a production-ready authorization model." (REQ-NOTIF-08)
  - Internal dashboard includes a banner identifying the system as an MVP demonstration
  - Acceptance: disclaimers present and visible without being obtrusive

- [x] 30. **End-to-end demo walkthrough verification**
  - Manually trace all five scenarios using the demo files and confirm each produces the correct state sequence:
    1. Valid file → `VALID`
    2. Invalid file → `REJECTED` with errors
    3. Coverage gap → customer confirms → `RELEASED_CONFIRMED`
    4. Coverage gap → customer requests resend → valid replacement → `VALID`
    5. Coverage gap → customer requests resend → coverage-gap replacement before 2h → advance past 4h → `ESCALATED` (not `RELEASED_TIMEOUT`)
  - Acceptance: all five scenarios complete without errors; scenario 5 specifically validates the resend timeout protection

**Phase 5 checkpoint:** All five demo scenarios run cleanly. Scenario 5 confirms `ESCALATED` outcome when a resend was requested and a coverage-gap replacement arrived before the two-hour mark.

### Phase 5 decisions captured from review

- [x] 31. **Remove the status-count row from the top of the internal dashboard**
  - The counts do not support a decision for the primary user in a single-institution MVP
  - Keep the "requiring attention" indicator in the header
  - Keep unresolved submissions sorted to the top
  - Principle: show what needs attention, why, and what happens next, rather than counts for every state

- [x] 32. **Show the superseded relationship for rejected submissions**
  - When a corrected initial upload follows a rejected one for the same feed date, make it clear which record is current
  - Rejected records stay visible for audit

- [x] 33. **README: future improvements**
  - Institution-level navigation with daily feed history
  - Grouping all file attempts under one authoritative submission per institution and feed date

### Phase 5 outcome

- Status-count row removed. The header keeps the "requiring attention" indicator; the list is split into "Needs attention" (most urgent first) and "Resolved".
- Each card has one line stating what is happening, why, and what happens next.
- A rejected upload that a corrected upload replaced is folded under the current card, which is labelled "Corrected upload". The rejected record stays viewable for audit.
- Validation and replacement errors are grouped by check, shown once, and use normal-case headings.
- A customer who opens a superseded link now sees "This link is no longer current" (REQ-NOTIF-13). Found during browser verification.
- Verified in Chrome: 62 automated checks over all six demo walkthroughs, the duplicate-upload path, customer pages, and a 375px mobile viewport.
