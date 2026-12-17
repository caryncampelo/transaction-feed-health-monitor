"""
Customer router: notification response page data and action submission.

GET  /respond/{notification_id}  — fetch page data
POST /respond/{notification_id}  — submit confirm or resend action
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import Notification, Submission, get_db
from state_machine import process_customer_response

router = APIRouter(prefix="/respond", tags=["customer"])


def _notification_response(notification: Notification, submission: Submission, db) -> dict:
    from database import FileAttempt
    # Find the most recent coverage gap to display
    latest_gap_attempt = (
        db.query(FileAttempt)
        .filter(
            FileAttempt.submission_id == submission.id,
            FileAttempt.validation_status == "COVERAGE_GAP",
        )
        .order_by(FileAttempt.attempt_number.desc())
        .first()
    )

    return {
        "notification_id": notification.id,
        "notification_type": notification.notification_type,
        "is_active": notification.is_active,
        "created_at": notification.created_at.isoformat(),
        "submission": {
            "id": submission.id,
            "institution_name": submission.institution_name,
            "submission_date": submission.submission_date.isoformat(),
            "current_state": submission.current_state,
            "coverage_gaps": submission.coverage_gaps,
            "two_hour_deadline": submission.two_hour_deadline.isoformat(),
            "four_hour_deadline": submission.four_hour_deadline.isoformat(),
            "simulated_now": submission.simulated_now.isoformat(),
            "resend_requested": submission.resend_requested,
        },
    }


@router.get("/{notification_id}")
def get_notification(notification_id: str, db: Session = Depends(get_db)):
    """
    Return notification and submission data for the customer response page.

    The frontend uses is_active and submission.current_state together
    to determine which page mode to render.
    """
    notification = db.query(Notification).filter(
        Notification.id == notification_id
    ).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found.")

    submission = db.query(Submission).filter(
        Submission.id == notification.submission_id
    ).first()
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found.")

    return _notification_response(notification, submission, db)


class CustomerActionRequest(BaseModel):
    action: str  # "confirm" or "resend"


@router.post("/{notification_id}")
def submit_customer_action(
    notification_id: str,
    body: CustomerActionRequest,
    db: Session = Depends(get_db),
):
    """
    Accept a customer response: confirm limited coverage or request a resend.

    Returns the updated submission state.
    """
    if body.action not in ("confirm", "resend"):
        raise HTTPException(
            status_code=400,
            detail="Action must be 'confirm' or 'resend'.",
        )

    try:
        submission = process_customer_response(db, notification_id, body.action)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Re-fetch the notification after the state change
    notification = db.query(Notification).filter(
        Notification.id == notification_id
    ).first()

    return _notification_response(notification, submission, db)
