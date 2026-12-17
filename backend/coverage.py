"""
Coverage evaluation for transaction feed files.

Pure function: no database access, no side effects.
Called only on structurally valid files (after validator.py returns VALID).

REQ-COV-01 through REQ-COV-06:
  Coverage gap = complete absence of an expected settlement type.
  Zero rows with a matching settlement value = gap.
  No minimum count, dollar volume, or percentage threshold.
"""

from dataclasses import dataclass, field
from typing import List


@dataclass
class CoverageResult:
    has_gap: bool
    missing_types: List[str] = field(default_factory=list)


def evaluate_coverage(rows: List[dict], coverage_expectation: List[str]) -> CoverageResult:
    """
    Check whether all expected settlement types appear at least once in the rows.

    Args:
        rows: Validated, normalized CSV rows (settlement values already lowercased).
        coverage_expectation: List of settlement types expected (e.g. ["debit", "credit"]).

    Returns:
        CoverageResult with has_gap=True and the list of missing types if any are absent.
    """
    present_types = {row["settlement"] for row in rows if row.get("settlement")}

    missing = [t for t in coverage_expectation if t not in present_types]

    return CoverageResult(
        has_gap=len(missing) > 0,
        missing_types=missing,
    )
