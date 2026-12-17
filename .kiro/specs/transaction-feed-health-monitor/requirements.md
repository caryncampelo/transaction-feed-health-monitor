# Transaction Feed Health Monitor — Requirements

## Context and Scope

Financial institutions submit daily transaction files via SFTP. This system validates those files, detects coverage gaps, and manages a time-bounded workflow that notifies customers and, when necessary, escalates internally before releasing files to downstream processing.

This MVP covers a single preconfigured institution. SFTP ingestion, customer email delivery, and downstream partner processing are simulated. No real customer data, credentials, or authentication are used.

**Demo-only simplification:** Customer notifications are delivered as simulated links rather than real emails. The link itself provides access to the customer response page. This is a convenience for demonstration purposes only and does not represent a production-ready authorization model. Possession of a link does not constitute secure authentication.

---

## Functional Areas

1. File Ingestion (Simulated)
2. File Validation
3. Coverage Evaluation
4. Feed State Management
5. Customer Notification and Response
6. Internal Escalation
7. Status and Reporting

---

## 1. File Ingestion (Simulated)

**REQ-ING-01**
The system shall accept a transaction file upload through a simulated ingestion interface. Real SFTP infrastructure is not required.

**REQ-ING-02**
The system shall associate each uploaded file with a submission timestamp recorded at the time of ingestion.

**REQ-ING-03**
The system shall support manual submission of a replacement file after a resend has been requested, without requiring a new session or separate workflow entry point.

**REQ-ING-04**
The system shall treat each submitted file — including replacements — as a discrete ingestion event subject to full validation.

**REQ-ING-05**
The system shall accept at most one initial submission per institution per feed date, unless the earlier submission for that feed date is `REJECTED`. An initial upload that conflicts with an existing non-rejected submission shall be refused with an error that identifies the existing submission and its state, and states that a corrected file must go through the resend workflow.

**REQ-ING-06**
When an initial submission is `REJECTED`, the system shall allow a corrected initial upload for the same institution and feed date. The rejected submission and its validation errors shall be preserved for audit. The corrected upload is a new submission with its own receipt timestamp and deadlines.

---

## 2. File Validation

### Schema Contract

The following column definitions are derived from the actual SFTP transaction file format used in the integration that inspired this product. They represent the MVP's simulated integration contract.

**Integration assumption — `settlement` field:** In this MVP, the `settlement` field is treated as the card transaction type, where `debit` means debit card transaction and `credit` means credit card transaction. This is an intentional contractual assumption for the simulated integration and is not a claim about the field's meaning in all financial systems or accounting contexts.

**REQ-VAL-01**
The system shall validate that an uploaded file is a well-formed CSV.

**REQ-VAL-02**
The system shall validate that the file contains all of the following required columns. A file missing any of these columns shall be rejected.

| Column | Validation Rule |
|---|---|
| `transactionid` | Required; value must be non-empty |
| `date` | Required; value must be a parseable date |
| `settlement` | Required; value must be `debit` or `credit` |
| `amountnum` | Required; value must be a positive number |
| `accountid` | Required; value must be non-empty |
| `uid` | Required; value must be non-empty |
| `original_description` | Column must be present; value may be blank |
| `accountType` | Required; value must be non-empty; no restricted value list |
| `accountOwnershipType` | Required; value must be non-empty |
| `identifiers` | Column must be present; value may be blank or empty |

**REQ-VAL-03**
The system shall validate that all `date` values are non-blank and parseable. Rows with blank, missing, or unparseable `date` values shall be identified in the validation error report.

**REQ-VAL-04**
The system shall validate that all `amountnum` values are positive numbers. Rows with zero, negative, blank, non-numeric, or non-finite values (for example `NaN`) shall be identified in the validation error report.

**REQ-VAL-05**
The system shall validate that all `settlement` values are either `debit` or `credit`. Rows with any other value shall be identified in the validation error report.

**REQ-VAL-06**
The system shall validate that `transactionid` values are unique within the file. Duplicate `transactionid` values shall be identified in the validation error report.

**REQ-VAL-07**
When a file fails any structural validation check, the system shall reject it and return a list of actionable error messages identifying which checks failed and, where applicable, which rows or values are affected.

**REQ-VAL-08**
A structurally valid file shall proceed to coverage evaluation regardless of whether coverage is complete. Structural validity and coverage completeness are independent assessments.

**REQ-VAL-09**
Validation shall complete and a status shall be assigned before any downstream action is taken.

**REQ-VAL-10**
The system shall reject a file in which any data row has more or fewer fields than the header, and shall identify the affected rows.

