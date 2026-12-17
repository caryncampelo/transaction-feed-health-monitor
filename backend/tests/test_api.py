"""
Integration tests for the ingestion and internal API endpoints — Phase 1.

Database setup and fixtures are provided by conftest.py.
"""

import io
import pytest

# ── Helpers ───────────────────────────────────────────────────────────────────

VALID_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_002,2500.00,2026-12-17,PAYROLL,txn_002,savings,credit,acct_002,,personal
"""

MISSING_CREDIT_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_003,89.00,2026-12-17,AMAZON,txn_003,checking,debit,acct_003,,personal
"""

MISSING_COLUMNS_CSV = b"""uid,amountnum,date,original_description,accountType,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,checking,acct_001,,personal
"""

INVALID_SETTLEMENT_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,purchase,acct_001,,personal
"""


def upload(c, csv_bytes: bytes, filename: str = "test.csv", submission_date: str = "2026-12-17"):
    return c.post(
        "/submissions",
        files={"file": (filename, io.BytesIO(csv_bytes), "text/csv")},
        data={"submission_date": submission_date},
    )


# ── Health check ──────────────────────────────────────────────────────────────

def test_health(c):
    response = c.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


# ── POST /submissions ─────────────────────────────────────────────────────────

def test_valid_file_returns_201_and_valid_state(c):
    response = upload(c, VALID_CSV)
    assert response.status_code == 201
    data = response.json()
    assert data["current_state"] == "VALID"
    assert data["coverage_gaps"] is None


def test_valid_file_has_correct_institution(c):
    response = upload(c, VALID_CSV)
    data = response.json()
    assert data["institution_id"] == "first_bank"
    assert data["institution_name"] == "First National Bank"


def test_valid_file_has_state_transition_recorded(c):
    response = upload(c, VALID_CSV)
    data = response.json()
    transitions = data["state_transitions"]
    assert len(transitions) == 1
    assert transitions[0]["from_state"] == "PENDING"
    assert transitions[0]["to_state"] == "VALID"
    assert transitions[0]["trigger"] == "file_upload"


def test_valid_file_has_file_attempt_recorded(c):
    response = upload(c, VALID_CSV)
    data = response.json()
    assert len(data["file_attempts"]) == 1
    attempt = data["file_attempts"][0]
    assert attempt["validation_status"] == "VALID"
    assert attempt["attempt_number"] == 1
    assert attempt["validation_errors"] is None


def test_coverage_gap_returns_held_state(c):
    response = upload(c, MISSING_CREDIT_CSV)
    assert response.status_code == 201
    data = response.json()
    assert data["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert "credit" in data["coverage_gaps"]


def test_coverage_gap_file_attempt_has_coverage_gap_status(c):
    response = upload(c, MISSING_CREDIT_CSV)
    data = response.json()
    attempt = data["file_attempts"][0]
    assert attempt["validation_status"] == "COVERAGE_GAP"
    assert "credit" in attempt["coverage_gaps"]


def test_missing_columns_returns_rejected_state(c):
    response = upload(c, MISSING_COLUMNS_CSV)
    assert response.status_code == 201
    data = response.json()
    assert data["current_state"] == "REJECTED"


def test_rejected_file_has_validation_errors(c):
    response = upload(c, MISSING_COLUMNS_CSV)
    data = response.json()
    attempt = data["file_attempts"][0]
    assert attempt["validation_status"] == "REJECTED"
    assert attempt["validation_errors"] is not None
    assert len(attempt["validation_errors"]) > 0


def test_invalid_settlement_returns_rejected(c):
    response = upload(c, INVALID_SETTLEMENT_CSV)
    assert response.status_code == 201
    data = response.json()
    assert data["current_state"] == "REJECTED"


def test_non_csv_file_rejected_400(c):
    response = c.post(
        "/submissions",
        files={"file": ("test.txt", io.BytesIO(b"not a csv"), "text/plain")},
        data={"submission_date": "2026-12-17"},
    )
    assert response.status_code == 400


def test_simulated_now_equals_original_submitted_at_on_creation(c):
    response = upload(c, VALID_CSV)
    data = response.json()
    assert data["simulated_now"] == data["original_submitted_at"]


def test_deadlines_are_two_and_four_hours_after_submission(c):
    from datetime import datetime
    response = upload(c, VALID_CSV)
    data = response.json()
    submitted = datetime.fromisoformat(data["original_submitted_at"])
    two_hour = datetime.fromisoformat(data["two_hour_deadline"])
    four_hour = datetime.fromisoformat(data["four_hour_deadline"])
    assert abs((two_hour - submitted).total_seconds() - 7200) < 2
    assert abs((four_hour - submitted).total_seconds() - 14400) < 2


def test_resend_requested_false_on_creation(c):
    response = upload(c, VALID_CSV)
    data = response.json()
    assert data["resend_requested"] is False


# ── GET /submissions ──────────────────────────────────────────────────────────

def test_list_submissions_empty(c):
    response = c.get("/submissions")
    assert response.status_code == 200
    assert response.json() == []


def test_list_submissions_returns_uploaded(c):
    upload(c, VALID_CSV)
    upload(c, MISSING_CREDIT_CSV, filename="gap.csv", submission_date="2026-12-16")
    response = c.get("/submissions")
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_get_submission_by_id(c):
    post_response = upload(c, VALID_CSV)
    submission_id = post_response.json()["id"]
    get_response = c.get(f"/submissions/{submission_id}")
    assert get_response.status_code == 200
    assert get_response.json()["id"] == submission_id


def test_get_submission_not_found(c):
    response = c.get("/submissions/nonexistent-id")
    assert response.status_code == 404
