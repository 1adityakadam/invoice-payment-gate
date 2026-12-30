"""The four agents wired together. Command line: python -m gate.graph INV-002 INV-004

    reader -> investigator -> advocate -> writer     an exception is investigated before the case is written
    reader -> investigator -------------> writer     nothing to explain: clean, or only holds a person must see
    reader -----------------------------> writer     there is no invoice to check
"""
import uuid

from langgraph.graph import StateGraph, END

from gate import tracing
from gate.agents import (AgentState, CaseWriterAgent, RecordReaderAgent, RiskInvestigatorAgent,
                         SupplierAdvocateAgent)


def after_reader(state):
    return "investigator" if state["data"] is not None else "writer"


def after_investigator(state):
    """The advocate only investigates concerns it may explain. A hold goes straight to a person."""
    return "advocate" if any(not c["hold"] for c in state["concerns"]) else "writer"


# GRAPH DEFINITION
graph = StateGraph(AgentState)
graph.add_node("reader", tracing.traced("RecordReader", RecordReaderAgent()))
graph.add_node("investigator", tracing.traced("RiskInvestigator", RiskInvestigatorAgent()))
graph.add_node("advocate", tracing.traced("SupplierAdvocate", SupplierAdvocateAgent()))
graph.add_node("writer", tracing.traced("CaseWriter", CaseWriterAgent()))

graph.set_entry_point("reader")
graph.add_conditional_edges("reader", after_reader, ["investigator", "writer"])
graph.add_conditional_edges("investigator", after_investigator, ["advocate", "writer"])
graph.add_edge("advocate", "writer")
graph.add_edge("writer", END)

gate_graph = graph.compile()


ORDER = [("reader", "RecordReader"), ("investigator", "RiskInvestigator"), ("advocate", "SupplierAdvocate"), ("writer", "CaseWriter")]
_ROUTES = {"RecordReader": after_reader, "RiskInvestigator": after_investigator, "SupplierAdvocate": lambda s: "writer"}


def next_agent(agent, state):
    """The agent that runs after `agent`, or None after the last one."""
    return dict(ORDER)[_ROUTES[agent](state)] if agent in _ROUTES else None


def new_state(invoice_id, invoice=None, allow_note=None):
    return {"invoice_id": invoice_id, "invoice": invoice, "data": None, "concerns": [], "rebuttals": {}, "case": {}, "logs": [],
            "allow_note": allow_note, "review_id": str(uuid.uuid4()),
            "status": {"RecordReader": "Pending", "RiskInvestigator": "Pending",
                       "SupplierAdvocate": "Pending", "CaseWriter": "Pending"}}


def review_invoice(invoice_id, invoice=None, allow_note=None):
    """Review a sample invoice by id, or any invoice dict passed in `invoice`."""
    return gate_graph.invoke(new_state(invoice_id, invoice, allow_note))


def stream_review(invoice_id, invoice=None, allow_note=None):
    """Yields (node, agent_name, state) after each agent finishes, so a UI can show live progress."""
    state = new_state(invoice_id, invoice, allow_note)
    for update in gate_graph.stream(state, stream_mode="updates"):
        node = next(iter(update))
        yield node, dict(ORDER)[node], update[node]


if __name__ == "__main__":   # python -m gate.graph INV-001 INV-002
    import sys
    for iid in sys.argv[1:] or ["INV-001", "INV-002"]:
        print(iid, review_invoice(iid)["case"])
    tracing.flush()
