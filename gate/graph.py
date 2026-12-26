from langgraph.graph import StateGraph, END
from gate.agents import *

# GRAPH DEFINITION
graph = StateGraph(AgentState)
graph.add_node("reader", RecordReaderAgent())
graph.add_node("investigator", RiskInvestigatorAgent())
graph.add_node("advocate", SupplierAdvocateAgent())
graph.add_node("writer", CaseWriterAgent())

graph.set_entry_point("reader")
graph.add_edge("reader", "investigator")
graph.add_edge("investigator", "advocate")
graph.add_edge("advocate", "writer")
graph.add_edge("writer", END)

gate_graph = graph.compile()


ORDER = [("reader", "RecordReader"), ("investigator", "RiskInvestigator"), ("advocate", "SupplierAdvocate"), ("writer", "CaseWriter")]


def new_state(invoice_id, invoice=None, allow_note=None):
    return {"invoice_id": invoice_id, "invoice": invoice, "data": None, "concerns": [], "rebuttals": {}, "case": {}, "logs": [],
            "allow_note": allow_note,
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
