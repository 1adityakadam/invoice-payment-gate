from langgraph.graph import StateGraph, END
from agents import *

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


def review_invoice(invoice_id):
    state = {"invoice_id": invoice_id, "data": None, "concerns": [], "rebuttals": {}, "case": {}, "logs": [],
             "status": {"RecordReader": "Pending", "RiskInvestigator": "Pending",
                        "SupplierAdvocate": "Pending", "CaseWriter": "Pending"}}
    return gate_graph.invoke(state)


if __name__ == "__main__":
    import sys
    for iid in sys.argv[1:] or ["INV-001", "INV-002"]:
        print(iid, review_invoice(iid)["case"])
