"""One way in for the API and the MCP server, so both run the same checks as the web app."""
import json

from gate import approvals, intake
from gate.agents import INVOICES
from gate.graph import review_invoice


def record_from(data):
    """A tidied, checked invoice from a plain dict. Raises ValueError saying what is wrong."""
    job = intake.read_json(json.dumps(data), ip="service")
    if job["error"]:
        raise ValueError(job["error"])
    return job["invoice"]


def check(record=None, sample_id=None, source="json", allow_note=lambda: False, owner=approvals.SERVICE_OWNER):
    """Reviews one invoice and records it. Returns the case, with a review id and whether a person must decide."""
    if record is None:
        if sample_id not in INVOICES:
            raise ValueError(f"There is no sample invoice {sample_id}.")
        state, source, fingerprint = (review_invoice(sample_id, allow_note=allow_note), "sample",
                                      intake.record_hash(sample_id))
    else:
        state = review_invoice(record["invoice_id"], record, allow_note=allow_note)
        fingerprint = intake.record_hash(record)
    case = state["case"]
    try:
        review_id, warning = approvals.record_review(owner, state, source, fingerprint), None
    except approvals.Unavailable as error:
        review_id, warning = None, str(error)
    out = {"review_id": review_id, **case, "needs_person": case["recommendation"] != "approve"}
    return out | ({"warning": warning} if warning else {})
