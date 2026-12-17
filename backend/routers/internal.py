"""
Internal router: dashboard data and demo time control.

GET  /submissions                    — list all submissions
GET  /submissions/{id}               — single submission detail
POST /submissions/{id}/advance-time  — manually advance the simulated clock
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import Submission, get_db
from serializers import serialize_submission
from state_machine import advance_time

router = APIRouter(prefix="/submissions", tags=["internal"])


@router.get("")
def list_submissions(db: Session = Depends(get_db)):
    """Return all submissions, most recent first."""
    submissions = (
        db.query(Submission)
        .order_by(Submission.original_submitted_at.desc())
        .all()
    )
    return [serialize_submission(s, db) for s in submissions]


@router.get("/{submission_id}")
def get_submission(submission_id: str, db: Session = Depends(get_db)):
    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found.")
    return serialize_submission(submission, db)


class AdvanceTimeRequest(BaseModel):
    # Upper bound keeps a typo from jumping the demo clock by days.
    minutes: int = Field(gt=0, le=24 * 60)


@router.post("/{submission_id}/advance-time")
def advance_submission_time(
    submission_id: str,
    body: AdvanceTimeRequest,
    db: Session = Depends(get_db),
):
    """
    Advance this submission's simulated clock and apply any time-triggered
    transition (two-hour timeout or four-hour escalation).
    """
    try:
        submission = advance_time(db, submission_id, body.minutes)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return serialize_submission(submission, db)
