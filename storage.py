"""Supabase storage for uploaded invoice PDFs and review results.

Needs SUPABASE_URL and SUPABASE_SERVICE_KEY (server-side only, never in the browser).
If they are not set, every function here quietly does nothing and the app still works.
"""
import os
import uuid
from dotenv import load_dotenv

load_dotenv()
BUCKET = os.getenv("SUPABASE_BUCKET", "invoice-pdfs")
_client = None


def enabled():
    return bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_KEY"))


def _db():
    global _client
    if _client is None:
        from supabase import create_client
        _client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    return _client


def save_review(pdf_bytes, filename, record, report, source):
    """Stores the PDF (private bucket) and one row with the result. Returns (ok, message)."""
    if not enabled():
        return False, "Supabase is not configured, so nothing was saved."
    try:
        path = f"{uuid.uuid4()}/{record['invoice_id']}.pdf" if pdf_bytes else None
        if pdf_bytes:
            _db().storage.from_(BUCKET).upload(path, pdf_bytes, {"content-type": "application/pdf"})
        _db().table("invoice_reviews").insert({
            "record_id": record["invoice_id"], "source": source, "file_name": filename, "file_path": path,
            "verdict": report["recommendation"], "report": report, "record": record}).execute()
        return True, "Saved to Supabase."
    except Exception as e:
        return False, f"Could not save to Supabase: {type(e).__name__}"


def recent_reviews(limit=15):
    if not enabled():
        return []
    try:
        return (_db().table("invoice_reviews").select("id,created_at,record_id,source,file_name,file_path,verdict")
                .order("created_at", desc=True).limit(limit).execute().data)
    except Exception:
        return []


def pdf_link(path, seconds=600):
    """Short-lived link to a stored PDF (the bucket is private)."""
    try:
        return _db().storage.from_(BUCKET).create_signed_url(path, seconds)["signedURL"]
    except Exception:
        return None


def pdf_links(paths, seconds=600):
    """Short-lived links for many stored PDFs in one request. Returns {path: url}."""
    paths = [p for p in paths if p]
    if not paths:
        return {}
    try:
        res = _db().storage.from_(BUCKET).create_signed_urls(paths, seconds)
        return {r["path"]: r["signedURL"] for r in res if r.get("signedURL") and r.get("path")}
    except Exception:
        return {}


def download(path):
    """Bytes of one stored PDF, or None."""
    try:
        return _db().storage.from_(BUCKET).download(path)
    except Exception:
        return None
