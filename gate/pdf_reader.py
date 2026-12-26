"""Turns an uploaded invoice PDF into the invoice dict the agents use.

1. If the file is byte for byte one of the bundled sample PDFs, use the invoice.json attached to it.
   An attachment on any other file is ignored: it could say something different from the printed page.
2. Otherwise Claude gets the whole PDF (text and page pictures) and returns the fields in a fixed JSON shape.
   Code then tidies numbers and dates, checks the result and marks every value that is not in the PDF's text.
   The document is treated as DATA only: the model never decides the recommendation.
"""
import copy
import hashlib
import json
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from gate import llm

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
MAX_LINES = 1000
EMBEDDED = "invoice.json"
SAMPLES = Path(__file__).resolve().parent.parent / "data" / "invoice_pdfs"
REQUIRED = ("invoice_number", "invoice_date", "lines", "stated_total")   # no supplier or bank account: a person decides
TEXT_FIELDS = ("invoice_id", "invoice_number", "supplier_id", "po_number", "bank_account")   # a number here is read as text
MONEY_FIELDS = ("stated_total", "tax", "other_charges")
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_CURRENCY_WORDS = re.compile(r"(?i)(?<![a-z])(usd|eur|gbp|chf|cad|aud|inr|jpy|rs\.?)(?![a-z])|[$€£₹¥]")
SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY"}


