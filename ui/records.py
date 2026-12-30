"""The Past Reviews page and the Suppliers and POs page."""
import streamlit as st

from gate import approvals, storage, visitor
from gate.agents import POS, SUPPLIERS
from ui import design
from ui.common import SOURCE, pill, plain, pretty_when
from ui.review import first_page_png

PAGE_SIZE = 10
VIEW_DPI = 80


@st.cache_resource(ttl=300, show_spinner=False, max_entries=10)
def stored_pdf(path):
    """One stored PDF and its page image, fetched and rendered once when View PDF is clicked. The path only ever
    comes from the visitor's own rows. A failed fetch raises, so a failure is never cached."""
    data = storage.download(path)
    if not data:
        raise LookupError(path)
    return data, first_page_png(data, VIEW_DPI)


@st.dialog("Stored invoice PDF", width="large")
def view_pdf(path, record_id):
    try:
        with st.spinner("Loading this PDF"):
            data, png = stored_pdf(path)
    except Exception:
        st.error("Could not load this PDF.")
        return
    st.image(png, caption=plain(f"{record_id}, page 1"), width="stretch")
    st.download_button("Download PDF", data, file_name=f"{record_id}.pdf", mime="application/pdf", width="stretch",
                       icon=":material/download:")


def _load(offset=0):
    """Fetches one page of this visitor's saved reviews. Kept only in this session, never shared between visitors."""
    rows, error = storage.recent_reviews(visitor.visitor_id(), PAGE_SIZE, offset)
    st.session_state["history_error"] = error
    if error:
        st.session_state.pop("saved_rows", None)
        return
    before = st.session_state.get("saved_rows", []) if offset else []
    st.session_state["saved_rows"] = before + rows[:PAGE_SIZE]
    st.session_state["more_rows"] = len(rows) > PAGE_SIZE


def _clear():
    ok, message = storage.clear_history(visitor.visitor_id())
    if ok:
        approvals.clear(visitor.visitor_id())
        for name in ("history", "saved_rows", "more_rows", "history_error"):
            st.session_state.pop(name, None)
        for result in st.session_state.get("results") or []:
            result["saved"] = None
        stored_pdf.clear()
    st.session_state.update(confirm_clear=False, clear_message=(ok, message))


def _confirm(value):
    st.session_state.update(confirm_clear=value, clear_message=None)


def page_history():
    design.page_head("History", "Past", "Reviews")
    on = storage.enabled()
    if on:
        st.caption(f"Saved reviews are private to this browser (a random ID kept in a cookie) and deleted after "
                   f"{storage.RETAIN_DAYS} days. Another browser or a private window starts empty.")
    else:
        st.info("Reviews are only kept for this visit. Connect Supabase to keep them (see README).")

    loaded = "saved_rows" in st.session_state
    with st.container(horizontal=True):
        if on:
            st.button("Refresh saved reviews" if loaded else "Load saved reviews", key="load_saved",
                      icon=":material/history:", on_click=_load)
        st.button("Clear history", key="clear_history", icon=":material/delete:", on_click=_confirm, args=(True,))
    if st.session_state.get("confirm_clear"):
        st.warning("Delete all your reviews, including stored PDFs and your approval queue? This cannot be undone. "
                   "The audit log of ids, rule codes and decisions is kept.")
        with st.container(horizontal=True):
            st.button("Yes, delete", key="clear_yes", type="primary", on_click=_clear)
            st.button("Cancel", key="clear_no", on_click=_confirm, args=(False,))
    if message := st.session_state.get("clear_message"):
        (st.success if message[0] else st.error)(message[1])
    if error := st.session_state.get("history_error"):
        st.error(error)

    if loaded:
        items = [{"record_id": x["record_id"], "verdict": x["verdict"], "source": x["source"],
                  "when": pretty_when(x["created_at"]), "path": x.get("file_path")} for x in st.session_state["saved_rows"]]
        st.caption(f"{len(items)} saved shown")
    else:
        items = st.session_state.get("history", [])
        st.caption(f"{len(items)} from this visit")
    if not items:
        st.write("Nothing here yet." if loaded or not on else
                 "Nothing here yet. Press Load saved reviews to fetch earlier ones.")
    for i, it in enumerate(items):
        with st.container(border=True, key=f"box_hist_{i}"):
            a, b, c, d = st.columns([2, 2, 3, 1.4])
            a.markdown(f"**{plain(it['record_id'])}**")
            b.markdown(pill(it["verdict"]), unsafe_allow_html=True)
            c.caption(f"{SOURCE.get(it['source'], it['source'])} · {it['when']}")
            if it.get("path") and d.button("View PDF", key=f"hist_{i}", width="stretch", icon=":material/visibility:"):
                view_pdf(it["path"], it["record_id"])
    if loaded and st.session_state.get("more_rows"):
        st.button("Show more", key="more", on_click=_load, args=(len(st.session_state["saved_rows"]),))


@st.cache_resource(show_spinner=False)
def ref_rows():
    """Supplier and PO tables, built once and shared."""
    sup = [{"Supplier": s["supplier_id"], "Name": s["name"], "Bank account on file": s["bank_account"]} for s in SUPPLIERS.values()]
    pos = [{"PO": p["po_number"], "Supplier": p["supplier_id"], "SKU": l["sku"], "Description": l.get("description", ""),
            "Qty": l["quantity"], "Unit price": l["unit_price"], "Amended price": (p.get("price_amendments") or {}).get(l["sku"], "")}
           for p in POS.values() for l in p["lines"]]
    return sup, pos


def page_refs():
    design.page_head("Records", "Suppliers and", "Purchase Orders",
                     "The master data the agents compare invoices against. These are made-up sample records, in US dollars.")
    sup, pos = ref_rows()
    for name, title, rows in (("box_suppliers", "Suppliers", sup), ("box_pos", "Purchase orders", pos)):
        with st.container(border=True, key=name):
            st.markdown(f"**{title}**")
            st.dataframe(rows, width="stretch", hide_index=True)