**REQ-VAL-11**
All row-level checks shall run in a single pass so that every problem in a file is reported together. Row numbers shall count data rows only, with the first data row numbered 1. To keep reports readable, at most 50 errors shall be listed per check; any remainder shall be summarised in one additional entry stating how many were not shown.

---

## 3. Coverage Evaluation

**REQ-COV-01**
Each institution shall have a preconfigured coverage expectation specifying which transaction types — debit, credit, or both — are expected in every daily file.

**REQ-COV-02**
A coverage gap shall be defined as the complete absence of transactions of an expected type. Zero rows with a matching `settlement` value constitute a gap. No minimum count, dollar volume, or percentage threshold applies.

**REQ-COV-03**
The system shall evaluate coverage only on files that pass structural validation.

**REQ-COV-04**
When a file contains all expected transaction types, the system shall mark it as having full coverage.

**REQ-COV-05**
When a file is missing one or more expected transaction types, the system shall identify each missing type and record it as a coverage gap.

**REQ-COV-06**
Coverage evaluation shall not reject a file. A file with a coverage gap remains in the system in a held state pending customer action.

---

## 4. Feed State Management

The feed for a given submission day moves through a defined set of states. Transitions are triggered by validation outcomes, customer responses, timer advancement, and internal actions.

### States

| State | Meaning |
|---|---|
| `PENDING` | File received; validation in progress |
| `VALID` | File passed validation and has full coverage; ready for downstream processing |
| `REJECTED` | Initial file failed structural validation; not eligible for downstream processing |
| `HELD_AWAITING_CUSTOMER` | File is structurally valid but has a coverage gap; customer notification sent; awaiting response |
| `RELEASED_CONFIRMED` | Customer confirmed limited coverage; file released for downstream processing |
| `RELEASED_TIMEOUT` | No customer response received within the two-hour window; file released with a warning |
| `AWAITING_REPLACEMENT` | Customer requested a resend; system is waiting for a replacement file; a replacement may also be invalid or have a coverage gap, in which case the submission remains in this state until resolved or the four-hour deadline is reached |
| `ESCALATED` | Resend was requested but unresolved at the four-hour deadline; escalated internally |

**REQ-STATE-01**
Every feed submission shall have exactly one current state at any point in time.

**REQ-STATE-02**
State transitions shall follow the allowed paths defined below. No other transitions are permitted.

Allowed transitions:
- `PENDING` → `VALID`
- `PENDING` → `REJECTED`
- `PENDING` → `HELD_AWAITING_CUSTOMER`
- `HELD_AWAITING_CUSTOMER` → `RELEASED_CONFIRMED` (customer confirms limited coverage)
- `HELD_AWAITING_CUSTOMER` → `AWAITING_REPLACEMENT` (customer requests resend)
- `HELD_AWAITING_CUSTOMER` → `RELEASED_TIMEOUT` (two-hour window expires with no customer response, and no resend has ever been requested for this submission)
- `HELD_AWAITING_CUSTOMER` → `ESCALATED` (four-hour deadline reached while resend was previously requested and submission returned to this state via a coverage-gap replacement)
- `AWAITING_REPLACEMENT` → `HELD_AWAITING_CUSTOMER` (replacement file is structurally valid but has a coverage gap, and the two-hour deadline has not yet passed)
- `AWAITING_REPLACEMENT` → `AWAITING_REPLACEMENT` (replacement file fails structural validation, or has a coverage gap after the two-hour deadline; submission remains held pending another attempt or the four-hour deadline)
- `AWAITING_REPLACEMENT` → `VALID` (replacement file passes validation with full coverage)
- `AWAITING_REPLACEMENT` → `ESCALATED` (four-hour deadline reached with no resolved replacement)

**REQ-STATE-03**
When a replacement file is received in the `AWAITING_REPLACEMENT` state, the system shall validate it fully and determine the next submission state according to the following rules, in order:

1. If the replacement fails structural validation: record the replacement as rejected with actionable errors; the submission remains in `AWAITING_REPLACEMENT`. No submission-level state change occurs.
2. If the replacement is structurally valid, has full coverage, and the four-hour deadline has not passed: transition the submission to `VALID`.
3. If the replacement is structurally valid but has a coverage gap, and the two-hour deadline has not passed: transition the submission to `HELD_AWAITING_CUSTOMER` and issue a new customer notification reflecting the remaining time on the original two-hour deadline.
4. If the replacement is structurally valid but has a coverage gap, and the two-hour deadline has passed but the four-hour deadline has not: the submission remains in `AWAITING_REPLACEMENT`. No new customer notification is issued. The submission will escalate at the four-hour deadline.

