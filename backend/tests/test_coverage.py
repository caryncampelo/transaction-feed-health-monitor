"""
Tests for coverage.py — REQ-COV-01 through REQ-COV-06.
"""

import pytest
from coverage import evaluate_coverage


EXPECTATION = ["debit", "credit"]


def _rows(settlement_values):
    return [{"settlement": v} for v in settlement_values]


def test_full_coverage_no_gap():
    result = evaluate_coverage(_rows(["debit", "credit", "debit"]), EXPECTATION)
    assert result.has_gap is False
    assert result.missing_types == []


def test_missing_credit_detected():
    result = evaluate_coverage(_rows(["debit", "debit"]), EXPECTATION)
    assert result.has_gap is True
    assert "credit" in result.missing_types
    assert "debit" not in result.missing_types


def test_missing_debit_detected():
    result = evaluate_coverage(_rows(["credit", "credit"]), EXPECTATION)
    assert result.has_gap is True
    assert "debit" in result.missing_types
    assert "credit" not in result.missing_types


def test_both_types_missing():
    result = evaluate_coverage([], EXPECTATION)
    assert result.has_gap is True
    assert set(result.missing_types) == {"debit", "credit"}


def test_only_debit_expected_satisfied():
    result = evaluate_coverage(_rows(["debit"]), ["debit"])
    assert result.has_gap is False


def test_only_debit_expected_gap():
    result = evaluate_coverage(_rows(["credit"]), ["debit"])
    assert result.has_gap is True
    assert result.missing_types == ["debit"]


def test_single_transaction_each_type_satisfies():
    """Zero is the threshold — one of each type is sufficient."""
    result = evaluate_coverage(_rows(["debit", "credit"]), EXPECTATION)
    assert result.has_gap is False


def test_many_debits_no_credit_is_still_gap():
    """High debit count does not compensate for missing credit."""
    result = evaluate_coverage(_rows(["debit"] * 100), EXPECTATION)
    assert result.has_gap is True
    assert "credit" in result.missing_types
