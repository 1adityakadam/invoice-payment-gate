"""The Approvals page: invoices the checks would not pay wait here for a person."""
import streamlit as st

from gate import approvals, storage, visitor
from ui import design
from ui.common import money, pill, plain, pretty_when
from ui.review import split_concern


def _decide(item_id, decision):
    note = st.session_state.get(f"note_{item_id}", "")
    st.session_state["decision_message"] = approvals.decide(visitor.visitor_id(), item_id, decision, note)


def _pending(item):
    with st.container(border=True, key=f"box_queue_{item['id']}"):
        top, side = st.columns([3, 1])
        top.markdown(f"**Invoice {plain(item['invoice_number'])}** from {plain(item['supplier'])}")
        top.caption(f"Total {plain(money(item['total']))} · Queued {pretty_when(item['created_at'])}")
        side.markdown(pill(item["recommendation"]), unsafe_allow_html=True)
        for concern in item["concerns"]:
            label, detail = split_concern(concern)
            st.markdown(f"- {plain(label)}: {plain(detail)}")
        st.text_input("Reason (needed to approve)", key=f"note_{item['id']}", max_chars=approvals.NOTE_CAP)
        with st.container(horizontal=True):
            st.button("Approve payment", key=f"ok_{item['id']}", icon=":material/check:", on_click=_decide,
                      args=(item["id"], "approve"))
            st.button("Reject invoice", key=f"no_{item['id']}", type="primary", icon=":material/close:",
                      on_click=_decide, args=(item["id"], "reject"))


def page_approvals():
    design.page_head("Approvals", "Waiting for", "a person",
                     "The checks recommend. You decide, and every decision is written to the audit log.")
    if not storage.enabled():
        st.info("The queue and audit log are kept until the server restarts. Connect Supabase to keep them.")
    if message := st.session_state.pop("decision_message", None):
        (st.success if message[0] else st.error)(message[1])
    owner = visitor.visitor_id()
    try:
        rows = approvals.items(owner)
        events = approvals.audit(owner)
    except approvals.Unavailable as error:
        st.error(str(error))
        return

    waiting = [r for r in rows if r["status"] == "pending"]
    st.caption(f"{len(waiting)} waiting")
    if not waiting:
        st.write("Nothing is waiting. Invoices recommended for rejection or hold appear here after a review.")
    for item in waiting:
        _pending(item)

    decided = [r for r in rows if r["status"] != "pending"]
    if decided:
        with st.container(border=True, key="box_decided"):
            st.markdown("**Decided**")
            st.dataframe([{"Invoice": r["invoice_number"], "Supplier": r["supplier"], "Decision": r["status"],
                           "Reason": r["note"] or "", "When": pretty_when(r["decided_at"])} for r in decided],
                         hide_index=True, width="stretch")
    if events:
        with st.expander("Audit log"):
            st.dataframe([{"When": pretty_when(e["created_at"]), "Invoice": e["invoice_id"], "Event": e["event"],
                           "Recommendation": e["recommendation"].replace("_", " "), "Rules": ", ".join(e["codes"])}
                          for e in events], hide_index=True, width="stretch")
