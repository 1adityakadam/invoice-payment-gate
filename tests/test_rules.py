"""The rules and the tidying of values."""
import json
from pathlib import Path

import pytest

from gate import graph, pdf_reader

ROOT = Path(__file__).resolve().parent.parent
ORIGINAL = json.loads((ROOT / "tests" / "fixtures" / "original_outcomes.json").read_text())
KEEP = ("recommendation", "stop_reason", "open_concerns", "explained_concerns")


def invoice(**changes):
    base = {"invoice_id": "T-1", "invoice_number": "T-1", "supplier_id": "SUP-1", "po_number": "PO-100",
            "invoice_date": "2026-12-01", "bank_account": "XX00-1111", "stated_total": "55.00",
            "lines": [{"sku": "SKU-A", "quantity": "11", "unit_price": "5.00"}]}
    return pdf_reader.normalize(pdf_reader.clean({**base, **changes}))


def case(**changes):
    record = invoice(**changes)
    return graph.review_invoice(record["invoice_id"], record)["case"]


def codes(result):
    return [c.split(":")[0] for c in result["open_concerns"]]


@pytest.mark.parametrize("iid", sorted(ORIGINAL))
def test_samples_give_the_same_result_as_the_original_code(iid):
    """The expected values were captured from the code at commit ba0083e, before anything changed."""
    assert {k: graph.review_invoice(iid)["case"][k] for k in KEEP} == ORIGINAL[iid]["sample"]
    reading = pdf_reader.read_pdf((ROOT / "data" / "invoice_pdfs" / f"{iid}.pdf").read_bytes())
    assert reading.method == "embedded"
    result = graph.review_invoice(reading.record["invoice_id"], reading.record)["case"]
    assert {k: result[k] for k in KEEP} == ORIGINAL[iid]["pdf"]


def test_spacing_and_punctuation_do_not_cause_a_false_hold():
    result = case(supplier_id="", supplier_name="example  paper company", po_number="po 100",
                  bank_account="XX001111", lines=[{"sku": "sku a", "quantity": "11", "unit_price": "5.00"}])
    assert result["recommendation"] == "approve", result


def test_a_really_different_account_is_still_held():
    assert case(bank_account="XX00-1112")["stop_reason"] == "bank details changed"


def test_spacing_does_not_hide_a_duplicate():
    assert "POSSIBLE_DUPLICATE" in codes(case(invoice_number="A 1001"))


def test_another_currency_goes_to_a_person_and_prices_are_not_compared():
    result = case(currency="EUR", stated_total="99.00", lines=[{"sku": "SKU-A", "quantity": "11", "unit_price": "9.00"}])
    assert result["recommendation"] == "hold_for_person" and result["stop_reason"] == "the invoice is in another currency"
    assert codes(result) == ["CURRENCY_MISMATCH"]


@pytest.mark.parametrize("currency", ["", "USD", "usd", "$"])
def test_dollars_or_no_currency_are_compared_as_before(currency):
    assert case(currency=currency)["recommendation"] == "approve"


def test_an_amendment_still_explains_a_price_when_the_sku_is_spaced():
    result = case(stated_total="14.30", lines=[{"sku": "sku b", "quantity": "11", "unit_price": "1.30"}])
    assert result["recommendation"] == "approve" and result["explained_concerns"]


@pytest.mark.parametrize("written, plain", [
    ("1,250.00", "1250.00"), ("$40", "40"), ("€ 1.250,00", "1250.00"), ("1.250,00 €", "1250.00"), ("2,5", "2.5"),
    ("1'250.50", "1250.50"), ("CHF 1 250.50", "1250.50"), ("1,250", "1250"), ("1.234.567,8", "1234567.8"),
    ("(40.00)", "-40.00"), ("-£25.00", "-25.00"), ("25.00-", "-25.00"), ("2.5", "2.5"), ("1.250", "1.250"),
    ("Rs. 500", "500"), ("-7.00", "-7.00"), (40, 40)])
def test_numbers_are_tidied(written, plain):
    assert pdf_reader.clean_number(written) == plain


@pytest.mark.parametrize("junk", ["", "  ", "ten", "1,2,3", "12abc", "NaN", "1.2.3,4.5", "$"])
def test_what_is_not_a_number_is_left_for_the_check_to_reject(junk):
    assert pdf_reader.clean_number(junk) == junk


@pytest.mark.parametrize("written, iso", [
    ("2026-03-14", "2026-03-14"), ("2026/3/4", "2026-03-04"), ("14 March 2026", "2026-03-14"),
    ("Mar 14, 2026", "2026-03-14"), ("14th Mar 2026", "2026-03-14"), ("14.09.2026", "2026-09-14"),
    ("05.06.2026", "2026-06-05"), ("3/14/2026", "2026-03-14"), ("14/03/2026", "2026-03-14")])
def test_dates_are_tidied(written, iso):
    assert pdf_reader.clean_date(written) == iso


@pytest.mark.parametrize("unclear", ["03/04/2026", "31/02/2026", "soon", ""])
def test_an_unclear_date_is_not_guessed(unclear):
    assert pdf_reader.clean_date(unclear) == unclear


def test_fractional_quantities_are_kept():
    result = case(stated_total="12.50", lines=[{"sku": "SKU-A", "quantity": "2,5", "unit_price": "5.00"}])
    assert result["recommendation"] == "approve"


@pytest.mark.parametrize("changes, words", [
    ({"invoice_number": ""}, "Missing fields: invoice_number"), ({"invoice_date": "03/04/2026"}, "YYYY-MM-DD"),
    ({"stated_total": "NaN"}, "must be a number"), ({"po_number": ["a"]}, "single value"),
    ({"lines": []}, "Missing fields: lines"), ({"lines": [{"sku": "x"}]}, "Line 1 needs"),
    ({"lines": [{"sku": "x", "quantity": 1, "unit_price": 1}] * 1001}, "at most 1000")])
def test_bad_values_are_named(changes, words):
    record = {"invoice_number": "1", "invoice_date": "2026-01-02", "stated_total": "1",
              "lines": [{"sku": "x", "quantity": 1, "unit_price": "1"}], **changes}
    assert words in pdf_reader.validate(record)


@pytest.mark.parametrize("written", ["2026/03/22", "22 March 2026", "Mar 22, 2026", "22.03.2026"])
def test_a_date_is_found_in_the_text_even_after_other_numbers(written):
    text = f"Reference\nB-4201\nIssued\n{written}\nOrder ref. 2026"
    checks, _ = pdf_reader.check_against_text({"invoice_date": "2026-03-22"}, text)
    assert checks["invoice_date"]
