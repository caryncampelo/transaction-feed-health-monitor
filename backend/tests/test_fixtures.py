"""
Fixture-driven tests.

Every synthetic CSV in /demo-files is described in demo-files/manifest.json.
These tests prove the documented outcome for each file at three levels:
  1. the validator reports exactly the documented errors,
  2. coverage evaluation reports exactly the documented gaps,
  3. the API lands the submission in the documented state,
and that the same files behave correctly as replacements in the resend workflow.
"""

import io
import json
from pathlib import Path

import pytest

from config import get_institution
from coverage import evaluate_coverage
from validator import validate_file

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "demo-files"
MANIFEST = json.loads((FIXTURE_DIR / "manifest.json").read_text())["fixtures"]

ALL = [f["file"] for f in MANIFEST]
REJECTED = [f for f in MANIFEST if f["expected_state"] == "REJECTED"]
NOT_REJECTED = [f for f in MANIFEST if f["expected_state"] != "REJECTED"]


def by_file(name):
    return next(f for f in MANIFEST if f["file"] == name)


def read(name) -> bytes:
    return (FIXTURE_DIR / name).read_bytes()


def error_keys(errors):
    """Normalise errors to a sorted list of (check, row, field)."""
    return sorted(
        ((e["check"], e["row"], e["field"]) for e in errors),
        key=lambda k: (k[0], k[1] if k[1] is not None else -1, k[2] or ""),
    )


def expected_keys(fixture):
    return error_keys(fixture["expected_errors"])


def upload(c, name, date):
    return c.post(
        "/submissions",
        files={"file": (name, io.BytesIO(read(name)), "text/csv")},
        data={"submission_date": date},
    )


# ── Manifest and documentation stay in sync with the directory ────────────────

def test_manifest_covers_every_csv_in_directory():
    on_disk = {p.name for p in FIXTURE_DIR.glob("*.csv")}
    assert on_disk == set(ALL)


def test_manifest_entries_are_unique():
    assert len(ALL) == len(set(ALL))


def test_readme_documents_every_fixture():
    readme = (FIXTURE_DIR / "README.md").read_text()
    missing = [name for name in ALL if name not in readme]
    assert missing == []


def test_every_category_is_represented():
    assert {f["category"] for f in MANIFEST} == {"valid", "coverage_gap", "rejected"}


# ── 1. Validator ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("fixture", MANIFEST, ids=ALL)
def test_validator_matches_manifest(fixture):
    result = validate_file(read(fixture["file"]), fixture["file"])

    if fixture["expected_state"] == "REJECTED":
        assert result.status == "REJECTED"
        actual = error_keys(
            [{"check": e.check, "row": e.row, "field": e.field} for e in result.errors]
        )
        assert actual == expected_keys(fixture)
        assert result.rows is None
    else:
        assert result.status == "VALID"
        assert result.errors == []
        assert result.rows


@pytest.mark.parametrize("fixture", REJECTED, ids=[f["file"] for f in REJECTED])
def test_every_rejection_message_is_actionable(fixture):
    result = validate_file(read(fixture["file"]), fixture["file"])
    for e in result.errors:
        assert e.message.strip()
        if e.row is not None:
            assert f"Row {e.row}" in e.message


# ── 2. Coverage ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("fixture", NOT_REJECTED, ids=[f["file"] for f in NOT_REJECTED])
def test_coverage_matches_manifest(fixture):
    result = validate_file(read(fixture["file"]), fixture["file"])
    coverage = evaluate_coverage(result.rows, get_institution().coverage_expectation)
    assert sorted(coverage.missing_types) == sorted(fixture["coverage_gaps"])
    assert coverage.has_gap == bool(fixture["coverage_gaps"])


# ── 3. API: initial submission lands in the documented state ──────────────────

@pytest.mark.parametrize("fixture", MANIFEST, ids=ALL)
def test_api_state_matches_manifest(c, fixture):
    resp = upload(c, fixture["file"], "2026-12-17")
    assert resp.status_code == 201
    data = resp.json()
    assert data["current_state"] == fixture["expected_state"]

    attempt = data["file_attempts"][0]
    if fixture["expected_state"] == "REJECTED":
        assert error_keys(attempt["validation_errors"]) == expected_keys(fixture)
    elif fixture["expected_state"] == "HELD_AWAITING_CUSTOMER":
        assert sorted(data["coverage_gaps"]) == sorted(fixture["coverage_gaps"])
        assert any(n["is_active"] for n in data["notifications"])
    else:
        assert data["coverage_gaps"] is None


# ── Replacement workflow with fixtures ────────────────────────────────────────

def _awaiting_replacement(c):
    sub = upload(c, "valid-missing-credit.csv", "2026-12-17").json()
    notif = next(n for n in sub["notifications"] if n["is_active"])
    c.post(f"/respond/{notif['id']}", json={"action": "resend"})
    return sub["id"]


def _replace(c, sub_id, name):
    return c.post(
        f"/submissions/{sub_id}/replacement",
        files={"file": (name, io.BytesIO(read(name)), "text/csv")},
    )


@pytest.mark.parametrize("fixture", REJECTED, ids=[f["file"] for f in REJECTED])
def test_invalid_replacement_keeps_submission_open_and_records_errors(c, fixture):
    sub_id = _awaiting_replacement(c)

    resp = _replace(c, sub_id, fixture["file"])
    assert resp.status_code == 200
    data = resp.json()
    assert data["current_state"] == "AWAITING_REPLACEMENT"

    latest = data["file_attempts"][-1]
    assert latest["attempt_number"] == 2
    assert latest["validation_status"] == "REJECTED"
    assert error_keys(latest["validation_errors"]) == expected_keys(fixture)

    # The submission can still be resolved by a corrected replacement.
    fixed = _replace(c, sub_id, "valid-full-coverage.csv").json()
    assert fixed["current_state"] == "VALID"
    assert [a["validation_status"] for a in fixed["file_attempts"]] == [
        "COVERAGE_GAP", "REJECTED", "VALID"
    ]


def test_several_invalid_replacements_in_a_row_are_all_recorded(c):
    sub_id = _awaiting_replacement(c)
    _replace(c, sub_id, "rejected-blank-date.csv")
    _replace(c, sub_id, "rejected-invalid-amount.csv")
    data = _replace(c, sub_id, "rejected-duplicate-transactionid.csv").json()
    assert data["current_state"] == "AWAITING_REPLACEMENT"
    assert [a["attempt_number"] for a in data["file_attempts"]] == [1, 2, 3, 4]
    assert [a["validation_status"] for a in data["file_attempts"]][1:] == ["REJECTED"] * 3


def test_gap_fixture_as_replacement_before_two_hours_holds_again(c):
    sub_id = _awaiting_replacement(c)
    data = _replace(c, sub_id, "valid-missing-debit.csv").json()
    assert data["current_state"] == "HELD_AWAITING_CUSTOMER"
    assert data["coverage_gaps"] == ["debit"]
