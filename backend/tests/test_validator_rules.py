"""
Phase 4 validator rules: dates, amounts, settlement, transaction id uniqueness,
row shape, input tolerance, and error reporting limits.

Fixture-level behaviour is covered in test_fixtures.py; these tests pin down the
edge cases that need precise inputs.
"""

import pytest

from validator import MAX_ERRORS_PER_CHECK, validate_file

HEADER = "uid,amountnum,date,original_description,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType"


def csv_of(*rows, header=HEADER, newline="\n"):
    return (newline.join([header, *rows]) + newline).encode("utf-8")


def row(uid="u1", amount="10.00", date="2026-12-17", desc="X", txn="t1",
        acct_type="checking", settlement="debit", acct="a1", ident="", owner="personal"):
    return f"{uid},{amount},{date},{desc},{txn},{acct_type},{settlement},{acct},{ident},{owner}"


def checks(result):
    return [(e.check, e.row, e.field) for e in result.errors]


# ── dates (REQ-VAL-03) ────────────────────────────────────────────────────────

@pytest.mark.parametrize("value", ["2026-12-17", "2026-02-28", "2024-02-29", "2026-12-17T08:30:00", "2026-12-17 08:30:00"])
def test_accepted_dates(value):
    assert validate_file(csv_of(row(date=value)), "f.csv").status == "VALID"


@pytest.mark.parametrize("value", ["2026-02-30", "2026-13-01", "2026-12-32", "12/17/2026", "17-12-2026", "2026-1-5", "20261217", "yesterday", "0000-00-00"])
def test_rejected_dates(value):
    result = validate_file(csv_of(row(date=value)), "f.csv")
    assert result.status == "REJECTED"
    assert checks(result) == [("invalid_date", 1, "date")]


def test_blank_and_whitespace_date_rejected_with_blank_message():
    for value in ["", "   "]:
        result = validate_file(csv_of(row(date=value)), "f.csv")
        assert checks(result) == [("invalid_date", 1, "date")]
        assert "blank" in result.errors[0].message


def test_leap_day_only_valid_in_leap_year():
    assert validate_file(csv_of(row(date="2023-02-29")), "f.csv").status == "REJECTED"


# ── amounts (REQ-VAL-04) ──────────────────────────────────────────────────────

@pytest.mark.parametrize("value", ["0.01", "1", "45.99", "2500.00", "1e3", "+10", "  10.50  ", "99999999.99"])
def test_accepted_amounts(value):
    assert validate_file(csv_of(row(amount=value)), "f.csv").status == "VALID"


@pytest.mark.parametrize("value", ["0", "0.00", "-0.01", "-500", "abc", "$10", "1,000", "10.5.5", "NaN", "Infinity", "-Infinity", "sNaN"])
def test_rejected_amounts(value):
    result = validate_file(csv_of(row(amount=f'"{value}"')), "f.csv")
    assert result.status == "REJECTED"
    assert checks(result) == [("invalid_amount", 1, "amountnum")]


def test_blank_amount_message_reads_naturally():
    result = validate_file(csv_of(row(amount="")), "f.csv")
    assert result.errors[0].message == "Row 1: 'amountnum' is blank."


# ── settlement (REQ-VAL-05) ───────────────────────────────────────────────────

@pytest.mark.parametrize("value", ["debit", "credit", "DEBIT", "Credit", " debit ", "dEbIt"])
def test_settlement_accepted_case_insensitively_and_normalised(value):
    result = validate_file(csv_of(row(settlement=value, txn="a")), "f.csv")
    assert result.status == "VALID"
    assert result.rows[0]["settlement"] == value.strip().lower()


@pytest.mark.parametrize("value", ["purchase", "refund", "debits", "d", "0", ""])
def test_settlement_rejected(value):
    result = validate_file(csv_of(row(settlement=value)), "f.csv")
    assert checks(result) == [("invalid_settlement", 1, "settlement")]