**REQ-STATE-03A**
Once a resend has been requested, the four-hour deadline governs the submission regardless of which state it is currently in. If `simulated_now` reaches the four-hour deadline while the submission is in either `HELD_AWAITING_CUSTOMER` or `AWAITING_REPLACEMENT` and `resend_requested` is true, the submission shall transition to `ESCALATED`.

**REQ-STATE-04**
The two-hour customer response window and four-hour resend escalation deadline shall both be measured from the original submission timestamp, not from any subsequent file submission or state transition.

**REQ-STATE-05**
Once a feed reaches a terminal state (`VALID`, `REJECTED`, `RELEASED_CONFIRMED`, `RELEASED_TIMEOUT`, or `ESCALATED`), no further state transitions shall occur for that submission. `RELEASED_TIMEOUT` is unreachable for any submission where `resend_requested` is true; such submissions exit only via `RELEASED_CONFIRMED`, `VALID`, or `ESCALATED`.

**REQ-STATE-06**
For demonstration purposes, time advancement shall be manually triggerable rather than relying on a real-time background scheduler. The system shall respond to a manual "advance time" action as if the specified duration had elapsed.

**REQ-STATE-07**
When a time advancement crosses a deadline, the resulting transition and its notification shall be recorded at the deadline that was crossed, not at the end of the advancement. The simulated clock shall remain at the advanced time.

---

## 5. Customer Notification and Response

**REQ-NOTIF-01**
When a feed enters `HELD_AWAITING_CUSTOMER`, the system shall generate a simulated customer notification containing a unique link to the customer response page for that submission.

**REQ-NOTIF-02**
The customer response page shall display:
- The institution name
- The submission date
- The specific transaction type(s) missing from the file
- The two-hour response deadline (expressed as a time, not a countdown)
- Two response options: confirm limited coverage, or request a resend

**REQ-NOTIF-03**
When a customer selects "confirm limited coverage," the feed state shall transition to `RELEASED_CONFIRMED`.

**REQ-NOTIF-04**
When a customer selects "request a resend," the feed state shall transition to `AWAITING_REPLACEMENT`.

**REQ-NOTIF-05**
When a replacement file has a coverage gap and the original two-hour deadline has not yet passed, the system shall generate a new simulated customer notification with the same response options. The notification shall reflect the remaining time on the original two-hour deadline.

**REQ-NOTIF-06**
When a replacement file has a coverage gap and the original two-hour deadline has already passed, the system shall not issue a new customer notification. The submission shall remain in `AWAITING_REPLACEMENT` until the four-hour deadline triggers escalation. It shall not be automatically released.

**REQ-NOTIF-07**
After a customer responds, the response page shall confirm that the action was received and display the resulting feed status.

**REQ-NOTIF-08**
The customer response page shall not require login, password, or any form of credential. Access is provided by the simulated link. The page shall include a visible notice that this access model is for demonstration purposes only.

**REQ-NOTIF-09**
When a feed has reached a terminal state (`RELEASED_CONFIRMED`, `RELEASED_TIMEOUT`, `VALID`, `ESCALATED`) or is no longer awaiting customer input, any notification link for that submission shall display a read-only status page with no action buttons. The page shall show the current submission state and a plain-language explanation of the outcome.

**REQ-NOTIF-10**
When the read-only status page is shown for a `RELEASED_TIMEOUT` submission, it shall explain that the file was sent for downstream processing with limited coverage and recommend including the missing transaction type in the next daily upload.

**REQ-NOTIF-11**
When a submission is in `AWAITING_REPLACEMENT` and a notification link from a prior `HELD_AWAITING_CUSTOMER` state is accessed, the page shall display a read-only status indicating that a resend has been requested and no further customer action is available via that link.

**REQ-NOTIF-13**
When a customer opens a link that has been superseded by a newer notification for the same submission (for example, a replacement file still had a coverage gap and the submission is held again), the page shall be read-only and shall state that the link is no longer current and that the most recent notification should be used.

**REQ-NOTIF-12**
After a customer confirms limited coverage, the response page shall state: "You confirmed that we should proceed with the available transaction data. Your file has been released for downstream processing."

**REQ-NOTIF-14**
When the response page is shown for an `ESCALATED` submission, it shall be read-only and shall state: "This submission has been escalated to our internal team for review. We will follow up if additional information or a corrected file is needed."

---

## 6. Internal Escalation

**REQ-ESC-01**
When the four-hour deadline is reached and the feed is still in `AWAITING_REPLACEMENT`, the system shall transition the feed to `ESCALATED`.

**REQ-ESC-02**
An escalation shall not automatically release the file to downstream processing. Manual internal resolution is required.

