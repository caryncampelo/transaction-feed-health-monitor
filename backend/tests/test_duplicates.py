"""
One authoritative initial submission per institution per feed date.
Replacements continue to flow through the resend workflow.
"""

import io

VALID_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_002,2500.00,2026-12-17,PAYROLL,txn_002,savings,credit,acct_002,,personal
"""

MISSING_CREDIT_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
"""

MISSING_COLUMNS_CSV = b"""uid,amountnum,date
user_001,45.99,2026-12-17
"""


def upload(c, csv_bytes, date="2026-12-17", filename="test.csv"):
    return c.post(
        "/submissions",
        files={"file": (filename, io.BytesIO(csv_bytes), "text/csv")},
        data={"submission_date": date},
    )


def test_second_initial_submission_same_feed_date_is_rejected_with_409(c):
    first = upload(c, VALID_CSV)
    assert first.status_code == 201
    second = upload(c, VALID_CSV)
    assert second.status_code == 409


def test_conflict_error_points_to_existing_submission(c):
    first = upload(c, MISSING_CREDIT_CSV).json()
    detail = upload(c, VALID_CSV).json()["detail"]
    assert detail["existing_submission_id"] == first["id"]
    assert detail["existing_state"] == "HELD_AWAITING_CUSTOMER"
    assert "2026-12-17" in detail["message"]
    assert "resend workflow" in detail["message"]


def test_duplicate_does_not_create_a_second_submission(c):
    upload(c, VALID_CSV)
    upload(c, VALID_CSV)
    assert len(c.get("/submissions").json()) == 1


def test_different_feed_date_is_allowed(c):
    assert upload(c, VALID_CSV, date="2026-12-17").status_code == 201
    assert upload(c, VALID_CSV, date="2026-12-18").status_code == 201


# ── Rejected initial files may be corrected; the rejected record is preserved ──

def test_corrected_initial_upload_allowed_after_rejection(c):
    first = upload(c, MISSING_COLUMNS_CSV)
    assert first.json()["current_state"] == "REJECTED"
    second = upload(c, VALID_CSV)
    assert second.status_code == 201
    assert second.json()["current_state"] == "VALID"


def test_rejected_record_is_preserved_after_corrected_upload(c):
    rejected = upload(c, MISSING_COLUMNS_CSV).json()
    corrected = upload(c, VALID_CSV).json()
    assert corrected["id"] != rejected["id"]

    all_subs = {s["id"]: s for s in c.get("/submissions").json()}
    assert len(all_subs) == 2
    kept = all_subs[rejected["id"]]
    assert kept["current_state"] == "REJECTED"
    assert kept["file_attempts"][0]["validation_errors"]  # errors still on record


def test_corrected_upload_gets_its_own_deadlines(c):
    rejected = upload(c, MISSING_COLUMNS_CSV).json()
    corrected = upload(c, MISSING_CREDIT_CSV).json()
    assert corrected["original_submitted_at"] >= rejected["original_submitted_at"]
    assert corrected["current_state"] == "HELD_AWAITING_CUSTOMER"


def test_duplicate_after_corrected_upload_points_to_corrected_submission(c):
    rejected = upload(c, MISSING_COLUMNS_CSV).json()
    corrected = upload(c, MISSING_CREDIT_CSV).json()
    third = upload(c, VALID_CSV)
    assert third.status_code == 409
    detail = third.json()["detail"]
    assert detail["existing_submission_id"] == corrected["id"]
    assert detail["existing_submission_id"] != rejected["id"]


def test_repeated_rejections_each_allow_another_attempt(c):
    assert upload(c, MISSING_COLUMNS_CSV).json()["current_state"] == "REJECTED"
    assert upload(c, MISSING_COLUMNS_CSV).json()["current_state"] == "REJECTED"
    assert upload(c, VALID_CSV).status_code == 201
    assert len(c.get("/submissions").json()) == 3


def test_replacement_still_works_through_resend_workflow(c):
    first = upload(c, MISSING_CREDIT_CSV).json()
    notif = next(n for n in first["notifications"] if n["is_active"])
    c.post(f"/respond/{notif['id']}", json={"action": "resend"})

    # An initial upload for the same date is blocked...
    assert upload(c, VALID_CSV).status_code == 409

    # ...but the replacement endpoint on the existing submission works.
    resp = c.post(
        f"/submissions/{first['id']}/replacement",
        files={"file": ("fix.csv", io.BytesIO(VALID_CSV), "text/csv")},
    )
    assert resp.status_code == 200
    assert resp.json()["current_state"] == "VALID"