# ---------------------------------------------------------------- tidying values
def clean_number(value):
    """'$1,250.00', '1.250,00 EUR', "1'250.00" and '(40)' as plain numbers. Anything else is returned unchanged."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    negative = text.startswith("(") and text.endswith(")")
    text = _CURRENCY_WORDS.sub("", text.strip("()"))
    text = re.sub(r"[\s'’]", "", text)           # spaces (also non-breaking) and apostrophes group thousands
    if text.endswith("-"):
        text = "-" + text[:-1]
    sign = ""
    if text and text[0] in "+-":
        sign, text = text[0], text[1:]
    if negative:
        sign = "-"
    if not re.fullmatch(r"\d[\d.,]*|\.\d+", text):
        return value
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        whole, _, rest = text.rpartition(decimal)
        if decimal in whole or not re.fullmatch(rf"\d{{1,3}}(\{thousands}\d{{3}})+", whole) or thousands in rest:
            return value
        text = whole.replace(thousands, "") + "." + rest
    elif text.count(",") > 1 or text.count(".") > 1:
        mark = "," if "," in text else "."
        if not re.fullmatch(rf"\d{{1,3}}(\{mark}\d{{3}})+", text):
            return value
        text = text.replace(mark, "")
    elif "," in text:   # one comma: 1,250 is a thousand and a quarter, 2,5 is two and a half
        text = text.replace(",", "") if re.fullmatch(r"[1-9]\d{0,2},\d{3}", text) else text.replace(",", ".")
    return ("-" if sign == "-" else "") + text


def _date_or_none(year, month, day):
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def clean_date(value):
    """Common ways of writing a date, as YYYY-MM-DD. A date that could be read two ways is left unchanged."""
    if not isinstance(value, str):
        return value
    text = value.strip().lower()
    found = None
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text):
        found = _date_or_none(*m.groups())
    elif m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?[\s-]+([a-z]{3,9})\.?,?[\s-]+(\d{4})", text):
        found = _date_or_none(m[3], MONTHS.get(m[2][:3], 0), m[1])
    elif m := re.fullmatch(r"([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", text):
        found = _date_or_none(m[3], MONTHS.get(m[1][:3], 0), m[2])
    elif m := re.fullmatch(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4})", text):
        first, mark, second, year = int(m[1]), m[2], int(m[3]), m[4]
        if first > 12 or first == second or (mark == "." and second <= 12):   # dots are written day first
            found = _date_or_none(year, second, first)
        elif second > 12:
            found = _date_or_none(year, first, second)
    return found or value


def clean(record):
    """A copy of an invoice with numbers, the date and the currency written the standard way. Absent values are dropped."""
    if not isinstance(record, dict):
        return record
    out = {k: v for k, v in record.items() if v is not None}
    for k in MONEY_FIELDS:
        if k in out:
            out[k] = clean_number(out[k])
    if "invoice_date" in out:
        out["invoice_date"] = clean_date(out["invoice_date"])
    if isinstance(out.get("currency"), str):
        currency = out["currency"].strip()
        out["currency"] = SYMBOLS.get(currency, currency.upper())
    if isinstance(out.get("lines"), list):
        out["lines"] = [{**{k: v for k, v in line.items() if v is not None},
                         **{k: clean_number(line[k]) for k in ("quantity", "unit_price") if line.get(k) is not None}}
                        if isinstance(line, dict) else line for line in out["lines"]]
    return out


# ---------------------------------------------------------------- checking
def _num(x):
    try:
        return Decimal(str(x)).is_finite()   # "NaN" and "Infinity" are not amounts
    except InvalidOperation:
        return False


def _single(x):
    """True for text, a number or nothing. Not a list, a group of fields or true/false."""
    return x is None or (isinstance(x, (str, int, float)) and not isinstance(x, bool))


def _as_text(x):
    return x if x is None else str(x)


def _iso_date(x):
    """True only for a real date written YYYY-MM-DD. Dates are compared as text to find earlier invoices."""
    if not isinstance(x, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
        return False
    try:
        date.fromisoformat(x)
        return True
    except ValueError:
        return False


def validate(r):
    """Returns an error message if the invoice is not usable, else None."""
    if not isinstance(r, dict):
        return "The invoice must be one JSON object."
    missing = [k for k in REQUIRED if r.get(k) in (None, "", [])]
    if missing:
        return "Missing fields: " + ", ".join(missing)
    for k in (*TEXT_FIELDS, "currency", "supplier_name"):
        if not _single(r.get(k)):
            return f"'{k}' must be a single value, such as text."
    if not _iso_date(r["invoice_date"]):
        return "'invoice_date' must be a date written as YYYY-MM-DD."
    if not _num(r["stated_total"]):
        return "'stated_total' must be a number."
    for k in ("tax", "other_charges"):
        if r.get(k) not in (None, "") and not _num(r[k]):
            return f"'{k}' must be a number."
    if not isinstance(r["lines"], list) or not r["lines"]:
        return "'lines' must be a non-empty list."
    if len(r["lines"]) > MAX_LINES:
        return f"An invoice can have at most {MAX_LINES} lines."
    for i, l in enumerate(r["lines"], 1):
        if not isinstance(l, dict) or not (l.get("sku") or l.get("description")) or not all(k in l for k in ("quantity", "unit_price")):
            return f"Line {i} needs 'sku' or 'description', plus 'quantity' and 'unit_price'."
        if not _single(l.get("sku")) or not _single(l.get("description")):
            return f"Line {i}: 'sku' and 'description' must be single values, such as text."
        if not _num(l["quantity"]) or not _num(l["unit_price"]):
            return f"Line {i} has a quantity or price that is not a number."
    return None


def normalize(r):
    """Fills optional fields the agents expect."""
    r = {k: _as_text(v) if k in TEXT_FIELDS else v for k, v in r.items()}
    r["lines"] = [{**l, "sku": str(l.get("sku") or l["description"]), "description": str(l.get("description") or l["sku"])}
                  for l in r["lines"]]
    for k in ("invoice_id", "supplier_id", "bank_account"):
        r[k] = r.get(k) or ""
    r["invoice_id"] = r["invoice_id"] or r["invoice_number"]
    r.setdefault("po_number", None)
    r.setdefault("notes", "")
    r.setdefault("status", "received")
    return r


# ---------------------------------------------------------------- is each value really in the file?
def _squash(value):
    return re.sub(r"[\W_]+", "", str(value)).casefold()


def _numbers_in(text):
    found = set()
    for token in re.findall(r"\(?-?\d[\d.,'’]*\)?", text):
        try:
            found.add(Decimal(str(clean_number(token.rstrip(".,")))))
        except InvalidOperation:
            pass
    return found


def _dates_in(text):
    month = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
    patterns = (r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", r"\d{1,2}[-/.]\d{1,2}[-/.]\d{4}",
                rf"\d{{1,2}}(?:st|nd|rd|th)?[\s-]+{month},?[\s-]+\d{{4}}", rf"{month}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}")
    # one pattern at a time, and never starting inside a longer number, so one match cannot swallow another
    return {clean_date(token) for p in patterns for token in re.findall(rf"(?<![\d])(?:{p})", text, re.IGNORECASE)}


def check_against_text(record, text):
    """({field: found in the PDF's text}, [the same for each line]). A scan has no text, so nothing is found.
    Found means the value appears somewhere in the file, not that it was taken from the right place."""
    squashed, numbers = _squash(text), _numbers_in(text)

    def number_there(value):
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return False
        return amount in numbers or -amount in numbers

    checks = {}
    for name, value in record.items():
        if value in (None, ""):
            continue
        if name in ("invoice_number", "supplier_name", "po_number", "bank_account", "supplier_id"):
            checks[name] = bool(_squash(value)) and _squash(value) in squashed
        elif name in MONEY_FIELDS:
            checks[name] = number_there(value)
        elif name == "invoice_date":
            checks[name] = value in _dates_in(text)
        elif name == "currency":
            checks[name] = str(value).casefold() in text.casefold() or any(
                code == value and symbol in text for symbol, code in SYMBOLS.items())
    lines = [isinstance(l, dict) and number_there(l.get("unit_price"))
             and (number_there(l.get("quantity")) or str(l.get("quantity")) == "1")
             for l in record.get("lines") or []]
    return checks, lines


# ---------------------------------------------------------------- reading
@dataclass
class Reading:
    record: dict = None          # the invoice, ready for the agents; None if it cannot be reviewed
    method: str = None           # "embedded" (bundled sample) or "ai"
    error: str = None
    fields: dict = None          # what was read, even when it cannot be reviewed, so it can be corrected
    checks: dict = field(default_factory=dict)       # field -> found in the PDF text
    line_checks: list = field(default_factory=list)
    retryable: bool = False

    def to_check(self):
        """Names of the values a person should compare with the document."""
        names = [k for k, found in self.checks.items() if not found]
        if not all(self.line_checks):
            names.append("lines")
        return names


@lru_cache(maxsize=1)
def trusted_hashes():
    """Fingerprints of the sample PDFs that come with the app."""
    return frozenset(file_hash(path.read_bytes()) for path in SAMPLES.glob("*.pdf"))


def file_hash(data):
    return hashlib.sha256(data).hexdigest()


_cache = OrderedDict()           # (file hash, model) -> Reading, so the same file is not paid for twice
_cache_lock = threading.Lock()
CACHE_SIZE = 100


def _open(data):
    """(document, None) or (None, why it cannot be opened)."""
    import pymupdf   # imported here so the app starts faster
    if len(data) > MAX_BYTES:
        return None, "That file is over 10 MB."
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        if doc.needs_pass:
            return None, "That PDF is password protected. Save it without a password and upload it again."
        pages = doc.page_count
    except Exception:
        return None, "That does not look like a readable PDF."
    if not pages:
        return None, "That PDF has no pages."
    if pages > MAX_PAGES:
        return None, f"That PDF has {pages} pages; the limit is {MAX_PAGES}."
    return doc, None


def _is_scan(doc):
    """True if any page is mostly a picture or has no text to speak of."""
    for page in doc:
        if len(page.get_text().strip()) < 40:
            return True
        area = abs(page.rect.width * page.rect.height) or 1
        if any(abs((b[2] - b[0]) * (b[3] - b[1])) > area / 2 for b in (i["bbox"] for i in page.get_image_info())):
            return True
    return False


def _model_for(doc):
    return llm.scan_model() if _is_scan(doc) else llm.model()


def needs_model(data):
    """True if reading this file would mean a paid call: not a sample, not broken and not read before."""
    if not llm.enabled() or file_hash(data) in trusted_hashes():
        return False
    doc, problem = _open(data)
    if problem:
        return False
    with _cache_lock:
        return (file_hash(data), _model_for(doc)) not in _cache


def _attached(doc):
    try:
        if EMBEDDED in doc.embfile_names():
            record = json.loads(doc.embfile_get(EMBEDDED))
            if not validate(record):
                return normalize(record)
    except Exception:
        pass
    return None


def read_pdf(data):
    """Reads one PDF. Never raises: a problem comes back as Reading.error."""
    try:
        doc, problem = _open(data)
        if problem:
            return Reading(error=problem)
        digest = file_hash(data)
        if digest in trusted_hashes():
            record = _attached(doc)
            if record:
                return Reading(record=record, method="embedded", fields=copy.deepcopy(record))
        model_name = _model_for(doc)
        with _cache_lock:
            if (digest, model_name) in _cache:
                _cache.move_to_end((digest, model_name))
                return copy.deepcopy(_cache[digest, model_name])
        reading = _from_model(doc, data, model_name)
        with _cache_lock:
            _cache[digest, model_name] = copy.deepcopy(reading)
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
        return reading
    except llm.ReadError as error:
        return Reading(error=str(error), method="ai", retryable=error.retryable)
    except Exception:
        return Reading(error="This file could not be read. It may be damaged.")


def _from_model(doc, data, model_name):
    fields = clean(llm.read_invoice(data, model_name))
    text = "\n".join(page.get_text() for page in doc)
    checks, line_checks = check_against_text(fields, text)
    reading = Reading(method="ai", fields=fields, checks=checks, line_checks=line_checks)
    problem = validate(fields)
    if problem:
        reading.error = f"The document was read, but it cannot be reviewed yet. {problem}"
    else:
        reading.record = normalize(fields)
    return reading
