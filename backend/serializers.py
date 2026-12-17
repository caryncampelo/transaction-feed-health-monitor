"""
Shared serialization of submissions for the internal API.
"""

from sqlalchemy.orm import Session

from database import FileAttempt, Notification, StateTransition, Submission


def _fmt_utc(dt) -> str:
    return dt.strftime("%Y-%m-%d %H:%M UTC")


def notification_message(notification: Notification, submission: Submission):
    """
    Human-readable content for simulated notifications that have no action link.
    Returns None for coverage-gap notifications (the customer page is their content).
    """
    gaps = ", ".join(submission.coverage_gaps) if submission.coverage_gaps else "none recorded"

    if notification.notification_type == "CUSTOMER_TIMEOUT_RELEASE":
        return (
            f"No response was received by the response deadline "
            f"({_fmt_utc(submission.two_hour_deadline)}). The {submission.institution_name} file "
            f"for feed date {submission.submission_date.isoformat()} was released for downstream "
            f"processing with limited coverage (missing: {gaps}). Downstream results may reflect "
            f"incomplete data. Please include the missing transaction type in your next daily upload."
        )

    if notification.notification_type == "INTERNAL_ESCALATION":
        return (
            f"{submission.institution_name}, feed date {submission.submission_date.isoformat()}, "
            f"originally received {_fmt_utc(submission.original_submitted_at)}. A resend was "
            f"requested and remained unresolved at the escalation deadline "
            f"({_fmt_utc(submission.four_hour_deadline)}). Coverage gap: {gaps}. "
            f"The file has not been released. Manual resolution required."
        )

    return None


def serialize_submission(submission: Submission, db: Session) -> dict:
    attempts = (
        db.query(FileAttempt)
        .filter(FileAttempt.submission_id == submission.id)
        .order_by(FileAttempt.attempt_number)
        .all()
    )
    transitions = (
        db.query(StateTransition)
        .filter(StateTransition.submission_id == submission.id)
        .order_by(StateTransition.transitioned_at)
        .all()
    )
    notifications = (
        db.query(Notification)
        .filter(Notification.submission_id == submission.id)
        .order_by(Notification.created_at)
        .all()
    )

    return {
        "id": submission.id,
        "institution_id": submission.institution_id,
        "institution_name": submission.institution_name,
        "submission_date": submission.submission_date.isoformat(),
        "original_submitted_at": submission.original_submitted_at.isoformat(),
        "current_state": submission.current_state,
        "coverage_expectation": submission.coverage_expectation,
        "coverage_gaps": submission.coverage_gaps,
        "two_hour_deadline": submission.two_hour_deadline.isoformat(),
        "four_hour_deadline": submission.four_hour_deadline.isoformat(),
        "simulated_now": submission.simulated_now.isoformat(),
        "resend_requested": submission.resend_requested,
        "file_attempts": [
            {
                "id": a.id,
                "attempt_number": a.attempt_number,
                # Attempt 1 is the initial upload; every later attempt is a replacement.
                "attempt_type": "INITIAL" if a.attempt_number == 1 else "REPLACEMENT",
                "file_name": a.file_name,
                "received_at": a.received_at.isoformat(),
                "validation_status": a.validation_status,
                "validation_errors": a.validation_errors,
                "coverage_gaps": a.coverage_gaps,
            }
            for a in attempts
        ],
        "state_transitions": [
            {
                "from_state": t.from_state,
                "to_state": t.to_state,
                "transitioned_at": t.transitioned_at.isoformat(),
                "trigger": t.trigger,
            }
            for t in transitions
        ],
        "notifications": [
            {
                "id": n.id,
                "notification_type": n.notification_type,
                "created_at": n.created_at.isoformat(),
                "is_active": n.is_active,
                "message": notification_message(n, submission),
            }
            for n in notifications
        ],
    }