def test_blank_settlement_message_says_blank():
    result = validate_file(csv_of(row(settlement="")), "f.csv")
    assert "(blank)" in result.errors[0].message


# ── transactionid uniqueness (REQ-VAL-06) ─────────────────────────────────────

def test_duplicate_ids_flag_later_rows_and_cite_first_occurrence():
    result = validate_file(csv_of(row(txn="a"), row(txn="b"), row(txn="a"), row(txn="a")), "f.csv")
    assert checks(result) == [
        ("duplicate_transaction_id", 3, "transactionid"),
        ("duplicate_transaction_id", 4, "transactionid"),
    ]
    assert "duplicates row 1" in result.errors[0].message
    assert "duplicates row 1" in result.errors[1].message


def test_transaction_id_uniqueness_is_case_sensitive():
    assert validate_file(csv_of(row(txn="ABC"), row(txn="abc")), "f.csv").status == "VALID"


def test_surrounding_spaces_do_not_hide_duplicates():
    result = validate_file(csv_of(row(txn="abc"), row(txn=" abc ")), "f.csv")
    assert checks(result) == [("duplicate_transaction_id", 2, "transactionid")]


def test_blank_ids_reported_as_blank_not_as_duplicates():
    result = validate_file(csv_of(row(txn=""), row(txn="")), "f.csv")
    assert {e.check for e in result.errors} == {"blank_required_field"}
    assert len(result.errors) == 2


# ── required values (REQ-VAL-02) ──────────────────────────────────────────────

@pytest.mark.parametrize("kwargs,field", [
    ({"uid": ""}, "uid"),
    ({"acct": ""}, "accountid"),
    ({"acct_type": ""}, "accountType"),
    ({"owner": ""}, "accountOwnershipType"),
    ({"txn": ""}, "transactionid"),
    ({"uid": "   "}, "uid"),
])
def test_blank_required_fields_rejected(kwargs, field):
    result = validate_file(csv_of(row(**kwargs)), "f.csv")
    assert ("blank_required_field", 1, field) in checks(result)


def test_optional_fields_may_be_blank():
    assert validate_file(csv_of(row(desc="", ident="")), "f.csv").status == "VALID"


def test_account_type_has_no_restricted_value_list():
    for value in ["checking", "savings", "money_market", "loan", "anything at all"]:
        assert validate_file(csv_of(row(acct_type=value)), "f.csv").status == "VALID"


# ── row shape and input tolerance (REQ-VAL-01) ────────────────────────────────

def test_row_with_too_many_fields_rejected():
    result = validate_file(csv_of(row() + ",extra"), "f.csv")
    assert checks(result) == [("malformed_row", 1, None)]


def test_row_with_too_few_fields_rejected_even_if_only_optional_columns_missing():
    short = "u1,10.00,2026-12-17,X,t1,checking,debit,a1"  # identifiers and ownership missing
    result = validate_file(csv_of(short), "f.csv")
    assert checks(result) == [("malformed_row", 1, None)]


def test_malformed_row_does_not_hide_errors_on_other_rows():
    result = validate_file(csv_of(row() + ",extra", row(amount="-1", txn="b")), "f.csv")
    assert ("malformed_row", 1, None) in checks(result)
    assert ("invalid_amount", 2, "amountnum") in checks(result)


def test_utf8_bom_is_tolerated():
    data = b"\xef\xbb\xbf" + csv_of(row())
    assert validate_file(data, "f.csv").status == "VALID"


def test_crlf_line_endings_tolerated():
    assert validate_file(csv_of(row(txn="a"), row(txn="b"), newline="\r\n"), "f.csv").status == "VALID"


def test_missing_trailing_newline_tolerated():
    assert validate_file(csv_of(row()).rstrip(b"\n"), "f.csv").status == "VALID"


def test_blank_lines_between_rows_are_ignored():
    data = (HEADER + "\n" + row(txn="a") + "\n\n" + row(txn="b") + "\n\n").encode()
    result = validate_file(data, "f.csv")
    assert result.status == "VALID"
    assert len(result.rows) == 2


