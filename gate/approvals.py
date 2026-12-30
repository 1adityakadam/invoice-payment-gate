"""The human approval queue and the audit trail.

An invoice that is not recommended for payment waits in the queue until a person approves or rejects it.
Every review and every decision is also written to an audit log that is only ever added to.

With Supabase both live in Postgres (sql/supabase_setup.sql). Without it they are kept in memory and last
until the server restarts. Queue entries belong to one visitor, are removed by Clear history and expire like
other saved work. Audit events keep ids, rule codes, the recommendation, the decision and the time, never a
PDF, bank account or note, and are not removed.
"""
import hashlib
import logging
import threading
import uuid
from datetime import datetime, timezone

from gate import storage, tracing

log = logging.getLogger(__name__)
QUEUE = "invoice_queue"
AUDIT = "invoice_audit_events"
NEEDS_PERSON = ("reject", "hold_for_person")
DECISIONS = {"approve": "approved", "reject": "rejected"}
NOT_SET_UP = "The approval queue is not available. The site owner needs to run sql/supabase_setup.sql in Supabase."
NOTE_CAP = 500
SERVICE_OWNER = hashlib.sha256(b"invoice-gate-service").hexdigest()   # shared by the API and the MCP server
_MEMORY_CAP = 500
_memory = {QUEUE: [], AUDIT: []}
_lock = threading.Lock()


class Unavailable(Exception):
    """The database could not be used. The message is written for the person using the app."""


def _now():
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- the two stores
def _find(table, limit=100, **match):
    """Rows whose columns equal `match`, newest first."""
    if not storage.enabled():
        with _lock:
            return [dict(r) for r in reversed(_memory[table]) if all(r.get(k) == v for k, v in match.items())][:limit]
    try:
        query = storage._db().table(table).select("*")
        for column, value in match.items():
            query = query.eq(column, value)
        if table == QUEUE:
            query = query.gte("created_at", storage._cutoff())
        return query.order("created_at", desc=True).limit(limit).execute().data
    except Exception as error:
        log.warning("approval lookup failed: %s", type(error).__name__)
        raise Unavailable(NOT_SET_UP) from error


def _add(table, row):
    row = {"id": str(uuid.uuid4()), "created_at": _now(), **row}
    if not storage.enabled():
        with _lock:
            _memory[table].append(row)
            del _memory[table][:-_MEMORY_CAP]
        return row
    try:
        storage._db().table(table).insert(row).execute()
        return row
    except Exception as error:
        log.warning("approval save failed: %s", type(error).__name__)
        raise Unavailable(NOT_SET_UP) from error


def _event(owner, review_id, invoice_id, event, recommendation, codes, fingerprint=None):
    _add(AUDIT, {"visitor_id": owner, "review_id": review_id, "invoice_id": invoice_id, "event": event,
                 "recommendation": recommendation, "codes": codes, "fingerprint": fingerprint})


# ---------------------------------------------------------------- what the app does
def record_review(owner, state, source, fingerprint, allow=None):
    """Writes the audit event and, if a person has to decide, queues the invoice. The same invoice reviewed
    again with the same result is recorded once. `allow()` is asked before anything is written to the database.
    Returns the review id, or None if nothing was recorded."""
    case = state["case"]
    if not owner or not case:
        return None
    recommendation = case["recommendation"]
    codes = [c["code"] for c in state["concerns"]]
    seen = _find(AUDIT, 1, visitor_id=owner, fingerprint=fingerprint, recommendation=recommendation,
                 event="reviewed")
    review_id = seen[0]["review_id"] if seen else state["review_id"]
    queue_it = recommendation in NEEDS_PERSON and not _find(QUEUE, 1, visitor_id=owner, review_id=review_id)
    if seen and not queue_it:
        return review_id
    if storage.enabled() and allow is not None and not allow():
        return None
    if not seen:
        _event(owner, review_id, case["invoice_id"], "reviewed", recommendation, codes, fingerprint)
    if queue_it:
        invoice = (state["data"] or {}).get("invoice") or {}
        supplier = (state["data"] or {}).get("supplier") or {}
        _add(QUEUE, {"visitor_id": owner, "review_id": review_id, "invoice_id": case["invoice_id"],
                     "invoice_number": str(invoice.get("invoice_number", case["invoice_id"])),
                     "supplier": str(supplier.get("name") or invoice.get("supplier_name") or "Unknown supplier"),
                     "total": str(invoice.get("stated_total", "")), "source": source,
                     "recommendation": recommendation, "stop_reason": case["stop_reason"],
                     "concerns": case["open_concerns"], "codes": codes, "status": "pending", "note": None,
                     "decided_at": None})
        _event(owner, review_id, case["invoice_id"], "queued", recommendation, codes)
    return review_id


def items(owner, status=None, limit=50):
    match = {"visitor_id": owner} | ({"status": status} if status else {})
    return _find(QUEUE, limit, **match)


def decide(owner, item_id, decision, note=""):
    """A person's decision on a queued invoice. Returns (ok, message).
    Approving goes against the recommendation, so it needs a reason."""
    note = " ".join(str(note or "").split())[:NOTE_CAP]
    if decision not in DECISIONS:
        return False, "The decision must be approve or reject."
    if decision == "approve" and not note:
        return False, "Write a short reason before approving. The checks did not recommend payment."
    try:
        found = _find(QUEUE, 1, visitor_id=owner, id=item_id)
        if not found:
            return False, "That invoice is not in your queue."
        item = found[0]
        changes = {"status": DECISIONS[decision], "note": note or None, "decided_at": _now()}
        if not _update(owner, item_id, changes):
            return False, "That invoice has already been decided."
        _event(owner, item["review_id"], item["invoice_id"], DECISIONS[decision], item["recommendation"],
               item["codes"])
    except Unavailable as error:
        return False, str(error)
    tracing.decision(item["review_id"], item["invoice_id"], DECISIONS[decision], item["recommendation"])
    return True, f"Invoice {item['invoice_number']} {DECISIONS[decision]}."


def _update(owner, item_id, changes):
    """Changes a queue entry only while it is still pending, so two decisions cannot both win."""
    if not storage.enabled():
        with _lock:
            for row in _memory[QUEUE]:
                if row["id"] == item_id and row["visitor_id"] == owner and row["status"] == "pending":
                    row.update(changes)
                    return True
        return False
    try:
        return bool(storage._db().table(QUEUE).update(changes).eq("id", item_id).eq("visitor_id", owner)
                    .eq("status", "pending").execute().data)
    except Exception as error:
        log.warning("decision failed: %s", type(error).__name__)
        raise Unavailable(NOT_SET_UP) from error


def audit(owner, review_id=None, limit=200):
    """This owner's audit events, oldest first."""
    match = {"visitor_id": owner} | ({"review_id": review_id} if review_id else {})
    return list(reversed(_find(AUDIT, limit, **match)))


def clear(owner):
    """Removes this visitor's queue. The audit log stays."""
    if not owner:
        return
    if not storage.enabled():
        with _lock:
            _memory[QUEUE][:] = [r for r in _memory[QUEUE] if r["visitor_id"] != owner]
        return
    try:
        storage._db().table(QUEUE).delete().eq("visitor_id", owner).execute()
    except Exception as error:
        log.warning("queue clear failed: %s", type(error).__name__)
