"""REST API: uvicorn api:app

Every route under /v1 needs the header X-API-Key to match API_KEY. Without API_KEY those routes are closed.
Invoices checked here, and by the MCP server, share one approval queue and audit log.
"""
from __future__ import annotations

import hmac
import os
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from gate import approvals, intake, limits, pdf_reader, service

app = FastAPI(title="Invoice Payment Gate API", version="1.0")


def require_key(x_api_key: str = Header(default="")) -> None:
    expected = os.getenv("API_KEY", "")
    if not expected:
        raise HTTPException(503, "The API is not enabled on this server. Set API_KEY.")
    if not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "Missing or wrong X-API-Key.")


Keyed = [Depends(require_key)]


def _ip(request: Request) -> str:
    return limits.pick_ip(request.headers, request.client.host if request.client else None)


class ReviewRequest(BaseModel):
    sample_id: Optional[str] = None
    invoice: Optional[dict] = None
    note: bool = False      # ask the model for the short AI note (counts against the request limits)


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=approvals.NOTE_CAP)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/reviews", dependencies=Keyed)
def review(body: ReviewRequest, request: Request) -> dict:
    if (body.sample_id is None) == (body.invoice is None):
        raise HTTPException(422, "Send either sample_id or invoice.")
    allow = intake.Charge(_ip(request)) if body.note else (lambda: False)
    try:
        if body.sample_id is not None:
            return service.check(sample_id=body.sample_id, allow_note=allow)
        return service.check(service.record_from(body.invoice), allow_note=allow)
    except ValueError as error:
        raise HTTPException(422, str(error))


@app.post("/v1/reviews/pdf", dependencies=Keyed)
def review_pdf(request: Request, file: UploadFile = File(...)) -> dict:
    data = file.file.read(pdf_reader.MAX_BYTES + 1)
    job = intake.read_files([(file.filename or "invoice.pdf", data)], _ip(request))[0]
    if job["error"]:
        raise HTTPException(429 if job["charge"].refused else 422, job["error"])
    result = service.check(job["invoice"], source=job["source"], allow_note=job["charge"])
    unread = [name for name, found in job["checks"].items() if not found]
    return result | {"compare_with_document": unread}


@app.get("/v1/approvals", dependencies=Keyed)
def list_approvals(status: Optional[Literal["pending", "approved", "rejected"]] = None) -> dict:
    try:
        return {"items": approvals.items(approvals.SERVICE_OWNER, status)}
    except approvals.Unavailable as error:
        raise HTTPException(503, str(error))


@app.post("/v1/approvals/{item_id}", dependencies=Keyed)
def decide(item_id: str, body: Decision) -> dict:
    ok, message = approvals.decide(approvals.SERVICE_OWNER, item_id, body.decision, body.note)
    if not ok:
        raise HTTPException(409, message)
    return {"message": message}


@app.get("/v1/audit", dependencies=Keyed)
def audit(review_id: Optional[str] = None) -> dict:
    try:
        return {"events": approvals.audit(approvals.SERVICE_OWNER, review_id)}
    except approvals.Unavailable as error:
        raise HTTPException(503, str(error))