**REQ-ESC-03**
The system shall generate a simulated internal escalation notification when a feed is escalated. The notification shall identify the institution, the submission date, the original submission timestamp, and the nature of the unresolved issue.

**REQ-ESC-04**
When a feed enters `RELEASED_TIMEOUT`, the system shall generate a simulated follow-up notification to the customer indicating the file was released due to no response, and that downstream processing may reflect incomplete data.

---

## 7. Status and Reporting

**REQ-RPT-01**
The system shall provide an internal status view displaying the current state of all feed submissions.

**REQ-RPT-02**
For each submission, the status view shall display:
- Institution name
- Submission date and timestamp
- Current state
- Coverage gaps identified, if any
- Time remaining on the active deadline, if applicable
- History of state transitions with timestamps
- Every file attempt, each labelled as the initial upload or a replacement upload. Attempts remain individually visible even when the same file name is submitted more than once.

**REQ-RPT-03**
The status view shall allow manual time advancement for demonstration purposes, with controls to simulate the two-hour and four-hour deadlines being reached.

**REQ-RPT-04**
The system shall display validation error details for any submission in the `REJECTED` state, and for any replacement file that failed structural validation while the submission was in `AWAITING_REPLACEMENT`.

**REQ-RPT-05**
The status view shall be accessible to internal users without simulating a customer notification flow.

**REQ-RPT-06**
The status view shall list unresolved submissions above resolved ones, most urgent first, and shall state for each unresolved submission what is happening, why, and what happens next. A `REJECTED` submission that has not been followed by a corrected upload is unresolved.

**REQ-RPT-07**
When a corrected initial upload follows a `REJECTED` submission for the same institution and feed date, the status view shall present the corrected upload as the current submission and keep the rejected submission and its errors viewable.

---

## Integration Contract Assumptions

The following assumptions govern the simulated file format for this MVP. They should be validated against the real integration specification before any production build.

- **`settlement` as card transaction type:** This MVP interprets `settlement` values of `debit` and `credit` as debit card and credit card transaction types respectively. In production financial systems, "settlement" may carry a different or more specific meaning. This mapping is an explicit simplification for the MVP integration contract.
- **`transactionid` uniqueness scope:** `transactionid` is assumed to be unique within a single file. Cross-file or cross-day uniqueness is not enforced in this MVP.
- **`accountType` values:** No restricted value list is enforced. The column must be present and non-empty, but values such as `checking`, `savings`, `money_market`, or others are all accepted.
- **`identifiers` optionality:** The `identifiers` column must be present in the file but its value may be blank. Downstream analytics may depend on this field for certain account types; that dependency is out of scope for this MVP.
- **`original_description` optionality:** The column must be present but blank values are accepted. No business rule depends on description content in this MVP.
- **Column matching:** Column names are matched exactly and are case-sensitive (`accountType`, not `accounttype`). Surrounding spaces in the header are ignored. Additional unrecognised columns are allowed.
- **`date` format:** `date` must be an ISO 8601 date (`YYYY-MM-DD`), optionally followed by a time. Other formats such as `12/17/2026` are rejected. This is an MVP assumption based on the sample file.
- **`amountnum` format:** A plain decimal number greater than zero. Thousands separators and currency symbols are rejected.
- **`settlement` case:** Values are compared case-insensitively and normalised to lowercase, so `Debit` is accepted as `debit`.
- **File encoding:** UTF-8, with or without a byte-order mark.

---

## Out of Scope (MVP)

The following are explicitly excluded from this MVP:

- Real SFTP infrastructure or file transfer
- Real email or notification delivery
- Multi-institution support or institution management
- Customer authentication or secure link generation
- Historical volume trend analysis or anomaly detection
- Dollar volume or percentage-based coverage thresholds
- Downstream partner integration
- Role-based access control for internal users
- Audit logging beyond state transition history

---

## Open Product Assumptions

The following assumptions are embedded in these requirements and should be validated with stakeholders before a production build:

- **Two-hour response window:** Assumes customers can review and respond within two hours of a morning file submission. This window may need adjustment based on operational patterns.
- **Four-hour escalation deadline:** Assumes four hours is sufficient time to receive and validate a corrected file. Institutions with complex data pipelines may need a longer window.
- **Binary coverage expectation:** Treating any absence of an expected transaction type as a gap may generate false positives on days with legitimately low activity (e.g., holidays, weekends). A future version may warrant a minimum threshold.
- **Single file per day:** These requirements assume one authoritative submission per institution per feed date. If institutions submit multiple partial files that are meant to be combined, the validation model would need revision. A rejected initial file may be followed by a corrected upload (REQ-ING-06); this is an MVP recovery path, and the preferred longer-term model groups every attempt under one daily submission.
