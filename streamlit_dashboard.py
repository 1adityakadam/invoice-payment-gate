import streamlit as st
from invoice_gate import review_invoice
from agents import INVOICES

st.set_page_config(page_title="Invoice Payment Gate", layout="wide")
st.title("Invoice Payment Gate")
st.caption("Review supplier invoices before payment")

invoice_id = st.selectbox("Invoice", list(INVOICES.keys()))

if st.button("Run review", type="primary"):
    st.session_state["result"] = review_invoice(invoice_id)

result = st.session_state.get("result")
if result:
    case = result["case"]
    st.metric("Recommendation", case["recommendation"].replace("_", " "))
    if case["stop_reason"]:
        st.warning(f"Needs a person: {case['stop_reason']}")

    st.subheader("Open concerns")
    for x in case["open_concerns"] or ["None"]:
        st.write("- " + x)
    st.subheader("Explained concerns")
    for x in case["explained_concerns"] or ["None"]:
        st.write("- " + x)

    if case.get("ai_note"):
        st.subheader("AI note")
        st.info(case["ai_note"])

    st.subheader("Agent status")
    st.table([{"Agent": k, "Status": v} for k, v in result["status"].items()])
    with st.expander("Logs"):
        st.code("\n".join(result["logs"]))
