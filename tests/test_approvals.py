"""Routing, the approval queue, the audit log, the API and the MCP tools. All offline."""
import asyncio
import json
import sys

import pytest
from fastapi.testclient import TestClient
from mcp import Client

import api
import mcp_server
from gate import approvals, graph, tracing

KEY = {"X-API-Key": "secret"}
OWNER = "a" * 64


@pytest.fixture(autouse=True)
def empty_store(monkeypatch):
    for rows in approvals._memory.values():
        rows.clear()
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST", "API_KEY"):
        monkeypatch.setenv(name, "")


def path(sample_id):
    return [agent for _, agent, _ in graph.stream_review(sample_id)]


# ---------------------------------------------------------------- routing
def test_exceptions_are_investigated_and_clean_invoices_are_not():
    assert path("INV-002") == ["RecordReader", "RiskInvestigator", "SupplierAdvocate", "CaseWriter"]
    assert path("INV-010") == ["RecordReader", "RiskInvestigator", "CaseWriter"]        # nothing to explain
    assert path("INV-005") == ["RecordReader", "RiskInvestigator", "CaseWriter"]        # changed bank: a person
    assert path("missing") == ["RecordReader", "CaseWriter"]
    state = graph.review_invoice("INV-010")
    assert state["status"]["SupplierAdvocate"] == "Skipped" and state["case"]["recommendation"] == "approve"


def test_next_agent_follows_the_same_routes():
    agents = list(graph.stream_review("INV-005"))
    assert [graph.next_agent(a, s) for _, a, s in agents] == ["RiskInvestigator", "CaseWriter", None]


# ---------------------------------------------------------------- queue and audit
def record(sample_id, fingerprint=None, owner=OWNER):
    return approvals.record_review(owner, graph.review_invoice(sample_id), "sample", fingerprint or sample_id)


def test_only_invoices_not_recommended_for_payment_are_queued():
    record("INV-010")
    record("INV-005")
    record("INV-002")
    assert sorted(i["invoice_id"] for i in approvals.items(OWNER)) == ["INV-002", "INV-005"]
    assert [e["event"] for e in approvals.audit(OWNER)] == ["reviewed", "reviewed", "queued", "reviewed", "queued"]
    assert approvals.items("b" * 64) == [] and approvals.audit("b" * 64) == []


def test_the_same_review_is_recorded_once():
    assert record("INV-005") == record("INV-005")
    assert len(approvals.items(OWNER)) == 1 and len(approvals.audit(OWNER)) == 2


def test_a_decision_is_made_once_and_approving_needs_a_reason():
    review_id = record("INV-005")
    item = approvals.items(OWNER)[0]
    assert approvals.decide(OWNER, item["id"], "approve", "  ")[0] is False
    assert approvals.decide("b" * 64, item["id"], "reject")[0] is False       # someone else's
    assert approvals.decide(OWNER, item["id"], "approve", "Confirmed the new account by phone")[0]
    assert approvals.decide(OWNER, item["id"], "reject")[0] is False
    assert approvals.items(OWNER)[0]["status"] == "approved"
    trail = approvals.audit(OWNER, review_id)
    assert [e["event"] for e in trail] == ["reviewed", "queued", "approved"]
    assert "XX00" not in json.dumps(trail) and "phone" not in json.dumps(trail)   # no bank account, no note


def test_clearing_history_removes_the_queue_and_keeps_the_audit_log():
    review_id = record("INV-005")
    approvals.clear(OWNER)
    assert approvals.items(OWNER) == [] and len(approvals.audit(OWNER)) == 2
    assert record("INV-005") == review_id                      # queued again under the same review
    assert len(approvals.items(OWNER)) == 1


def test_a_refused_limit_records_nothing_in_the_database(monkeypatch):
    monkeypatch.setattr(approvals.storage, "enabled", lambda: True)
    monkeypatch.setattr(approvals, "_find", lambda *a, **k: [])
    monkeypatch.setattr(approvals, "_add", lambda *a: pytest.fail("wrote despite the limit"))
    state = graph.review_invoice("INV-005")
    assert approvals.record_review(OWNER, state, "sample", "x", allow=lambda: False) is None


