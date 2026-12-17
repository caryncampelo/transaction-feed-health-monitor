"""
State machine for the Transaction Feed Health Monitor.

All transition logic lives here. No transition logic exists elsewhere.

Phase 1: process_file_upload for initial submissions.
Phase 2: _create_customer_notification, process_customer_response,
         process_replacement_upload.
Phase 3 will add: advance_time.

Deadline rules (from design.md):
  Two-hour timeout fires ONLY when:
    state = HELD_AWAITING_CUSTOMER
    AND simulated_now >= two_hour_deadline
    AND resend_requested = False

  Four-hour escalation fires when:
    (state = HELD_AWAITING_CUSTOMER OR AWAITING_REPLACEMENT)
    AND resend_requested = True
    AND simulated_now >= four_hour_deadline
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from config import get_institution
from coverage import evaluate_coverage
from database import (
    FileAttempt,
    Notification,
    StateTransition,
    Submission,
    generate_uuid,
)
from validator import validate_file


# ── Allowed state transitions ─────────────────────────────────────────────────
ALLOWED_TRANSITIONS = {
    "PENDING": {"VALID", "REJECTED", "HELD_AWAITING_CUSTOMER"},
    "HELD_AWAITING_CUSTOMER": {
        "RELEASED_CONFIRMED",
        "AWAITING_REPLACEMENT",
        "RELEASED_TIMEOUT",
        "ESCALATED",
    },
    "AWAITING_REPLACEMENT": {
        "HELD_AWAITING_CUSTOMER",
        "AWAITING_REPLACEMENT",  # self-transition: bad/late-gap replacement
        "VALID",
        "ESCALATED",
    },
}

TERMINAL_STATES = {
    "VALID", "REJECTED", "RELEASED_CONFIRMED", "RELEASED_TIMEOUT", "ESCALATED"
}


class DuplicateSubmissionError(Exception):
    """Raised when an initial submission already exists for the institution and feed date."""

    def __init__(self, existing: Submission):
        self.existing = existing
        super().__init__(
            f"A submission for {existing.institution_name} on feed date "
            f"{existing.submission_date.isoformat()} already exists."
        )


def _assert_transition(from_state: str, to_state: str):
    allowed = ALLOWED_TRANSITIONS.get(from_state, set())
    if to_state not in allowed:
        raise ValueError(
            f"Invalid state transition: {from_state} -> {to_state}. "
            f"Allowed from {from_state}: {allowed}"
        )


def _write_transition(
    db: Session,
    submission: Submission,
    to_state: str,
    trigger: str,
    at: Optional[datetime] = None,
):
    """
    Write a state_transitions row and update submission.current_state.

    `at` defaults to submission.simulated_now. Time-triggered transitions pass the
    deadline that was crossed so history shows when the rule actually fired.
    """
    _assert_transition(submission.current_state, to_state)
    transition = StateTransition(
        id=generate_uuid(),
        submission_id=submission.id,
        from_state=submission.current_state,
        to_state=to_state,
        transitioned_at=at or submission.simulated_now,
        trigger=trigger,
    )
    db.add(transition)
    submission.current_state = to_state


def _create_customer_notification(db: Session, submission: Submission) -> Notification:
    """
    Create a new active CUSTOMER_COVERAGE_GAP notification.
    Deactivates any prior active notifications for this submission.
    Returns the new notification (its id is the customer response URL token).
    """
    # Deactivate all prior customer notifications for this submission
    db.query(Notification).filter(
        Notification.submission_id == submission.id,
        Notification.notification_type == "CUSTOMER_COVERAGE_GAP",
        Notification.is_active == True,
    ).update({"is_active": False})

    notification = Notification(
        id=generate_uuid(),
        submission_id=submission.id,
        notification_type="CUSTOMER_COVERAGE_GAP",
        created_at=submission.simulated_now,
        is_active=True,
    )
    db.add(notification)
    return notification


# ── Phase 1: initial file upload ──────────────────────────────────────────────

def _build_file_attempt(
    submission: Submission,
    attempt_number: int,
    filename: str,
    validation_result,
    coverage_result=None,
) -> FileAttempt:
    """Construct a FileAttempt record without adding it to the session."""
    if validation_result.status == "REJECTED":
        return FileAttempt(
            id=generate_uuid(),
            submission_id=submission.id,
            received_at=submission.simulated_now,
            attempt_number=attempt_number,
            file_name=filename,
            validation_status="REJECTED",
            validation_errors=[
                {
                    "check": e.check,
                    "message": e.message,
                    "row": e.row,
                    "field": e.field,
                    "value": e.value,
                }
                for e in validation_result.errors
            ],
            coverage_gaps=None,
        )

    has_gap = coverage_result and coverage_result.has_gap
    return FileAttempt(
        id=generate_uuid(),
        submission_id=submission.id,
        received_at=submission.simulated_now,
        attempt_number=attempt_number,
        file_name=filename,
        validation_status="COVERAGE_GAP" if has_gap else "VALID",
        validation_errors=None,
        coverage_gaps=coverage_result.missing_types if has_gap else None,
    )


def process_file_upload(
    db: Session,
    file_content: bytes,
    filename: str,
    submission_date: Optional[str] = None,
) -> Submission:
    """
    Process an initial file upload. Creates a new submission record.

    PENDING -> VALID             (passes validation, full coverage)
    PENDING -> REJECTED          (structural validation failure)
    PENDING -> HELD_AWAITING_CUSTOMER  (passes validation, coverage gap)
    """
    institution = get_institution()
    now = datetime.utcnow()

    if submission_date:
        from datetime import date
        sub_date = date.fromisoformat(submission_date)
    else:
        sub_date = now.date()

    # One authoritative initial submission per institution per feed date.
    # A REJECTED submission does not count: it is preserved for audit and the
    # institution may upload a corrected initial file for the same feed date.
    existing = (
        db.query(Submission)
        .filter(
            Submission.institution_id == institution.institution_id,
            Submission.submission_date == sub_date,
            Submission.current_state != "REJECTED",
        )
        .order_by(Submission.original_submitted_at)
        .first()
    )
    if existing:
        raise DuplicateSubmissionError(existing)

    submission = Submission(
        id=generate_uuid(),
        institution_id=institution.institution_id,
        institution_name=institution.name,
        submission_date=sub_date,
        original_submitted_at=now,
        current_state="PENDING",
        coverage_expectation=institution.coverage_expectation,
        coverage_gaps=None,
        two_hour_deadline=now + timedelta(hours=2),
        four_hour_deadline=now + timedelta(hours=4),
        simulated_now=now,
        resend_requested=False,
    )
    db.add(submission)
    db.flush()

    validation_result = validate_file(file_content, filename)

    if validation_result.status == "REJECTED":
        db.add(_build_file_attempt(submission, 1, filename, validation_result))
        _write_transition(db, submission, "REJECTED", "file_upload")
        db.commit()
        db.refresh(submission)
        return submission

    coverage_result = evaluate_coverage(
        validation_result.rows,
        institution.coverage_expectation,
    )

    db.add(_build_file_attempt(submission, 1, filename, validation_result, coverage_result))

    if coverage_result.has_gap:
        submission.coverage_gaps = coverage_result.missing_types
        _write_transition(db, submission, "HELD_AWAITING_CUSTOMER", "file_upload")
        _create_customer_notification(db, submission)
    else:
        submission.coverage_gaps = None
        _write_transition(db, submission, "VALID", "file_upload")

    db.commit()
    db.refresh(submission)
    return submission


# ── Phase 2: customer response ────────────────────────────────────────────────

def process_customer_response(
    db: Session,
    notification_id: str,
    action: str,  # "confirm" or "resend"
) -> Submission:
    """
    Apply a customer's response to an active coverage-gap notification.

    confirm -> HELD_AWAITING_CUSTOMER -> RELEASED_CONFIRMED
    resend  -> HELD_AWAITING_CUSTOMER -> AWAITING_REPLACEMENT
                                         (sets resend_requested = True)

    Raises ValueError if the notification is inactive or the submission
    is not in the expected state.
    """
    notification = db.query(Notification).filter(
        Notification.id == notification_id
    ).first()

    if not notification:
        raise ValueError("Notification not found.")
    if not notification.is_active:
        raise ValueError("This notification link is no longer active.")

    submission = db.query(Submission).filter(
        Submission.id == notification.submission_id
    ).first()

    if not submission:
        raise ValueError("Submission not found.")
    if submission.current_state != "HELD_AWAITING_CUSTOMER":
        raise ValueError(
            f"Submission is in state '{submission.current_state}', "
            "not HELD_AWAITING_CUSTOMER. No action available."
        )

    if action == "confirm":
        _write_transition(db, submission, "RELEASED_CONFIRMED", "customer_confirmed")
        notification.is_active = False

    elif action == "resend":
        submission.resend_requested = True
        _write_transition(db, submission, "AWAITING_REPLACEMENT", "customer_resend_requested")
        notification.is_active = False

    else:
        raise ValueError(f"Unknown action '{action}'. Must be 'confirm' or 'resend'.")

    db.commit()
    db.refresh(submission)
    return submission


# ── Phase 2: replacement file upload ─────────────────────────────────────────

def process_replacement_upload(
    db: Session,
    submission_id: str,
    file_content: bytes,
    filename: str,
) -> Submission:
    """
    Process a replacement file upload for a submission in AWAITING_REPLACEMENT.

    Applies REQ-STATE-03 ordered rules:
      1. Invalid replacement  -> record rejection, stay in AWAITING_REPLACEMENT
      2. Valid, full coverage -> VALID
      3. Valid, gap, before 2h deadline -> HELD_AWAITING_CUSTOMER + new notification
      4. Valid, gap, after 2h deadline  -> stay in AWAITING_REPLACEMENT, no notification

    All deadline checks use submission.simulated_now.
    """
    institution = get_institution()

    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if not submission:
        raise ValueError("Submission not found.")
    if submission.current_state != "AWAITING_REPLACEMENT":
        raise ValueError(
            f"Submission is in state '{submission.current_state}'. "
            "Replacement files can only be submitted when awaiting replacement."
        )

    # Determine attempt number
    attempt_count = db.query(FileAttempt).filter(
        FileAttempt.submission_id == submission_id
    ).count()
    attempt_number = attempt_count + 1

    validation_result = validate_file(file_content, filename)

    # Rule 1: structural failure — record and stay put
    if validation_result.status == "REJECTED":
        db.add(_build_file_attempt(submission, attempt_number, filename, validation_result))
        # Self-transition to log the attempt, same state
        _write_transition(db, submission, "AWAITING_REPLACEMENT", "replacement_upload_rejected")
        db.commit()
        db.refresh(submission)
        return submission

    coverage_result = evaluate_coverage(
        validation_result.rows,
        institution.coverage_expectation,
    )

    db.add(_build_file_attempt(submission, attempt_number, filename, validation_result, coverage_result))

    if not coverage_result.has_gap:
        # Rule 2: valid with full coverage
        submission.coverage_gaps = None
        _write_transition(db, submission, "VALID", "replacement_upload")

    else:
        # Rules 3 & 4: valid but has a gap — deadline determines next state
        submission.coverage_gaps = coverage_result.missing_types
        before_two_hour = submission.simulated_now < submission.two_hour_deadline

        if before_two_hour:
            # Rule 3: still within two-hour window — notify customer again
            _write_transition(db, submission, "HELD_AWAITING_CUSTOMER", "replacement_upload")
            _create_customer_notification(db, submission)
        else:
            # Rule 4: past two-hour window — stay in AWAITING_REPLACEMENT, no notification
            _write_transition(
                db, submission, "AWAITING_REPLACEMENT", "replacement_upload_late_gap"
            )

    db.commit()
    db.refresh(submission)
    return submission


# ── Phase 3: simulated time advancement ──────────────────────────────────────

def _deactivate_customer_notifications(db: Session, submission: Submission):
    db.query(Notification).filter(
        Notification.submission_id == submission.id,
        Notification.notification_type == "CUSTOMER_COVERAGE_GAP",
        Notification.is_active == True,
    ).update({"is_active": False})


def advance_time(db: Session, submission_id: str, minutes: int) -> Submission:
    """
    Advance a submission's simulated clock and apply time-triggered transitions.

    This is the complete and exhaustive set of time-triggered transitions:

      Rule 1 (two-hour timeout):
        state = HELD_AWAITING_CUSTOMER
        AND simulated_now >= two_hour_deadline
        AND resend_requested = False
        -> RELEASED_TIMEOUT (+ customer follow-up notification)

      Rule 2 (four-hour escalation):
        state IN (HELD_AWAITING_CUSTOMER, AWAITING_REPLACEMENT)
        AND resend_requested = True
        AND simulated_now >= four_hour_deadline
        -> ESCALATED (+ internal escalation notification, never auto-released)

    When a jump crosses a deadline, the transition and its notification are recorded
    at that deadline, while simulated_now stays at the end of the jump.

    resend_requested is never reset, so once a resend has been requested the
    two-hour timeout can never fire, whichever held state the submission is in.
    The two rules are mutually exclusive on resend_requested.

    Raises LookupError if the submission does not exist, ValueError for invalid
    minutes or a submission already in a terminal state.
    """
    if minutes <= 0:
        raise ValueError("Minutes must be greater than zero.")

    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if not submission:
        raise LookupError("Submission not found.")

    if submission.current_state in TERMINAL_STATES:
        raise ValueError(
            f"Submission is in terminal state '{submission.current_state}'. "
            "No deadlines are active."
        )

    submission.simulated_now = submission.simulated_now + timedelta(minutes=minutes)
    now = submission.simulated_now
    state = submission.current_state

    if (
        state == "HELD_AWAITING_CUSTOMER"
        and not submission.resend_requested
        and now >= submission.two_hour_deadline
    ):
        fired_at = submission.two_hour_deadline
        _write_transition(
            db, submission, "RELEASED_TIMEOUT", "time_advanced_timeout", at=fired_at
        )
        _deactivate_customer_notifications(db, submission)
        db.add(Notification(
            id=generate_uuid(),
            submission_id=submission.id,
            notification_type="CUSTOMER_TIMEOUT_RELEASE",
            created_at=fired_at,
            is_active=True,
        ))

    elif (
        state in ("HELD_AWAITING_CUSTOMER", "AWAITING_REPLACEMENT")
        and submission.resend_requested
        and now >= submission.four_hour_deadline
    ):
        fired_at = submission.four_hour_deadline
        _write_transition(
            db, submission, "ESCALATED", "time_advanced_escalation", at=fired_at
        )
        _deactivate_customer_notifications(db, submission)
        db.add(Notification(
            id=generate_uuid(),
            submission_id=submission.id,
            notification_type="INTERNAL_ESCALATION",
            created_at=fired_at,
            is_active=True,
        ))

    db.commit()
    db.refresh(submission)
    return submission
