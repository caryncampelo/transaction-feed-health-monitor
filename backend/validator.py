"""
CSV file validator for transaction feed files.

Pure function: no database access, no side effects.
Returns a structured result with a status and row-indexed errors.

Checks (REQ-VAL-01 .. REQ-VAL-07):
  File level   : UTF-8 text, not empty, well-formed CSV, header present,
                 every required column present, at least one data row.
  Row level    : consistent field count, required values non-blank,
                 `date` non-blank and parseable, `amountnum` a positive finite
                 number, `settlement` is debit/credit, `transactionid` unique.

All row-level checks run in a single pass so the specialist sees every problem
at once. Row numbers are 1-indexed data rows (the header is not counted).
At most MAX_ERRORS_PER_CHECK errors are listed per check; the remainder is
summarised in an `errors_truncated` entry.

Contract assumptions (documented in the requirements):
  - Column names are matched exactly (case-sensitive), surrounding spaces ignored.
  - `date` is ISO 8601: YYYY-MM-DD, optionally followed by a time.
  - `settlement` is compared case-insensitively and normalised to lowercase.
  - `transactionid` uniqueness is per file and case-sensitive.
"""

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional


REQUIRED_COLUMNS = {
    "transactionid",
    "date",
    "settlement",
    "amountnum",
    "accountid",
    "uid",
    "original_description",
    "accountType",
    "accountOwnershipType",
    "identifiers",
}

VALID_SETTLEMENT_VALUES = {"debit", "credit"}

# Required columns whose value must be non-blank. original_description and
# identifiers are intentionally absent: the column must exist but may be blank.
NON_BLANK_FIELDS = ["transactionid", "accountid", "uid", "accountType", "accountOwnershipType"]

MAX_ERRORS_PER_CHECK = 50


@dataclass
class ValidationError:
    check: str
    message: str
    row: Optional[int] = None   # 1-indexed data row (header excluded); None for file-level errors
    field: Optional[str] = None
    value: Optional[str] = None


@dataclass
class ValidationResult:
    status: str                          # "VALID" or "REJECTED" (coverage is evaluated elsewhere)
    errors: List[ValidationError] = field(default_factory=list)
    rows: Optional[List[dict]] = None    # parsed rows, present only if structurally valid


class _ErrorCollector:
    """Collects errors with a per-check cap so a badly broken file stays readable."""

    def __init__(self, cap: int = MAX_ERRORS_PER_CHECK):
        self.cap = cap
        self.errors: List[ValidationError] = []
        self._seen: Counter = Counter()
        self._field_for_check: Dict[str, Optional[str]] = {}

    def add(self, error: ValidationError):
        self._seen[error.check] += 1
        self._field_for_check.setdefault(error.check, error.field)
        if self._seen[error.check] <= self.cap:
            self.errors.append(error)

    def finish(self) -> List[ValidationError]:
        for check, total in self._seen.items():
            hidden = total - self.cap
            if hidden > 0:
                self.errors.append(ValidationError(
                    check="errors_truncated",
                    message=(
                        f"{hidden} more '{check}' error(s) not shown "
                        f"({total} found in total)."
                    ),
                    field=self._field_for_check.get(check),
                ))
        return self.errors


def _rejected(check: str, message: str) -> ValidationResult:
    return ValidationResult(
        status="REJECTED",
        errors=[ValidationError(check=check, message=message)],
    )