# ---------------------------------------------------------------- API
def test_the_api_is_closed_without_a_key(monkeypatch):
    client = TestClient(api.app)
    assert client.get("/health").status_code == 200
    assert client.post("/v1/reviews", json={"sample_id": "INV-001"}).status_code == 503
    monkeypatch.setenv("API_KEY", "secret")
    assert client.get("/v1/approvals", headers={"X-API-Key": "no"}).status_code == 401


def test_review_decide_and_audit_over_rest(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    client = TestClient(api.app)
    out = client.post("/v1/reviews", json={"sample_id": "INV-005"}, headers=KEY).json()
    assert out["recommendation"] == "hold_for_person" and out["needs_person"] and out["review_id"]
    item = client.get("/v1/approvals?status=pending", headers=KEY).json()["items"][0]
    url = f"/v1/approvals/{item['id']}"
    assert client.post(url, json={"decision": "approve"}, headers=KEY).status_code == 409
    assert client.post(url, json={"decision": "reject"}, headers=KEY).status_code == 200
    events = client.get(f"/v1/audit?review_id={out['review_id']}", headers=KEY).json()["events"]
    assert [e["event"] for e in events] == ["reviewed", "queued", "rejected"]


def test_an_invoice_sent_as_json_is_checked(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    client = TestClient(api.app)
    invoice = {"invoice_number": "A-9", "invoice_date": "2026-12-01", "supplier_id": "SUP-1", "po_number": "PO-100",
               "bank_account": "XX00-1111", "stated_total": "60.00",
               "lines": [{"sku": "SKU-A", "quantity": "10", "unit_price": "6.00"}]}
    out = client.post("/v1/reviews", json={"invoice": invoice}, headers=KEY).json()
    assert out["recommendation"] == "reject" and any(c.startswith("PRICE_OVER_PO") for c in out["open_concerns"])
    assert client.post("/v1/reviews", json={"invoice": {"lines": []}}, headers=KEY).status_code == 422
    assert client.post("/v1/reviews", json={}, headers=KEY).status_code == 422
    assert client.post("/v1/reviews", json={"sample_id": "nope"}, headers=KEY).status_code == 422


def test_a_pdf_can_be_sent_to_the_api(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    client = TestClient(api.app)
    with open("data/invoice_pdfs/INV-002.pdf", "rb") as f:
        out = client.post("/v1/reviews/pdf", files={"file": ("x.pdf", f.read())}, headers=KEY)
    assert out.status_code == 200 and out.json()["recommendation"] == "reject"
    bad = client.post("/v1/reviews/pdf", files={"file": ("x.pdf", b"not a pdf")}, headers=KEY)
    assert bad.status_code == 422


# ---------------------------------------------------------------- MCP
def test_mcp_tools_check_invoices_and_cannot_decide():
    async def go():
        async with Client(mcp_server.server) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            checked = await client.call_tool("check_sample_invoice", {"invoice_id": "INV-005"})
            waiting = await client.call_tool("list_pending_approvals", {})
            return names, checked, waiting

    names, checked, waiting = asyncio.run(go())
    assert {"check_invoice", "check_sample_invoice", "get_purchase_order", "get_audit_trail"} <= names
    assert not any(word in name for name in names for word in ("approve_", "decide", "reject"))
    assert "hold_for_person" in checked.content[0].text and "INV-005" in waiting.content[0].text


# ---------------------------------------------------------------- tracing
def test_without_keys_nothing_is_traced(monkeypatch):
    monkeypatch.setattr(tracing, "client", lambda: pytest.fail("Langfuse was used without keys"))
    graph.review_invoice("INV-002")
    tracing.decision("x", "INV-002", "rejected", "reject")


def test_a_tracing_failure_does_not_stop_a_review(monkeypatch):
    monkeypatch.setattr(tracing, "enabled", lambda: True)

    def broken():
        raise RuntimeError("cannot reach Langfuse")

    monkeypatch.setattr(tracing, "client", broken)
    assert graph.review_invoice("INV-002")["case"]["recommendation"] == "reject"
    tracing.decision("x", "INV-002", "rejected", "reject")
