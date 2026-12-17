"""
Phase 2 integration tests: customer response loop and replacement workflow.

Covers:
  - Notification creation on HELD_AWAITING_CUSTOMER
  - Customer confirm -> RELEASED_CONFIRMED
  - Customer resend -> AWAITING_REPLACEMENT (resend_requested = True)
  - GET /respond/{id} returns correct page data
  - POST /respond/{id} applies actions correctly
  - Inactive notification rejected
  - Replacement: valid full coverage -> VALID
  - Replacement: structurally invalid -> stays AWAITING_REPLACEMENT, errors recorded
  - Replacement: coverage gap before 2h -> HELD_AWAITING_CUSTOMER, new active notification
  - Replacement: coverage gap after 2h -> stays AWAITING_REPLACEMENT, no new notification
  - Old notification link shows inactive after resend

Database setup and fixtures are provided by conftest.py.
"""

import io
import pytest
from datetime import timedelta

from database import Submission
from tests.conftest import TestingSessionLocal


# ── CSV fixtures ──────────────────────────────────────────────────────────────

VALID_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_002,2500.00,2026-12-17,PAYROLL,txn_002,savings,credit,acct_002,,personal
"""

MISSING_CREDIT_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_003,89.00,2026-12-17,AMAZON,txn_003,checking,debit,acct_003,,personal
"""

INVALID_CSV = b"""uid,amountnum,date,original_description,accountType,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,checking,acct_001,,personal
"""


def upload(c, csv_bytes, filename="test.csv", date="2026-12-17"):
    return c.post(
        "/submissions",
        files={"file": (filename, io.BytesIO(csv_bytes), "text/csv")},
        data={"submission_date": date},
    )


def upload_replacement(c, submission_id, csv_bytes, filename="replacement.csv"):
    return c.post(
        f"/submissions/{submission_id}/replacement",
        files={"file": (filename, io.BytesIO(csv_bytes), "text/csv")},
    )


def get_active_notification_id(submission_data):
    for n in submission_data.get("notifications", []):
        if n["is_active"] and n["notification_type"] == "CUSTOMER_COVERAGE_GAP":
            return n["id"]
    return None


# ── Notification creation ─────────────────────────────────────────────────────