def test_quoted_fields_containing_commas_and_json_are_parsed():
    ident = '"{""sfmc_contact_id"":""c1"",""banno_end_user_id"":""b1""}"'
    desc = '"ACME, INC. PAYROLL"'
    assert validate_file(csv_of(row(desc=desc, ident=ident)), "f.csv").status == "VALID"


def test_header_names_tolerate_surrounding_spaces():
    spaced = " uid , amountnum ,date, original_description ,transactionid,accountType,settlement,accountid,identifiers,accountOwnershipType "
    assert validate_file(csv_of(row(), header=spaced), "f.csv").status == "VALID"


def test_header_names_are_case_sensitive():
    wrong = HEADER.replace("accountType", "accounttype")
    result = validate_file(csv_of(row(), header=wrong), "f.csv")
    assert checks(result) == [("missing_column", None, "accountType")]


def test_extra_unknown_columns_are_allowed():
    result = validate_file(csv_of(row() + ",extra_value", header=HEADER + ",extra_col"), "f.csv")
    assert result.status == "VALID"


def test_missing_column_short_circuits_row_checks():
    header = HEADER.replace("settlement,", "")
    result = validate_file(csv_of("u1,10.00,2026-12-17,X,t1,checking,a1,,personal", header=header), "f.csv")
    assert checks(result) == [("missing_column", None, "settlement")]


# ── single pass, ordering and limits ──────────────────────────────────────────

def test_all_error_types_reported_in_one_pass():
    data = csv_of(
        row(date="bad", txn="a"),
        row(amount="0", txn="b"),
        row(settlement="x", txn="c"),
        row(txn="a"),
        row(uid="", txn="e"),
    )
    kinds = {e.check for e in validate_file(data, "f.csv").errors}
    assert kinds == {"invalid_date", "invalid_amount", "invalid_settlement",
                     "duplicate_transaction_id", "blank_required_field"}


def test_one_row_can_report_several_problems():
    result = validate_file(csv_of(row(date="", amount="-1", settlement="x")), "f.csv")
    assert {e.check for e in result.errors} == {"invalid_date", "invalid_amount", "invalid_settlement"}
    assert all(e.row == 1 for e in result.errors)


def test_row_numbers_count_data_rows_only():
    result = validate_file(csv_of(row(txn="a"), row(txn="b"), row(txn="c", amount="-1")), "f.csv")
    assert result.errors[0].row == 3


def test_errors_are_capped_per_check_with_a_summary():
    bad_rows = [row(txn=f"t{i}", amount="-1") for i in range(MAX_ERRORS_PER_CHECK + 25)]
    result = validate_file(csv_of(*bad_rows), "f.csv")

    amount_errors = [e for e in result.errors if e.check == "invalid_amount"]
    assert len(amount_errors) == MAX_ERRORS_PER_CHECK

    summary = [e for e in result.errors if e.check == "errors_truncated"]
    assert len(summary) == 1
    assert "25 more 'invalid_amount'" in summary[0].message
    assert f"{MAX_ERRORS_PER_CHECK + 25} found in total" in summary[0].message


def test_cap_applies_per_check_so_other_problems_stay_visible():
    many_bad_amounts = [row(txn=f"t{i}", amount="-1") for i in range(MAX_ERRORS_PER_CHECK + 10)]
    one_bad_date = row(txn="late", date="nope")
    result = validate_file(csv_of(*many_bad_amounts, one_bad_date), "f.csv")
    assert any(e.check == "invalid_date" for e in result.errors)


def test_valid_file_returns_rows_and_no_errors():
    result = validate_file(csv_of(row(txn="a"), row(txn="b", settlement="credit")), "f.csv")
    assert result.status == "VALID"
    assert result.errors == []
    assert len(result.rows) == 2


def test_rejected_file_exposes_no_rows():
    assert validate_file(csv_of(row(amount="-1")), "f.csv").rows is None
