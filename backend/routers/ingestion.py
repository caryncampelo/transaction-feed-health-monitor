"""
Ingestion router: handles file uploads.

POST /submissions                   — initial file upload (one per institution per feed date)
POST /submissions/{id}/replacement  — replacement file upload (resend workflow)
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session
from typing import Optional

from database import get_db
from serializers import serialize_submission
from state_machine import (
    DuplicateSubmissionError,
    process_file_upload,
    process_replacement_upload,
)

router = APIRouter(prefix="/submissions", tags=["ingestion"])


@router.post("", status_code=201)
async def upload_submission(
    file: UploadFile = File(...),
    submission_date: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Accept a CSV transaction file and process it as the initial submission for a feed date."""
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are accepted.")

    content = await file.read()

    try:
        submission = process_file_upload(
            db=db,
            file_content=content,
            filename=file.filename,
            submission_date=submission_date,
        )
    except DuplicateSubmissionError as e:
        existing = e.existing
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    f"A submission for {existing.institution_name} on feed date "
                    f"{existing.submission_date.isoformat()} already exists "
                    f"(current state: {existing.current_state}). Open that submission instead. "
                    f"If a corrected file is needed, it must go through the resend workflow."
                ),
                "existing_submission_id": existing.id,
                "existing_state": existing.current_state,
            },
        )

    return serialize_submission(submission, db)


@router.post("/{submission_id}/replacement", status_code=200)
async def upload_replacement(
    submission_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Accept a replacement CSV file for a submission in AWAITING_REPLACEMENT.

    Applies REQ-STATE-03 ordered rules to determine the next state.
    """
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are accepted.")

    content = await file.read()

    try:
        submission = process_replacement_upload(
            db=db,
            submission_id=submission_id,
            file_content=content,
            filename=file.filename,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return serialize_submission(submission, db)
