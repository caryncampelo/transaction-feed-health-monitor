# Synthetic Test and Demo Fixtures

Every file here is synthetic. No real customer data, account numbers, or credentials are used.

The files serve two purposes:

- **Automated tests.** `backend/tests/test_fixtures.py` reads `manifest.json` and checks that each file produces exactly the outcome documented below.
- **Demo.** Upload them through the dashboard to walk through each workflow path.

`manifest.json` is the machine-readable version of this page. A test fails if a CSV is added without being listed in both places.

All files use the production column set:
`uid, amountnum, date, original_description, transactionid, accountType, settlement, accountid, identifiers, accountOwnershipType`

The configured institution expects both `debit` and `credit` in every daily file.

---

## Valid files

| File | Result | What it demonstrates |
|---|---|---|
| `valid-full-coverage.csv` | `VALID` | Debit and credit rows present, every column populated. |
| `valid-minimal-one-each.csv` | `VALID` | Exactly one debit and one credit row. Coverage is zero versus non-zero, with no minimum count. |
| `valid-optional-and-open-fields.csv` | `VALID` | Everything the contract allows to vary: blank `original_description` and `identifiers`, JSON `identifiers`, unrestricted `accountType` (`money_market`, `loan`), mixed-case `settlement` (`Debit`, `CREDIT`), an ISO date with a time, an integer amount. |

## Coverage gaps (structurally valid)

| File | Result | What it demonstrates |
|---|---|---|
| `valid-missing-credit.csv` | `HELD_AWAITING_CUSTOMER`, gap: `credit` | The motivating case: a valid file with no credit transactions. Triggers a customer decision, not a rejection. |
| `valid-missing-debit.csv` | `HELD_AWAITING_CUSTOMER`, gap: `debit` | The same rule for the other transaction type. |

## Rejected: file and schema level

| File | Result | Error `check` (rows) |
|---|---|---|
| `rejected-missing-columns.csv` | `REJECTED` | `missing_column`: `settlement`, `transactionid` |
| `rejected-missing-identifiers-column.csv` | `REJECTED` | `missing_column`: `identifiers`. The column must exist even though its values may be blank. |
| `rejected-empty-file.csv` | `REJECTED` | `file_empty` (zero bytes) |
| `rejected-header-only.csv` | `REJECTED` | `no_data_rows` |
| `rejected-bad-encoding.csv` | `REJECTED` | `file_encoding` (a Latin-1 byte that is not valid UTF-8) |
| `rejected-malformed-rows.csv` | `REJECTED` | `malformed_row`: row 2 (extra field), row 3 (missing fields) |

## Rejected: row level, one rule per file

| File | Result | Error `check` (rows) |
|---|---|---|
| `rejected-blank-date.csv` | `REJECTED` | `invalid_date`: rows 2, 4 |
| `rejected-invalid-date.csv` | `REJECTED` | `invalid_date`: rows 1 (`2026-13-45`), 2 (`12/17/2026`), 3 (`yesterday`) |
| `rejected-invalid-amount.csv` | `REJECTED` | `invalid_amount`: rows 2 (zero), 3 (negative), 4 (text), 5 (blank), 6 (`NaN`), 7 (`1,000.00`) |
| `rejected-invalid-settlement.csv` | `REJECTED` | `invalid_settlement`: rows 2 (`purchase`), 3 (`transfer`), 4 (blank) |
| `rejected-duplicate-transactionid.csv` | `REJECTED` | `duplicate_transaction_id`: rows 3, 4, 5. The first use of each ID is not flagged. |
| `rejected-blank-required-fields.csv` | `REJECTED` | `blank_required_field`: row 1 `uid`, row 2 `accountid`, row 3 `accountType`, row 4 `accountOwnershipType`, row 5 `transactionid` |

## Rejected: several problems at once

| File | Result | Error `check` (rows) |
|---|---|---|
| `rejected-invalid-values.csv` | `REJECTED` | `invalid_settlement` row 1, `invalid_amount` row 2, `duplicate_transaction_id` row 2, `invalid_date` row 3. All reported in one pass. Best file for the rejection demo. |

Row numbers count data rows only. The header is not row 0 and is not counted.

---

## Demo walkthroughs

A feed date accepts one initial submission, unless the earlier one was rejected. Use a **different feed date for each walkthrough**, or reset the database between runs.

| # | Walkthrough | Steps | Expected end state |
|---|---|---|---|
| 1 | Clean file | Upload `valid-full-coverage.csv` | `VALID` |
| 2 | Rejected, then corrected | Upload `rejected-invalid-values.csv`, read the four errors, then upload `valid-full-coverage.csv` for the **same feed date** | `REJECTED` record kept; new submission `VALID` |
| 3 | Customer confirms limited coverage | Upload `valid-missing-credit.csv`, copy the customer link, choose **Confirm** | `RELEASED_CONFIRMED` |
| 4 | Resend, bad replacement, then good one | Upload `valid-missing-credit.csv`, choose **Resend**, upload `rejected-blank-date.csv` as the replacement (stays `AWAITING_REPLACEMENT` with errors), then upload `valid-full-coverage.csv` | `VALID` |
| 5 | Resend, still incomplete, never auto-released | Upload `valid-missing-credit.csv`, choose **Resend**, upload `valid-missing-credit.csv` as the replacement (held again, new link). Advance **+2 hr**: still held. Advance **+2 hr** again | `ESCALATED` |
| 6 | No response | Upload `valid-missing-debit.csv`, advance **+2 hr** | `RELEASED_TIMEOUT` |

Walkthrough 5 is the one that shows an earlier resend request can never lead to an automatic two-hour release.