def test_held_submission_has_active_notification(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    assert data["current_state"] == "HELD_AWAITING_CUSTOMER"
    notif_id = get_active_notification_id(data)
    assert notif_id is not None


def test_notification_get_returns_correct_data(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)

    resp = c.get(f"/respond/{notif_id}")
    assert resp.status_code == 200
    page = resp.json()
    assert page["is_active"] is True
    assert page["submission"]["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert "credit" in page["submission"]["coverage_gaps"]
    assert page["submission"]["institution_name"] == "First National Bank"


def test_notification_not_found_returns_404(c):
    resp = c.get("/respond/nonexistent-id")
    assert resp.status_code == 404


# ── Customer confirm ──────────────────────────────────────────────────────────

def test_customer_confirm_transitions_to_released_confirmed(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)

    resp = c.post(f"/respond/{notif_id}", json={"action": "confirm"})
    assert resp.status_code == 200
    assert resp.json()["submission"]["current_state"] == "RELEASED_CONFIRMED"


def test_customer_confirm_deactivates_notification(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)

    c.post(f"/respond/{notif_id}", json={"action": "confirm"})

    resp = c.get(f"/respond/{notif_id}")
    assert resp.json()["is_active"] is False


def test_confirmed_submission_link_shows_read_only(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "confirm"})

    # Re-fetching the same link: notification is inactive, state is terminal
    resp = c.get(f"/respond/{notif_id}")
    page = resp.json()
    assert page["is_active"] is False
    assert page["submission"]["current_state"] == "RELEASED_CONFIRMED"


# ── Customer resend ───────────────────────────────────────────────────────────

def test_customer_resend_transitions_to_awaiting_replacement(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)

    resp = c.post(f"/respond/{notif_id}", json={"action": "resend"})
    assert resp.status_code == 200
    assert resp.json()["submission"]["current_state"] == "AWAITING_REPLACEMENT"


def test_customer_resend_sets_resend_requested_true(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)

    resp = c.post(f"/respond/{notif_id}", json={"action": "resend"})
    assert resp.json()["submission"]["resend_requested"] is True


def test_customer_resend_deactivates_notification(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    resp = c.get(f"/respond/{notif_id}")
    assert resp.json()["is_active"] is False


def test_stale_link_after_resend_shows_awaiting_replacement(c):
    """Old notification link accessed after resend shows AWAITING_REPLACEMENT state."""
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    resp = c.get(f"/respond/{notif_id}")
    page = resp.json()
    assert page["is_active"] is False
    assert page["submission"]["current_state"] == "AWAITING_REPLACEMENT"


# ── Inactive notification guard ───────────────────────────────────────────────

def test_inactive_notification_action_rejected(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "confirm"})

    # Try to act on the now-inactive notification
    resp = c.post(f"/respond/{notif_id}", json={"action": "confirm"})
    assert resp.status_code == 400


def test_invalid_action_rejected(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    resp = c.post(f"/respond/{notif_id}", json={"action": "banana"})
    assert resp.status_code == 400


# ── Replacement: valid full coverage -> VALID ─────────────────────────────────

def test_valid_replacement_transitions_to_valid(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    sub_id = data["id"]
    resp = upload_replacement(c, sub_id, VALID_CSV)
    assert resp.status_code == 200
    assert resp.json()["current_state"] == "VALID"


def test_valid_replacement_records_attempt_number_2(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    resp = upload_replacement(c, data["id"], VALID_CSV)
    attempts = resp.json()["file_attempts"]
    assert len(attempts) == 2
    assert attempts[1]["attempt_number"] == 2
    assert attempts[1]["validation_status"] == "VALID"


# ── Replacement: structurally invalid -> stays AWAITING_REPLACEMENT ───────────

def test_invalid_replacement_stays_awaiting_replacement(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    resp = upload_replacement(c, data["id"], INVALID_CSV)
    assert resp.status_code == 200
    assert resp.json()["current_state"] == "AWAITING_REPLACEMENT"


def test_invalid_replacement_records_errors(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    resp = upload_replacement(c, data["id"], INVALID_CSV)
    attempts = resp.json()["file_attempts"]
    rejected = [a for a in attempts if a["validation_status"] == "REJECTED"]
    assert len(rejected) == 1
    assert rejected[0]["validation_errors"] is not None


def test_valid_replacement_accepted_after_invalid_replacement(c):
    """A valid replacement can follow a rejected one."""
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})
    sub_id = data["id"]

    upload_replacement(c, sub_id, INVALID_CSV)
    resp = upload_replacement(c, sub_id, VALID_CSV)
    assert resp.json()["current_state"] == "VALID"


# ── Replacement: coverage gap before 2h -> HELD_AWAITING_CUSTOMER ────────────

def test_gap_replacement_before_2h_returns_to_held(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})

    # simulated_now = original_submitted_at, so we're before the 2h deadline
    resp = upload_replacement(c, data["id"], MISSING_CREDIT_CSV, "replacement.csv")
    assert resp.status_code == 200
    assert resp.json()["current_state"] == "HELD_AWAITING_CUSTOMER"


def test_gap_replacement_before_2h_creates_new_active_notification(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    old_notif_id = get_active_notification_id(data)
    c.post(f"/respond/{old_notif_id}", json={"action": "resend"})

    resp = upload_replacement(c, data["id"], MISSING_CREDIT_CSV, "replacement.csv")
    new_notif_id = get_active_notification_id(resp.json())
    assert new_notif_id is not None
    assert new_notif_id != old_notif_id


def test_old_notification_inactive_after_new_one_created(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    old_notif_id = get_active_notification_id(data)
    c.post(f"/respond/{old_notif_id}", json={"action": "resend"})
    upload_replacement(c, data["id"], MISSING_CREDIT_CSV, "replacement.csv")

    resp = c.get(f"/respond/{old_notif_id}")
    assert resp.json()["is_active"] is False


# ── Replacement: coverage gap after 2h -> stays AWAITING_REPLACEMENT ─────────

def test_gap_replacement_after_2h_stays_awaiting_replacement(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})
    sub_id = data["id"]

    # Manually push simulated_now past the 2h deadline
    db = TestingSessionLocal()
    try:
        sub = db.query(Submission).filter(Submission.id == sub_id).first()
        sub.simulated_now = sub.two_hour_deadline + timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    resp = upload_replacement(c, sub_id, MISSING_CREDIT_CSV, "late.csv")
    assert resp.json()["current_state"] == "AWAITING_REPLACEMENT"


def test_gap_replacement_after_2h_no_new_notification(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    notif_id = get_active_notification_id(data)
    c.post(f"/respond/{notif_id}", json={"action": "resend"})
    sub_id = data["id"]

    db = TestingSessionLocal()
    try:
        sub = db.query(Submission).filter(Submission.id == sub_id).first()
        sub.simulated_now = sub.two_hour_deadline + timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    resp = upload_replacement(c, sub_id, MISSING_CREDIT_CSV, "late.csv")
    # No active CUSTOMER_COVERAGE_GAP notification after late gap replacement
    new_notif_id = get_active_notification_id(resp.json())
    assert new_notif_id is None


# ── Replacement on wrong state ────────────────────────────────────────────────

def test_replacement_on_valid_submission_rejected(c):
    data = upload(c, VALID_CSV).json()
    resp = upload_replacement(c, data["id"], VALID_CSV)
    assert resp.status_code == 400


def test_replacement_on_held_submission_rejected(c):
    """Replacement endpoint requires AWAITING_REPLACEMENT specifically."""
    data = upload(c, MISSING_CREDIT_CSV).json()
    resp = upload_replacement(c, data["id"], VALID_CSV)
    assert resp.status_code == 400


# ── File attempt history: initial vs replacement ──────────────────────────────

def test_attempts_are_labelled_initial_then_replacement(c):
    data = upload(c, MISSING_CREDIT_CSV).json()
    c.post(f"/respond/{get_active_notification_id(data)}", json={"action": "resend"})
    upload_replacement(c, data["id"], INVALID_CSV, "bad.csv")
    out = upload_replacement(c, data["id"], VALID_CSV, "good.csv").json()

    assert [a["attempt_type"] for a in out["file_attempts"]] == [
        "INITIAL", "REPLACEMENT", "REPLACEMENT"
    ]
    assert [a["attempt_number"] for a in out["file_attempts"]] == [1, 2, 3]


def test_same_file_submitted_twice_stays_visible_as_two_attempts(c):
    """The initial upload and an identical replacement are separate, distinguishable records."""
    data = upload(c, MISSING_CREDIT_CSV, "feed.csv").json()
    c.post(f"/respond/{get_active_notification_id(data)}", json={"action": "resend"})
    out = upload_replacement(c, data["id"], MISSING_CREDIT_CSV, "feed.csv").json()

    attempts = out["file_attempts"]
    assert len(attempts) == 2
    assert attempts[0]["file_name"] == attempts[1]["file_name"] == "feed.csv"
    assert attempts[0]["id"] != attempts[1]["id"]
    assert [a["attempt_type"] for a in attempts] == ["INITIAL", "REPLACEMENT"]
