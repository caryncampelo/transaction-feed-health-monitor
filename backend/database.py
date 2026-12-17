"""
Database setup and schema definition.
All four tables: submissions, file_attempts, state_transitions, notifications.
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    create_engine,
    Column,
    String,
    DateTime,
    Boolean,
    Integer,
    JSON,
    Date,
    Text,
    event,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./feed_monitor.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

# Enable WAL mode and foreign keys for SQLite
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def generate_uuid():
    return str(uuid.uuid4())


class Submission(Base):
    __tablename__ = "submissions"
    # MVP rule (enforced in state_machine.process_file_upload, not by a DB constraint):
    # at most one NON-REJECTED initial submission per institution per feed date.
    # A REJECTED submission is kept for audit and may be followed by a corrected upload.

    id = Column(String, primary_key=True, default=generate_uuid)
    institution_id = Column(String, nullable=False)
    institution_name = Column(String, nullable=False)
    submission_date = Column(Date, nullable=False)
    original_submitted_at = Column(DateTime, nullable=False)  # wall clock; never updated
    current_state = Column(String, nullable=False, default="PENDING")
    coverage_expectation = Column(JSON, nullable=False)   # e.g. ["debit", "credit"]
    coverage_gaps = Column(JSON, nullable=True)           # e.g. ["credit"] or null
    two_hour_deadline = Column(DateTime, nullable=False)
    four_hour_deadline = Column(DateTime, nullable=False)
    simulated_now = Column(DateTime, nullable=False)      # starts = original_submitted_at
    resend_requested = Column(Boolean, nullable=False, default=False)


class FileAttempt(Base):
    __tablename__ = "file_attempts"

    id = Column(String, primary_key=True, default=generate_uuid)
    submission_id = Column(String, nullable=False)
    received_at = Column(DateTime, nullable=False)        # uses simulated_now
    attempt_number = Column(Integer, nullable=False)
    file_name = Column(String, nullable=False)
    validation_status = Column(String, nullable=False)    # VALID, REJECTED, COVERAGE_GAP
    validation_errors = Column(JSON, nullable=True)
    coverage_gaps = Column(JSON, nullable=True)


class StateTransition(Base):
    __tablename__ = "state_transitions"

    id = Column(String, primary_key=True, default=generate_uuid)
    submission_id = Column(String, nullable=False)
    from_state = Column(String, nullable=False)
    to_state = Column(String, nullable=False)
    transitioned_at = Column(DateTime, nullable=False)    # uses simulated_now
    trigger = Column(String, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String, primary_key=True, default=generate_uuid)
    submission_id = Column(String, nullable=False)
    notification_type = Column(String, nullable=False)
    # CUSTOMER_COVERAGE_GAP, CUSTOMER_TIMEOUT_RELEASE, INTERNAL_ESCALATION
    created_at = Column(DateTime, nullable=False)         # uses simulated_now
    is_active = Column(Boolean, nullable=False, default=True)
    # For CUSTOMER_COVERAGE_GAP: id is the token in the customer response URL


def create_tables():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
