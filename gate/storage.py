"""Supabase storage for uploaded invoice PDFs and review results, private to each browser.

Needs SUPABASE_URL and SUPABASE_SERVICE_KEY (server-side only, never in the browser).
If they are not set, every function here quietly does nothing and the app still works.

Every row carries the hash of the browser's random ID. Reading and deleting always filter on it.
Rows that carry one are deleted after RETAIN_DAYS. Rows saved before this column existed have none:
they are never shown and never deleted by the app.
"""
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
log = logging.getLogger(__name__)
BUCKET = os.getenv("SUPABASE_BUCKET", "invoice-pdfs")
TABLE = "invoice_reviews"
RETAIN_DAYS = 7
NOT_SET_UP = "Saved history is not available. The site owner needs to run sql/supabase_setup.sql in Supabase."
_client = None
_lock = threading.Lock()
_next_purge = 0.0


def enabled():
    return bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_KEY"))


def _db():
    global _client
    with _lock:
        if _client is None:
            from supabase import create_client
            _client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    return _client


def _table():
    return _db().table(TABLE)


def _cutoff():
    return (datetime.now(timezone.utc) - timedelta(days=RETAIN_DAYS)).isoformat()


def _safe_name(value):
    """A file name made from text that came out of a document."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(value))[:60].strip("-") or "invoice"


def save_review(pdf_bytes, filename, record, report, source, visitor_id, file_hash, allow=None):
    """Stores the PDF (private bucket) and one row with the result, once per visitor and file.
    `allow()` is asked before anything new is written. Returns (ok, message)."""
    if not enabled():
        return False, "Supabase is not configured, so nothing was saved."
    if not visitor_id:
        return False, "Nothing was saved."
    purge_old()
    try:
        # this also proves the new columns exist, before any file is uploaded
        found = (_table().select("id").eq("visitor_id", visitor_id).eq("file_hash", file_hash)
                 .gte("created_at", _cutoff()).limit(1).execute().data)
    except Exception as e:
        log.warning("history lookup failed: %s", type(e).__name__)
        return False, NOT_SET_UP
    if found:
        return True, "Already in your history."
    if allow is not None and not allow():
        return False, "Not saved: the request limit was reached."
    path = f"{uuid.uuid4()}/{_safe_name(record['invoice_id'])}.pdf" if pdf_bytes else None
    try:
        if pdf_bytes:
            _db().storage.from_(BUCKET).upload(path, pdf_bytes, {"content-type": "application/pdf"})
        _table().insert({
            "record_id": record["invoice_id"], "source": source, "file_name": filename, "file_path": path,
            "verdict": report["recommendation"], "report": report, "record": record,
            "visitor_id": visitor_id, "file_hash": file_hash}).execute()
        return True, "Saved to your history."
    except Exception as e:
        log.warning("save failed: %s", type(e).__name__)
        if path:   # do not leave a file behind that no row points to
            try:
                _db().storage.from_(BUCKET).remove([path])
            except Exception:
                pass
        return False, f"Could not save to Supabase: {type(e).__name__}"


def recent_reviews(visitor_id, limit=10, offset=0):
    """(this visitor's saved reviews, newest first, one more than `limit` if there are more; error message or None)."""
    if not enabled() or not visitor_id:
        return [], None
    purge_old()
    try:
        rows = (_table().select("id,created_at,record_id,source,file_name,file_path,verdict")
                .eq("visitor_id", visitor_id).gte("created_at", _cutoff())
                .order("created_at", desc=True).range(offset, offset + limit).execute().data)
        return rows, None
    except Exception as e:
        log.warning("history load failed: %s", type(e).__name__)
        return [], NOT_SET_UP


def _delete(select):
    """Deletes the rows the query returns, and their files first so that a failure can be tried again."""
    removed = 0
    while True:
        rows = select().limit(100).execute().data
        if not rows:
            return removed
        paths = [r["file_path"] for r in rows if r.get("file_path")]
        if paths:
            _db().storage.from_(BUCKET).remove(paths)
        deleted = _table().delete().in_("id", [r["id"] for r in rows]).execute().data
        if not deleted:
            raise RuntimeError("rows were not deleted")
        removed += len(rows)


def clear_history(visitor_id):
    """Deletes this visitor's rows and PDFs, and nobody else's. Returns (ok, message)."""
    if not enabled():
        return True, "History cleared."
    if not visitor_id:
        return False, "There is no history to clear."
    try:
        n = _delete(lambda: _table().select("id,file_path").eq("visitor_id", visitor_id))
        return True, f"Deleted {n} saved review{'s' if n != 1 else ''}."
    except Exception as e:
        log.warning("clear failed: %s", type(e).__name__)
        return False, "Could not clear the saved history. Try again."


def purge_old(now=None):
    """Deletes visitor rows older than RETAIN_DAYS, at most once an hour. Rows without a visitor are left alone."""
    global _next_purge
    now = time.time() if now is None else now
    if not enabled() or now < _next_purge:
        return 0
    _next_purge = now + 3600
    try:
        cutoff = _cutoff()
        try:   # the approval queue expires with the reviews it came from
            _db().table("invoice_queue").delete().lt("created_at", cutoff).execute()
        except Exception as e:
            log.warning("queue purge failed: %s", type(e).__name__)
        return _delete(lambda: _table().select("id,file_path").not_.is_("visitor_id", "null").lt("created_at", cutoff))
    except Exception as e:
        log.warning("purge failed: %s", type(e).__name__)
        return 0


def download(path):
    """Bytes of one stored PDF, or None. Only pass paths that came from this visitor's own rows."""
    try:
        return _db().storage.from_(BUCKET).download(path)
    except Exception:
        return None
