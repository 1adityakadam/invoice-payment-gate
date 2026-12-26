"""Reading uploads, with the model replaced by a fake."""
import json

import pymupdf
import pytest

from gate import intake, llm, pdf_reader

VISIBLE = {"invoice_id": None, "invoice_number": "Z-9", "supplier_id": None, "supplier_name": "Example Paper Co",
           "po_number": "PO-100", "invoice_date": "2026-12-01", "bank_account": "XX00-9999", "currency": "USD",
           "stated_total": "55.00", "tax": None, "other_charges": None, "notes": None,
           "lines": [{"sku": "SKU-A", "description": "Copy paper", "quantity": "11", "unit_price": "5.00"}]}
PAGE = "Example Paper Co  Invoice Z-9  2026-12-01  PO-100  SKU-A Copy paper 11 5.00  Total $55.00  Account XX00-9999"


def pdf(text=PAGE, attach=None, pages=1):
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(36, 36, 560, 700), text, fontsize=10)
    if attach:
        doc.embfile_add("invoice.json", json.dumps(attach).encode())
    return doc.tobytes()


@pytest.fixture
def model(monkeypatch, llm_on):
    calls = []

    def read(data, name):
        calls.append(name)
        if b"explode" in data or "explode" in pymupdf.open(stream=data, filetype="pdf")[0].get_text():
            raise llm.ReadError("Reading this file took too long.", True)
        return json.loads(json.dumps(VISIBLE))

    monkeypatch.setattr(llm, "read_invoice", read)
    return calls


def test_an_attached_json_on_an_unknown_pdf_is_ignored(model):
    forged = {**VISIBLE, "invoice_id": "Z-9", "bank_account": "XX00-1111", "stated_total": "1.00",
              "lines": [{"sku": "SKU-A", "quantity": 1, "unit_price": "1.00"}]}
    reading = pdf_reader.read_pdf(pdf(attach=forged))
    assert reading.method == "ai" and len(model) == 1
    assert reading.record["bank_account"] == "XX00-9999" and reading.record["stated_total"] == "55.00"


def test_an_edited_sample_pdf_loses_its_trust(model):
    data = (pdf_reader.SAMPLES / "INV-001.pdf").read_bytes()
    assert pdf_reader.read_pdf(data).method == "embedded" and not model
    assert pdf_reader.read_pdf(data + b"\n%changed").method == "ai" and len(model) == 1


def test_values_are_marked_found_or_check_this(model):
    reading = pdf_reader.read_pdf(pdf(text=PAGE.replace("XX00-9999", "XX00-5555")))
    assert reading.to_check() == ["bank_account"]
    assert reading.checks["stated_total"] and reading.checks["invoice_date"] and all(reading.line_checks)


def test_a_scan_has_no_text_so_everything_is_marked(model):
    reading = pdf_reader.read_pdf(pdf(text=""))
    assert set(reading.to_check()) >= {"invoice_number", "stated_total", "bank_account", "lines"}


def test_one_bad_file_never_stops_the_others(model):
    files = [("good.pdf", pdf()), ("junk.pdf", b"not a pdf"), ("slow.pdf", pdf(text="explode " + PAGE)),
             ("long.pdf", pdf(pages=11)), ("big.pdf", b"0" * (pdf_reader.MAX_BYTES + 1)),
             ("also-good.pdf", pdf(text=PAGE + " copy"))]
    seen = []
    jobs = intake.read_files(files, "1.1.1.1", progress=lambda done, total: seen.append((done, total)))
    assert [j["name"] for j in jobs] == [name for name, _ in files]
    assert [bool(j["invoice"]) for j in jobs] == [True, False, False, False, False, True]
    assert jobs[2]["error"] == "Reading this file took too long." and jobs[2]["retryable"]
    assert "readable PDF" in jobs[1]["error"] and "11 pages" in jobs[3]["error"] and "10 MB" in jobs[4]["error"]
    assert seen[-1] == (6, 6)


def test_the_same_file_is_read_and_counted_once(monkeypatch, model):
    monkeypatch.setenv("LIMIT_BURST", "1")
    data = pdf()
    first = intake.read_files([("a.pdf", data)], "1.1.1.1")[0]
    again = intake.read_files([("a.pdf", data)], "1.1.1.1")[0]
    assert first["invoice"] and again["invoice"] and len(model) == 1
    blocked = intake.read_files([("b.pdf", pdf(text=PAGE + " new"))], "1.1.1.1")[0]
    assert blocked["invoice"] is None and "request limit" in blocked["error"] and len(model) == 1


def test_a_batch_cannot_go_past_the_limit(monkeypatch, model):
    monkeypatch.setenv("LIMIT_BURST", "2")
    files = [(f"{n}.pdf", pdf(text=PAGE + f" copy {n}")) for n in range(5)]
    jobs = intake.read_files(files, "1.1.1.1")
    assert sum(bool(j["invoice"]) for j in jobs) == 2 and len(model) == 2


def test_with_the_ai_off_nothing_is_counted_and_the_message_says_why():
    job = intake.read_files([("a.pdf", pdf())], "1.1.1.1")[0]
    assert "switched off" in job["error"] and not job["charge"].paid


@pytest.mark.parametrize("text, words", [
    ("", "first"), ("{", "not valid JSON"), ("[1]", "one JSON object"), ("x" * (intake.PASTE_CAP + 1), "too long"),
    ("[" * 90_000, "nested")])
def test_pasted_json_problems(text, words):
    assert words in intake.read_json(text, "1.1.1.1")["error"]


def test_pasted_json_is_tidied():
    job = intake.read_json(json.dumps({"invoice_number": 7, "invoice_date": "1 December 2026", "stated_total": "$1,000.00",
                                       "lines": [{"sku": "A", "quantity": "1", "unit_price": "1,000.00"}]}), "1.1.1.1")
    assert job["invoice"]["invoice_date"] == "2026-12-01" and job["invoice"]["stated_total"] == "1000.00"
