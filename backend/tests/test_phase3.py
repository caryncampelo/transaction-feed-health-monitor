"""
Phase 3 tests: simulated time advancement, two-hour timeout, four-hour escalation,
and the resend_requested protection that stops an earlier resend from ever
triggering an automatic two-hour release.
"""

import io
from datetime import datetime

VALID_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_002,2500.00,2026-12-17,PAYROLL,txn_002,savings,credit,acct_002,,personal
"""

MISSING_CREDIT_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY,txn_001,checking,debit,acct_001,,personal
user_003,89.00,2026-12-17,AMAZON,txn_003,checking,debit,acct_003,,personal
"""

INVALID_CSV = b"""uid,amountnum,date
user_001,45.99,2026-12-17
"""


# ── helpers ───────────────────────────────────────────────────────────────────

def upload(c, csv_bytes, date="2026-12-17"):
    return c.post(
        "/submissions",
        files={"file": ("f.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"submission_date": date},
    ).json()


def replace(c, sub_id, csv_bytes):
    return c.post(
        f"/submissions/{sub_id}/replacement",
        files={"file": ("r.csv", io.BytesIO(csv_bytes), "text/csv")},
    )


def advance(c, sub_id, minutes):
    return c.post(f"/submissions/{sub_id}/advance-time", json={"minutes": minutes})


def active_notification_id(sub):
    return next(
        (n["id"] for n in sub["notifications"]
         if n["is_active"] and n["notification_type"] == "CUSTOMER_COVERAGE_GAP"),
        None,
    )


def types(sub):
    return [n["notification_type"] for n in sub["notifications"]]


def held_after_resend_with_early_gap_replacement(c):
    """Gap file -> customer resend -> gap replacement before 2h -> HELD again."""
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    held = replace(c, sub["id"], MISSING_CREDIT_CSV).json()
    assert held["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert held["resend_requested"] is True
    return held


# ── time advancement basics ───────────────────────────────────────────────────

def test_advance_time_moves_simulated_now(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    before = datetime.fromisoformat(sub["simulated_now"])
    after = datetime.fromisoformat(advance(c, sub["id"], 30).json()["simulated_now"])
    assert (after - before).total_seconds() == 30 * 60


def test_advance_time_does_not_change_original_timestamp_or_deadlines(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 90).json()
    assert out["original_submitted_at"] == sub["original_submitted_at"]
    assert out["two_hour_deadline"] == sub["two_hour_deadline"]
    assert out["four_hour_deadline"] == sub["four_hour_deadline"]


def test_advance_before_two_hours_changes_no_state(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 119).json()
    assert out["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert "CUSTOMER_TIMEOUT_RELEASE" not in types(out)


def test_advance_time_validation(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    assert advance(c, sub["id"], 0).status_code == 422
    assert advance(c, sub["id"], -5).status_code == 422
    assert advance(c, sub["id"], 24 * 60 + 1).status_code == 422
    assert advance(c, "no-such-id", 30).status_code == 404


def test_advance_time_rejected_for_terminal_states(c):
    valid = upload(c, VALID_CSV, date="2026-12-10")
    assert advance(c, valid["id"], 30).status_code == 400

    rejected = upload(c, INVALID_CSV, date="2026-12-11")
    assert advance(c, rejected["id"], 30).status_code == 400


# ── Rule 1: two-hour timeout (no resend) ──────────────────────────────────────

def test_two_hour_timeout_releases_when_no_resend_requested(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 120).json()
    assert out["current_state"] == "RELEASED_TIMEOUT"


def test_timeout_boundary_is_inclusive(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    assert advance(c, sub["id"], 119).json()["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert advance(c, sub["id"], 1).json()["current_state"] == "RELEASED_TIMEOUT"


def test_timeout_creates_customer_followup_notification(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 120).json()
    followups = [n for n in out["notifications"] if n["notification_type"] == "CUSTOMER_TIMEOUT_RELEASE"]
    assert len(followups) == 1
    msg = followups[0]["message"]
    assert "limited coverage" in msg
    assert "incomplete data" in msg
    assert "next daily upload" in msg


def test_timeout_transition_logged_with_simulated_time(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 120).json()
    last = out["state_transitions"][-1]
    assert last["from_state"] == "HELD_AWAITING_CUSTOMER"
    assert last["to_state"] == "RELEASED_TIMEOUT"
    assert last["trigger"] == "time_advanced_timeout"
    assert last["transitioned_at"] == out["simulated_now"]


def test_timeout_deactivates_customer_link_and_page_is_read_only(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    notif_id = active_notification_id(sub)
    advance(c, sub["id"], 120)

    page = c.get(f"/respond/{notif_id}").json()
    assert page["is_active"] is False
    assert page["submission"]["current_state"] == "RELEASED_TIMEOUT"

    # No action possible on the stale link
    assert c.post(f"/respond/{notif_id}", json={"action": "confirm"}).status_code == 400


def test_single_large_jump_without_resend_times_out_not_escalates(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 300).json()
    assert out["current_state"] == "RELEASED_TIMEOUT"
    assert "INTERNAL_ESCALATION" not in types(out)


# ── Rule 2: four-hour escalation (resend requested) ───────────────────────────

def test_resend_then_two_hours_does_not_release(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    out = advance(c, sub["id"], 120).json()
    assert out["current_state"] == "AWAITING_REPLACEMENT"
    assert "CUSTOMER_TIMEOUT_RELEASE" not in types(out)


def test_resend_then_four_hours_escalates_from_awaiting_replacement(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    advance(c, sub["id"], 120)
    out = advance(c, sub["id"], 120).json()
    assert out["current_state"] == "ESCALATED"
    assert out["state_transitions"][-1]["from_state"] == "AWAITING_REPLACEMENT"


def test_escalation_creates_internal_notification_and_does_not_release(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    out = advance(c, sub["id"], 240).json()
    assert out["current_state"] == "ESCALATED"
    internal = [n for n in out["notifications"] if n["notification_type"] == "INTERNAL_ESCALATION"]
    assert len(internal) == 1
    msg = internal[0]["message"]
    assert "First National Bank" in msg
    assert "2026-12-17" in msg
    assert "originally received" in msg
    assert "has not been released" in msg
    # Never auto-released
    assert out["current_state"] not in ("RELEASED_TIMEOUT", "RELEASED_CONFIRMED", "VALID")
    assert "CUSTOMER_TIMEOUT_RELEASE" not in types(out)


def test_escalation_boundary_is_inclusive(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    assert advance(c, sub["id"], 239).json()["current_state"] == "AWAITING_REPLACEMENT"
    assert advance(c, sub["id"], 1).json()["current_state"] == "ESCALATED"


def test_replacement_rejected_after_escalation(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    advance(c, sub["id"], 240)
    assert replace(c, sub["id"], VALID_CSV).status_code == 400


# ── The resend timeout protection (core Phase 3 requirement) ──────────────────

def test_early_gap_replacement_returns_to_held_but_two_hour_mark_does_not_release(c):
    """
    Resend requested, gap replacement at <2h puts the submission back in
    HELD_AWAITING_CUSTOMER. Reaching the two-hour mark must NOT release it.
    """
    held = held_after_resend_with_early_gap_replacement(c)
    out = advance(c, held["id"], 120).json()
    assert out["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert "CUSTOMER_TIMEOUT_RELEASE" not in types(out)


def test_early_gap_replacement_then_four_hours_escalates_from_held(c):
    """The stuck-state case: HELD + resend_requested must still escalate at 4h."""
    held = held_after_resend_with_early_gap_replacement(c)
    advance(c, held["id"], 120)
    out = advance(c, held["id"], 120).json()
    assert out["current_state"] == "ESCALATED"
    assert out["state_transitions"][-1]["from_state"] == "HELD_AWAITING_CUSTOMER"
    assert "CUSTOMER_TIMEOUT_RELEASE" not in types(out)
    assert "INTERNAL_ESCALATION" in types(out)


def test_early_gap_replacement_single_jump_to_four_hours_escalates(c):
    held = held_after_resend_with_early_gap_replacement(c)
    out = advance(c, held["id"], 240).json()
    assert out["current_state"] == "ESCALATED"
    assert "CUSTOMER_TIMEOUT_RELEASE" not in types(out)


def test_escalation_deactivates_active_customer_link(c):
    held = held_after_resend_with_early_gap_replacement(c)
    notif_id = active_notification_id(held)
    advance(c, held["id"], 240)
    page = c.get(f"/respond/{notif_id}").json()
    assert page["is_active"] is False
    assert page["submission"]["current_state"] == "ESCALATED"


def test_customer_can_still_confirm_in_held_state_before_escalation(c):
    held = held_after_resend_with_early_gap_replacement(c)
    advance(c, held["id"], 150)  # past 2h, before 4h
    resp = c.post(f"/respond/{active_notification_id(held)}", json={"action": "confirm"})
    assert resp.status_code == 200
    assert resp.json()["submission"]["current_state"] == "RELEASED_CONFIRMED"


def test_late_gap_replacement_after_advancing_stays_awaiting_then_escalates(c):
    """Rule 4 via the real time controls rather than a DB edit."""
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    advance(c, sub["id"], 150)

    late = replace(c, sub["id"], MISSING_CREDIT_CSV).json()
    assert late["current_state"] == "AWAITING_REPLACEMENT"
    assert active_notification_id(late) is None

    out = advance(c, sub["id"], 90).json()
    assert out["current_state"] == "ESCALATED"


def test_valid_replacement_before_deadlines_still_resolves_after_time_advanced(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    advance(c, sub["id"], 200)  # past 2h, before 4h
    out = replace(c, sub["id"], VALID_CSV).json()
    assert out["current_state"] == "VALID"


# ── Transitions are recorded at the deadline crossed, not at the end of the jump ──

def test_timeout_recorded_at_deadline_when_jump_overshoots(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 300).json()
    last = out["state_transitions"][-1]
    assert last["to_state"] == "RELEASED_TIMEOUT"
    assert last["transitioned_at"] == sub["two_hour_deadline"]
    # simulated_now still reflects the full jump
    start = datetime.fromisoformat(sub["simulated_now"])
    assert (datetime.fromisoformat(out["simulated_now"]) - start).total_seconds() == 300 * 60


def test_timeout_notification_created_at_deadline(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    out = advance(c, sub["id"], 300).json()
    followup = next(n for n in out["notifications"] if n["notification_type"] == "CUSTOMER_TIMEOUT_RELEASE")
    assert followup["created_at"] == sub["two_hour_deadline"]


def test_escalation_recorded_at_four_hour_deadline_when_jump_overshoots(c):
    sub = upload(c, MISSING_CREDIT_CSV)
    c.post(f"/respond/{active_notification_id(sub)}", json={"action": "resend"})
    out = advance(c, sub["id"], 360).json()
    last = out["state_transitions"][-1]
    assert last["to_state"] == "ESCALATED"
    assert last["transitioned_at"] == sub["four_hour_deadline"]
    internal = next(n for n in out["notifications"] if n["notification_type"] == "INTERNAL_ESCALATION")
    assert internal["created_at"] == sub["four_hour_deadline"]
    start = datetime.fromisoformat(sub["simulated_now"])
    assert (datetime.fromisoformat(out["simulated_now"]) - start).total_seconds() == 360 * 60


def test_history_stays_chronological_after_overshoot(c):
    held = held_after_resend_with_early_gap_replacement(c)
    out = advance(c, held["id"], 600).json()
    times = [t["transitioned_at"] for t in out["state_transitions"]]
    assert times == sorted(times)