def _is_parseable_date(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
        return True
    except ValueError:
        return False


def _amount_problem(value: str) -> Optional[str]:
    """Return a description of what is wrong with an amount, or None if it is valid."""
    if not value:
        return "is blank"
    try:
        number = Decimal(value)
    except InvalidOperation:
        return "is not a number"
    if not number.is_finite():
        return "is not a finite number"
    if number <= 0:
        return "must be greater than zero"
    return None


def validate_file(file_content: bytes, filename: str) -> ValidationResult:
    """
    Validate a CSV transaction file.

    Returns ValidationResult with:
      - status="VALID" and normalized rows if every check passes
      - status="REJECTED" and the list of errors otherwise
    """
    # REQ-VAL-01: readable text. utf-8-sig tolerates the BOM Excel adds.
    try:
        text = file_content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return _rejected("file_encoding", "File must be UTF-8 encoded text.")

    if not text.strip():
        return _rejected("file_empty", "File is empty.")

    try:
        reader = csv.DictReader(io.StringIO(text))
        fieldnames = reader.fieldnames
    except csv.Error as e:
        return _rejected("csv_format", f"File is not a valid CSV: {e}")

    if not fieldnames:
        return _rejected("csv_format", "CSV has no header row.")

    # Header names: ignore stray surrounding whitespace, otherwise exact match.
    reader.fieldnames = [name.strip() for name in fieldnames]

    # REQ-VAL-02: every required column must be present.
    missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames)
    if missing_columns:
        return ValidationResult(
            status="REJECTED",
            errors=[
                ValidationError(
                    check="missing_column",
                    message=f"Required column '{col}' is missing.",
                    field=col,
                )
                for col in sorted(missing_columns)
            ],
        )

    try:
        rows = list(reader)
    except csv.Error as e:
        return _rejected("csv_format", f"Error reading CSV rows: {e}")

    if not rows:
        return _rejected("no_data_rows", "File contains a header but no data rows.")

    collector = _ErrorCollector()
    first_row_for_transaction: Dict[str, int] = {}

    for row_num, row in enumerate(rows, start=1):
        # REQ-VAL-01: each row must have exactly as many fields as the header.
        if None in row:
            collector.add(ValidationError(
                check="malformed_row",
                message=f"Row {row_num}: has more fields than the header ({len(reader.fieldnames)}).",
                row=row_num,
            ))
            continue
        if any(row.get(name) is None for name in reader.fieldnames):
            collector.add(ValidationError(
                check="malformed_row",
                message=f"Row {row_num}: has fewer fields than the header ({len(reader.fieldnames)}).",
                row=row_num,
            ))
            continue

        # Required non-blank fields
        for col in NON_BLANK_FIELDS:
            if not row[col].strip():
                collector.add(ValidationError(
                    check="blank_required_field",
                    message=f"Row {row_num}: '{col}' is required and must not be blank.",
                    row=row_num,
                    field=col,
                    value=row[col],
                ))

        # REQ-VAL-03: date non-blank and parseable
        date_value = row["date"].strip()
        if not date_value:
            collector.add(ValidationError(
                check="invalid_date",
                message=f"Row {row_num}: 'date' is blank. Expected format YYYY-MM-DD.",
                row=row_num,
                field="date",
                value=row["date"],
            ))
        elif not _is_parseable_date(date_value):
            collector.add(ValidationError(
                check="invalid_date",
                message=(
                    f"Row {row_num}: 'date' value '{row['date']}' is not a valid date. "
                    f"Expected format YYYY-MM-DD."
                ),
                row=row_num,
                field="date",
                value=row["date"],
            ))

        # REQ-VAL-04: amountnum positive number
        problem = _amount_problem(row["amountnum"].strip())
        if problem:
            subject = (
                "'amountnum'"
                if not row["amountnum"].strip()
                else f"'amountnum' value '{row['amountnum']}'"
            )
            collector.add(ValidationError(
                check="invalid_amount",
                message=f"Row {row_num}: {subject} {problem}.",
                row=row_num,
                field="amountnum",
                value=row["amountnum"],
            ))

        # REQ-VAL-05: settlement is debit or credit (case-insensitive)
        settlement = row["settlement"].strip().lower()
        if settlement not in VALID_SETTLEMENT_VALUES:
            shown = row["settlement"] if row["settlement"].strip() else "(blank)"
            collector.add(ValidationError(
                check="invalid_settlement",
                message=(
                    f"Row {row_num}: 'settlement' value '{shown}' is not valid. "
                    f"Must be 'debit' or 'credit'."
                ),
                row=row_num,
                field="settlement",
                value=row["settlement"],
            ))

        # REQ-VAL-06: transactionid unique within the file (blank ids are reported above)
        transaction_id = row["transactionid"].strip()
        if transaction_id:
            if transaction_id in first_row_for_transaction:
                collector.add(ValidationError(
                    check="duplicate_transaction_id",
                    message=(
                        f"Row {row_num}: 'transactionid' '{transaction_id}' duplicates "
                        f"row {first_row_for_transaction[transaction_id]}."
                    ),
                    row=row_num,
                    field="transactionid",
                    value=transaction_id,
                ))
            else:
                first_row_for_transaction[transaction_id] = row_num

    errors = collector.finish()
    if errors:
        return ValidationResult(status="REJECTED", errors=errors)

    normalized_rows = []
    for row in rows:
        normalized = dict(row)
        normalized["settlement"] = normalized["settlement"].strip().lower()
        normalized_rows.append(normalized)

    return ValidationResult(status="VALID", rows=normalized_rows)
