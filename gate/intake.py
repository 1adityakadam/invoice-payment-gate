"""Gets invoices ready for review: the request limits, reading several PDFs at once, and pasted JSON."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed

from gate import limits, pdf_reader

LIMITS = limits.Limits(burst=20, burst_seconds=600, daily=60, site_daily=300)   # units are documents
AT_ONCE = 3                  # files read at the same time, for one batch and across all visitors
MAX_FILES = 10
PASTE_CAP = 100_000          # characters of pasted or uploaded JSON


class Charge:
    """Counts one document against the limits, once, the first time something paid is about to happen.
    Call it before a model call or a new saved row. False means stop; `refused` says why."""

    def __init__(self, ip):
        self.ip, self.paid, self.refused = ip, False, None

    def __call__(self):
        if not self.paid:
            self.refused = limits.take(LIMITS, 1, ip=self.ip)
            self.paid = self.refused is None
        return self.paid


def _job(name, charge, **values):
    return {"name": name, "invoice": None, "invoice_id": None, "source": None, "method": None, "pdf": None,
            "error": None, "fields": None, "checks": {}, "line_checks": [], "hash": "", "retryable": False,
            "charge": charge, **values}


def _read_one(name, data, charge):
    try:
        with limits.slot("read", AT_ONCE, wait=60):
            reading = pdf_reader.read_pdf(data)
    except limits.Busy as busy:
        return _job(name, charge, error=str(busy), pdf=data, retryable=True)
    record = reading.record
    return _job(name, charge, invoice=record, invoice_id=record["invoice_id"] if record else None,
                source=f"pdf-{reading.method}" if reading.method else None, method=reading.method, pdf=data,
                error=reading.error, fields=reading.fields, checks=reading.checks, line_checks=reading.line_checks,
                hash=pdf_reader.file_hash(data), retryable=reading.retryable)


def read_files(files, ip, progress=None):
    """One job per (name, bytes), in the order given. Up to AT_ONCE files are read at the same time.
    A file that fails, for any reason, becomes a job with an error and never stops the others."""
    jobs, waiting = [None] * len(files), []
    for i, (name, data) in enumerate(files):
        charge = Charge(ip)
        try:
            paid = pdf_reader.needs_model(data)
            if paid and not charge():   # decided here, before any thread, so a batch cannot slip past the limit
                jobs[i] = _job(name, charge, error=charge.refused, pdf=data, retryable=True)
            else:
                waiting.append((i, name, data, charge))
        except Exception:
            jobs[i] = _job(name, charge, error="This file could not be read. It may be damaged.")
    done = len(files) - len(waiting)
    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        futures = {pool.submit(_read_one, name, data, charge): (i, name, charge) for i, name, data, charge in waiting}
        for future in as_completed(futures):
            i, name, charge = futures[future]
            try:
                jobs[i] = future.result()
            except Exception:
                jobs[i] = _job(name, charge, error="This file could not be read. It may be damaged.")
            done += 1
            if progress:
                progress(done, len(files))
    return jobs


def read_json(text, ip):
    """The job for pasted or uploaded JSON."""
    charge, record, error = Charge(ip), None, None
    if not text:
        error = "Upload a JSON file or paste an invoice first."
    elif len(text) > PASTE_CAP:
        error = f"That JSON is too long. The limit is {PASTE_CAP:,} characters."
    else:
        try:
            record = pdf_reader.clean(json.loads(text))
            error = pdf_reader.validate(record)
        except json.JSONDecodeError as e:
            error = f"That is not valid JSON: {e}"
        except RecursionError:
            error = "That JSON is nested too deeply."
    record = None if error else pdf_reader.normalize(record)
    return _job(record["invoice_id"] if record else "Pasted JSON", charge, invoice=record,
                invoice_id=record["invoice_id"] if record else None, source="json", error=error,
                fields=record, hash=record_hash(record) if record else "")


def sample_job(sample_id, ip):
    return _job(sample_id, Charge(ip), invoice_id=sample_id, source="sample", hash=record_hash(sample_id))


def record_hash(value):
    """Lets the same sample or the same JSON be saved once."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()
