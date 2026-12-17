"""
Tests for validator.py — Phase 1 checks.

Covers: REQ-VAL-01, REQ-VAL-02 (column presence + non-blank fields), REQ-VAL-05.
"""

import pytest
from validator import validate_file, REQUIRED_COLUMNS


VALID_CSV = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,GROCERY STORE,txn_001,checking,debit,acct_001,,personal
user_002,2500.00,2026-12-17,PAYROLL,txn_002,savings,credit,acct_002,,personal
"""


def test_valid_file_returns_valid():
    result = validate_file(VALID_CSV, "test.csv")
    assert result.status == "VALID"
    assert result.errors == []
    assert result.rows is not None
    assert len(result.rows) == 2


def test_valid_file_normalizes_settlement_case():
    """settlement values are normalized to lowercase; mixed case is accepted."""
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,STORE,txn_001,checking,Debit,acct_001,,personal
"""
    result = validate_file(csv, "test.csv")
    # Debit (capitalized) is normalized to debit and accepted
    assert result.status == "VALID"
    assert result.rows[0]["settlement"] == "debit"


def test_valid_file_rows_have_lowercase_settlement():
    result = validate_file(VALID_CSV, "test.csv")
    for row in result.rows:
        assert row["settlement"] in ("debit", "credit")


def test_empty_file_rejected():
    result = validate_file(b"", "test.csv")
    assert result.status == "REJECTED"
    assert any("empty" in e.message.lower() for e in result.errors)


def test_missing_required_column_rejected():
    # Remove 'settlement' and 'transactionid' columns
    csv = b"""uid,amountnum,date,original_description,accountType,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,STORE,checking,acct_001,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    missing_fields = [e.field for e in result.errors if e.check == "missing_column"]
    assert "settlement" in missing_fields
    assert "transactionid" in missing_fields


def test_all_required_columns_checked():
    # File with only one column
    csv = b"""uid\nuser_001\n"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    missing_fields = {e.field for e in result.errors if e.check == "missing_column"}
    expected_missing = REQUIRED_COLUMNS - {"uid"}
    assert expected_missing == missing_fields


def test_invalid_settlement_value_rejected():
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,STORE,txn_001,checking,purchase,acct_001,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    assert any(e.check == "invalid_settlement" for e in result.errors)


def test_invalid_settlement_error_includes_row_number():
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,STORE,txn_001,checking,debit,acct_001,,personal
user_002,10.00,2026-12-17,STORE,txn_002,checking,TRANSFER,acct_002,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    settlement_errors = [e for e in result.errors if e.check == "invalid_settlement"]
    assert len(settlement_errors) == 1
    assert settlement_errors[0].row == 2


def test_multiple_invalid_settlement_rows_all_reported():
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,STORE,txn_001,checking,purchase,acct_001,,personal
user_002,10.00,2026-12-17,STORE,txn_002,checking,transfer,acct_002,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    settlement_errors = [e for e in result.errors if e.check == "invalid_settlement"]
    assert len(settlement_errors) == 2
    assert {e.row for e in settlement_errors} == {1, 2}


def test_blank_required_field_rejected():
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
,45.99,2026-12-17,STORE,txn_001,checking,debit,acct_001,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    blank_errors = [e for e in result.errors if e.check == "blank_required_field"]
    assert any(e.field == "uid" for e in blank_errors)


def test_blank_identifiers_allowed():
    """identifiers column may be blank — this is not a validation error."""
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,STORE,txn_001,checking,debit,acct_001,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "VALID"


def test_blank_original_description_allowed():
    """original_description may be blank — not a validation error."""
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
user_001,45.99,2026-12-17,,txn_001,checking,debit,acct_001,,personal
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "VALID"


def test_no_data_rows_rejected():
    csv = b"""uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType
"""
    result = validate_file(csv, "test.csv")
    assert result.status == "REJECTED"
    assert any("no data rows" in e.message.lower() for e in result.errors)
