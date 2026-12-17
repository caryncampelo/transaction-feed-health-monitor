"""
Institution configuration for the Transaction Feed Health Monitor MVP.

A single preconfigured institution is used for the MVP.
Multi-institution support is explicitly out of scope.
"""

from dataclasses import dataclass
from typing import List


@dataclass
class InstitutionConfig:
    institution_id: str
    name: str
    coverage_expectation: List[str]  # settlement values expected in every daily file


INSTITUTION = InstitutionConfig(
    institution_id="first_bank",
    name="First National Bank",
    coverage_expectation=["debit", "credit"],
)


def get_institution() -> InstitutionConfig:
    return INSTITUTION
