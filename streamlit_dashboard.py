import html
import json
import os
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation

import streamlit as st

import storage
from agents import INVOICES, POS, SUPPLIERS
from pdf_reader import extract_record, normalize, validate

st.set_page_config(page_title="Invoice Payment Gate", page_icon=":material/receipt_long:", layout="wide")

esc = html.escape
MAX_FILES = 10
THUMB_DPI = 18      # tiny and blurry on purpose: the preview must not show invoice details
VIEW_DPI = 80
PDF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "invoice_pdfs")
MODES = ["Upload invoices", "Sample invoice", "Paste JSON"]
EXAMPLE = json.dumps(INVOICES[next(iter(INVOICES))], indent=2)
DECISION = {"approve": ("Approve", "ok"), "reject": ("Reject", "bad"), "hold_for_person": ("Hold for person", "warn")}
SOURCE = {"pdf-embedded": "PDF Embedded", "pdf-ai": "PDF (AI read)", "sample": "Sample", "json": "JSON"}
AGENTS = {
    "RecordReader": ("1. Record Reader", "Loading the invoice, supplier, purchase order and history"),
    "RiskInvestigator": ("2. Risk Investigator", "Checking totals, duplicates, prices and bank details"),
    "SupplierAdvocate": ("3. Supplier Advocate", "Looking for an honest explanation"),
    "CaseWriter": ("4. Case Writer", "Writing the recommendation and AI note"),
}

# ------------------------------------------------------------------ icons (inline SVG)


def svg(body, color="currentColor", size=20, sw=2):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round" style="flex:none">{body}</svg>')


LEDGER = '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/>'
ALERT = '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.01"/>'
CHECK = '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>'
CROSS = '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>'
RING = '<circle cx="12" cy="12" r="9"/>'
SPIN = '<path d="M12 3a9 9 0 1 0 9 9"/>'
DASH = '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>'
STATE_ICON = {
    "Pending": svg(RING, "#94a3b8", 20), "Done": svg(CHECK, "#16a34a", 20), "Failed": svg(CROSS, "#dc2626", 20),
    "Skipped": svg(DASH, "#94a3b8", 20), "Running": '<span class="spin">' + svg(SPIN, "#d97706", 20) + "</span>",
}

CSS = """
<style>
#MainMenu, footer {visibility:hidden;}
[data-testid="stHeader"] {background:#f6f8f5; pointer-events:none;}
[data-testid="stHeader"] * {pointer-events:auto;}
.block-container {padding-top: 4rem; max-width: 1500px;}
/* sidebar */
[data-testid="stSidebar"] {background:#10261d; border-right:0;}
[data-testid="stSidebar"] * {color:#cfe0d6;}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] {border-radius:8px; padding:.45rem .7rem; margin:2px 0;}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover {background:rgba(255,255,255,.07);}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"][aria-current="page"] {background:rgba(255,255,255,.12);}
[data-testid="stSidebar"] a[aria-current="page"] * {color:#fff; font-weight:600;}
.brand {display:flex; align-items:center; gap:12px; padding:.4rem .4rem 1rem; border-bottom:1px solid rgba(255,255,255,.1); margin-bottom:.8rem;}
.brand .t {color:#fff !important; font-weight:700; font-size:1.15rem; line-height:1.2;}
.side-note {display:flex; gap:8px; align-items:center; padding:.6rem .7rem; border:1px solid rgba(255,255,255,.14);
  border-radius:8px; font-size:.78rem; margin-top:2rem;}
/* cards */
.card {background:#fff; border:1px solid #e3e7e2; border-radius:12px; padding:18px 20px; margin-bottom:14px;}
.card h3 {margin:0 0 2px !important; padding:0 !important; font-size:1.05rem !important;}
.muted {color:#6b7280; font-size:.85rem;}
.crumb {font-size:1.25rem; color:#6b7280; padding-top:.35rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;} .crumb b {color:#111827; font-weight:600;}
.pill {white-space:nowrap; display:inline-flex; align-items:center; gap:6px; padding:3px 11px; border-radius:999px; font-size:.8rem; font-weight:600;}
.pill i {width:7px; height:7px; border-radius:50%; background:currentColor; display:inline-block;}
.pill.ok {background:#dcfce7; color:#166534;} .pill.warn {background:#fef3c7; color:#92400e;}
.pill.bad {background:#fee2e2; color:#991b1b;} .pill.gray {background:#f1f5f9; color:#334155;}
.head {display:flex; align-items:center; gap:10px; flex-wrap:wrap;}
.head .title {font-size:1.6rem; font-weight:700;}
.metrics {display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-top:14px;}
.metric {border:1px solid #e3e7e2; border-left:4px solid #1f6f4a; border-radius:10px; padding:12px 14px; background:#fff;}
.metric .n {font-size:1.7rem; font-weight:700; line-height:1.1;} .metric .l {color:#6b7280; font-size:.85rem;}
.banner {display:flex; gap:14px; border-radius:12px; padding:16px 20px; margin-bottom:14px; border:1px solid;}
.banner.ok {background:#f0fdf4; border-color:#86efac;} .banner.warn {background:#fffbeb; border-color:#fcd34d;}
.banner.bad {background:#fef2f2; border-color:#fca5a5;}
.banner .m {font-weight:600;} .banner .s {color:#374151; font-size:.92rem; margin-top:8px;}
.pipe {display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; margin-top:12px;}
.pstep {min-width:0; border:1px solid #e3e7e2; border-radius:10px; padding:10px 12px; display:flex; flex-direction:column;}
.pstep .h {display:flex; gap:8px; align-items:flex-start; font-weight:600; font-size:.88rem; overflow-wrap:anywhere;}
.pstep .d {color:#4b5563; font-size:.85rem; margin-top:8px;} .pstep .st {color:#6b7280; font-size:.8rem;}
.pstep.running {border-color:#d97706; background:#fffbeb;} .pstep.failed {border-color:#fca5a5; background:#fef2f2;}
.spin {display:inline-flex; animation: sp 1s linear infinite;} @keyframes sp {to {transform: rotate(360deg);}}
.rev {border-top:1px solid #eef0ee; padding:12px 4px 4px;}
.rev .r1 {display:flex; flex-wrap:wrap; gap:4px 8px; justify-content:space-between; align-items:center; font-weight:600;}
.rev .r2 {color:#6b7280; font-size:.82rem; margin-top:2px;}
div[data-testid="stExpander"] {background:#fff; border-radius:12px;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

# ------------------------------------------------------------------ helpers


def pill(rec):
    label, cls = DECISION.get(rec, (rec, "gray"))
    return f'<span class="pill {cls}"><i></i>{esc(label)}</span>'


def money(x):
    try:
        return f"${Decimal(str(x)):,.2f}"
    except InvalidOperation:
        return esc(str(x))


def now_label():
    return datetime.now().strftime("%b %d, %Y, %H:%M")


def pretty_when(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %d, %Y, %H:%M")
    except Exception:
        return iso[:16]


@st.cache_resource(show_spinner=False)
def sample_pdf(iid):
    """A sample PDF's bytes, read from disk once and then shared by reference (never re-read or copied)."""
    path = os.path.join(PDF_DIR, iid + ".pdf")
    return open(path, "rb").read() if os.path.exists(path) else None


def first_page_png(pdf_bytes, dpi):
    import pymupdf   # imported here so the app starts faster
    return pymupdf.open(stream=pdf_bytes, filetype="pdf")[0].get_pixmap(dpi=dpi).tobytes("png")


@st.cache_resource(show_spinner=False)
def sample_thumb(rid):
    """Tiny blurry first-page preview of ONE sample PDF. Made only when that sample is picked, then cached."""
    data = sample_pdf(rid)
    return first_page_png(data, THUMB_DPI) if data else None


def gate():
    """The agent graph module (it pulls in langgraph). Imported on first use, not when the page loads."""
    import importlib
    return importlib.import_module("invoice_gate")


@st.cache_resource(show_spinner=False)
def warm_up():
    """Load the heavy libraries in the background, but only once the user shows intent to review (picked a sample,
    pasted JSON or uploaded a file). Doing it at page load would compete with the first clicks on a slow server."""
    import importlib
    import threading

    def go():
        names = ["invoice_gate", "pymupdf"]
        if os.getenv("LLM_PROVIDER", "none").strip().lower() == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
            names.append("anthropic")
        if storage.enabled():
            names.append("supabase")
        for n in names:
            try:
                importlib.import_module(n)
            except Exception:
                pass
    threading.Thread(target=go, daemon=True).start()
    return True


@st.cache_resource(ttl=120, show_spinner=False)
def load_saved(limit):
    """Saved reviews from Supabase. Only called when the user asks, then cached for two minutes."""
    return storage.recent_reviews(limit)


@st.cache_resource(ttl=300, show_spinner=False, max_entries=10)
def stored_pdf(path):
    """One stored PDF and its page image, fetched and rendered once when View PDF is clicked, then shared by reference
    (the History page and any other view reuse it). A failed fetch raises, so a failure is never cached."""
    data = storage.download(path)
    if not data:
        raise LookupError(path)
    return data, first_page_png(data, VIEW_DPI)


def steps_html(status, detail=None, live=False):
    """Four agent cards in a row (used live while running, and for the final result)."""
    cards = []
    for _, agent in gate().ORDER:
        s = status[agent]
        title, doing = AGENTS[agent]
        line = doing if s == "Running" else (detail or {}).get(agent, "Waiting" if s == "Pending" else s)
        cards.append(f'<div class="pstep {s.lower()}"><div class="h">{STATE_ICON.get(s, STATE_ICON["Pending"])}{title}</div>'
                     f'<div class="d">{esc(line)}</div><div class="st">{"" if s == "Running" else s}</div></div>')
    return '<div class="pipe">' + "".join(cards) + "</div>" + ('<div style="height:16px"></div>' if live else "")


def agent_details(state):
    out = {}
    for line in state["logs"]:
        name, _, text = line.partition(": ")
        out[name] = text.replace("_", " ")
    return out


CONCERN_LABELS = {"SUPPLIER_UNKNOWN": "Unknown supplier", "BANK_MISSING": "No bank account",
                  
    "TOTAL_MISMATCH": "Total does not match the lines", "POSSIBLE_DUPLICATE": "Possible duplicate invoice", "NO_PO": "No purchase order",
    "SKU_NOT_ON_PO": "SKU not on the purchase order", "PRICE_OVER_PO": "Price over the purchase order",
    "QTY_OVER_PO": "Quantity over the purchase order", "BANK_CHANGED": "Bank details changed",
    "NOT_PAYABLE": "Already paid or voided", "PO_WRONG_SUPPLIER": "Purchase order of another supplier",
}


def split_concern(text):
    code, _, rest = text.partition(": ")
    return CONCERN_LABELS.get(code, code.replace("_", " ").capitalize()), rest or text


def report_markdown(r):
    case, rec = r["state"]["case"], r["state"]["case"]["recommendation"]
    out = [f"# Invoice review: {case['invoice_id']}", "", f"- Recommendation: **{DECISION.get(rec, (rec,))[0]}**",
           f"- Source: {SOURCE.get(r['source'], r['source'])}", f"- Checked: {r['when']}", f"- File: {r['name']}", ""]
    if case["stop_reason"]:
        out += [f"Needs a person: {case['stop_reason']}", ""]
    out += ["## Open concerns"] + ([f"- {c}" for c in case["open_concerns"]] or ["- None"])
    out += ["", "## Explained concerns"] + ([f"- {c}" for c in case["explained_concerns"]] or ["- None"])
    if case.get("ai_note"):
        out += ["", "## AI note", case["ai_note"]]
    out += ["", "## Agent logs"] + [f"- {l}" for l in r["state"]["logs"]]
    return "\n".join(out)


def remember(r):
    case = r["state"]["case"]
    st.session_state.setdefault("history", []).insert(0, {
        "record_id": case["invoice_id"], "verdict": case["recommendation"], "source": r["source"], "when": r["when"], "path": None})


def saved_items(rows):
    return [{"record_id": x["record_id"], "verdict": x["verdict"], "source": x["source"],
             "when": pretty_when(x["created_at"]), "path": x.get("file_path")} for x in rows]


@st.dialog("Stored invoice PDF", width="large")
def view_pdf(path, record_id):
    try:
        with st.spinner("Loading this PDF"):
            data, png = stored_pdf(path)
    except Exception:
        st.error("Could not load this PDF.")
        return
    st.image(png, caption=f"{record_id}, page 1", width="stretch")
    st.download_button("Download PDF", data, file_name=f"{record_id}.pdf", mime="application/pdf", width="stretch",
                       icon=":material/download:")


def review_cards(items, prefix):
    for i, it in enumerate(items):
        st.markdown(f'<div class="rev"><div class="r1"><span>{esc(it["record_id"])}</span>{pill(it["verdict"])}</div>'
                    f'<div class="r2">{esc(SOURCE.get(it["source"], it["source"]))} · {esc(it["when"])}</div></div>',
                    unsafe_allow_html=True)
        if it.get("path") and st.button("View PDF", key=f"{prefix}_{i}", width="stretch", icon=":material/visibility:"):
            view_pdf(it["path"], it["record_id"])




# ------------------------------------------------------------------ the case view
def show_case(r, idx):
    if r["error"]:
        if hasattr(r["error"], "text"):
            st.warning(f"{r['name']}: {r['error']}")
            with st.expander("Text read from this document"):
                st.code(r["error"].text, language=None, wrap_lines=True)
        else:
            st.error(f"{r['name']}: {r['error']}")
        return
    state, case = r["state"], r["state"]["case"]
    data = state["data"] or {}
    inv = r.get("invoice") or INVOICES.get(case["invoice_id"]) or {}
    sup = data.get("supplier") or SUPPLIERS.get(inv.get("supplier_id", ""), {})
    po = data.get("po")
    label, cls = DECISION.get(case["recommendation"], (case["recommendation"], "gray"))
    saved = r.get("saved")
    saved_html = ""
    if saved:
        tick = svg('<path d="M5 12.5l4.5 4.5L19 7"/>', "#166534", 13, 3)
        saved_html = (f'<span class="pill ok">Saved {tick}</span>' if saved[0]
                      else f'<span class="pill warn" title="{esc(saved[1])}">Not saved</span>')
    n_open, n_exp = len(case["open_concerns"]), len(case["explained_concerns"])
    n_lines = len(inv.get("lines", []))
    iid = esc(case["invoice_id"])

    top, exp = st.columns([3, 1.2])
    top.markdown(
        f'<div class="head"><span class="title">Invoice {esc(str(inv.get("invoice_number", case["invoice_id"])))}</span>'
        f'{pill(case["recommendation"])}{saved_html}</div>'
        f'<div class="muted" style="margin:4px 0 0">{esc(sup.get("name", "Unknown supplier"))} · PO {esc(str(inv.get("po_number") or "none"))}'
        f' · Source: {esc(SOURCE.get(r["source"], r["source"]))} · Checked: {esc(r["when"])} · {esc(r["name"])}</div>',
        unsafe_allow_html=True)
    exp.download_button("Export", report_markdown(r), file_name=f"{case['invoice_id']}-case.md", mime="text/markdown",
                        key=f"export_{idx}", width="stretch", icon=":material/download:")
    if r.get("method") == "ai":
        st.caption("This invoice was read from the PDF by AI extraction. Please check the fields.")

    open_color = "#dc2626" if n_open else "#16a34a"
    st.markdown(
        '<div class="metrics">'
        f'<div class="metric"><div class="n">{money(inv.get("stated_total", 0))}</div><div class="l">Invoice Total</div></div>'
        f'<div class="metric"><div class="n" style="color:{open_color}">{n_open}</div><div class="l">Open Concerns</div></div>'
        f'<div class="metric"><div class="n">{n_exp}</div><div class="l">Explained</div></div>'
        f'<div class="metric"><div class="n">{n_lines}</div><div class="l">Line Item{"s" if n_lines != 1 else ""}</div></div>'
        '</div>', unsafe_allow_html=True)
    st.write("")

    if case["recommendation"] == "approve":
        icon, head = svg(CHECK, "#16a34a", 26), f"Safe to pay: no open concerns for {iid}."
    elif case["recommendation"] == "reject":
        icon, head = svg(CROSS, "#dc2626", 26), f"Do not pay {iid}: {n_open} open concern{'s' if n_open != 1 else ''}."
    else:
        why = esc((case["stop_reason"] or "unresolved concern").replace("_", " "))
        icon, head = svg(ALERT, "#d97706", 26), f"A person needs to look at {iid}: {why}."
    summary = case.get("ai_note") or f"Recommendation is {label.lower()} with {n_open} open concern{'s' if n_open != 1 else ''}."
    st.markdown(f'<div class="banner {cls}">{icon}<div><div class="m">{head}</div>'
                f'<div class="s">AI Summary: {esc(summary)}</div></div></div>', unsafe_allow_html=True)

    # agent pipeline sits right under the banner here
    st.markdown('<div class="card" style="margin-bottom:14px"><h3>Agent Pipeline &amp; Verification</h3>'
                '<div class="muted">4 AI agents reviewed this invoice sequentially</div>'
                + steps_html(state["status"], agent_details(state)) + "</div>", unsafe_allow_html=True)

    po_prices = {l["sku"]: l["unit_price"] for l in (po or {}).get("lines", [])}
    line_rows = []
    for l in inv.get("lines", []):
        try:
            total = Decimal(str(l["quantity"])) * Decimal(str(l["unit_price"]))
            pp = po_prices.get(l["sku"])
            over = pp is not None and Decimal(str(l["unit_price"])) > Decimal(str(pp)) * Decimal("1.02")
        except InvalidOperation:
            total, pp, over = None, None, False
        line_rows.append({"SKU": str(l["sku"]), "Description": str(l.get("description", "")), "Qty": l["quantity"],
                          "Unit price": f"${l['unit_price']}", "PO price": f"${pp}" if pp else "-",
                          "Line total": money(total) if total is not None else "-", "Over PO": "Yes" if over else ""})

    with st.container(border=True):
        st.markdown('<h3 style="font-size:1.05rem;padding:0;margin:0 0 8px">Concerns</h3>', unsafe_allow_html=True)
        crow = []
        for c in case["open_concerns"]:
            code, text = split_concern(c)
            crow.append({"Status": "Open", "Concern": code, "Detail": text})
        for c in case["explained_concerns"]:
            code, text = split_concern(c)
            crow.append({"Status": "Explained", "Concern": code, "Detail": text})
        if crow:
            st.dataframe(crow, hide_index=True, width="stretch")
        else:
            st.write("No concerns were raised for this invoice.")
    with st.container(border=True):
        st.markdown('<h3 style="font-size:1.05rem;padding:0;margin:0 0 8px">Invoice lines</h3>', unsafe_allow_html=True)
        st.dataframe(line_rows, hide_index=True, width="stretch")
        extra = [f"{label} {money(inv[k])}" for k, label in (("tax", "Tax"), ("other_charges", "Other charges")) if inv.get(k)]
        if extra:
            st.caption(", ".join(extra) + " (as printed on the invoice)")
        if r.get("method") == "ai" and inv.get("notes"):
            st.text(f"Reading notes: {inv['notes']}")
        if inv.get("bank_account") and sup.get("bank_account"):
            if inv["bank_account"] == sup["bank_account"]:
                st.caption(f"Pay to {inv['bank_account']}: matches the supplier record.")
            else:
                st.caption(f"Pay to {inv['bank_account']}: differs from the supplier record ({sup['bank_account']}).")

    with st.expander("Technical Agent Logs (RecordReader, RiskInvestigator, SupplierAdvocate, CaseWriter)"):
        st.code("\n".join(state["logs"]))


# ------------------------------------------------------------------ pages
def _open_input():
    st.session_state["open_input"] = True


KEEP_KEYS = ("mode", "sample_pick", "paste_text")


def keep_inputs():
    """Streamlit forgets a widget's value when the widget is not drawn in a run (page change, other intake mode).
    Re-assigning the values at the top of each run keeps them, so nothing the user entered is thrown away."""
    for k in KEEP_KEYS:
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]


def _sync_pdfs():
    """Runs when the user adds or removes uploaded PDFs: remember them so they survive a page or mode change."""
    st.session_state["kept_pdfs"] = {f.name: f.getvalue() for f in (st.session_state.get("pdfs") or [])}


def _sync_json():
    f = st.session_state.get("jsonfile")
    st.session_state["kept_json"] = f.getvalue().decode("utf-8", "replace") if f else ""


def _clear_pdfs():
    st.session_state["kept_pdfs"] = {}


def _clear_json():
    st.session_state["kept_json"] = ""


def page_desk():
    keep_inputs()
    st.session_state.setdefault("mode", MODES[0])
    results = st.session_state.get("results")
    current = results[0]["invoice_id"] if results and results[0].get("invoice_id") else "New review"

    # ---- top bar: breadcrumb, then the intake picker on its own row so neither can crowd the other
    st.markdown(f'<div class="crumb">Review Desk / <b>{esc(str(current))}</b></div>', unsafe_allow_html=True)
    st.segmented_control("Intake mode", MODES, key="mode", label_visibility="collapsed", on_change=_open_input, width="stretch")
    mode = st.session_state.get("mode") or MODES[0]

    # ---- input
    files, up, pasted, sample_id = [], None, "", None
    with st.expander(f"New review: {mode}", expanded=st.session_state.get("open_input", not results)):
        if mode == MODES[0]:
            st.write("Upload one or more supplier invoices as text or scanned PDFs. Each invoice is read and checked before payment.")
            files = st.file_uploader("Invoice PDFs", type=["pdf"], accept_multiple_files=True, key="pdfs", label_visibility="collapsed", on_change=_sync_pdfs)
            files = list(st.session_state.get("kept_pdfs", {}).items())   # (name, bytes), kept across pages and modes
            if files and not st.session_state.get("pdfs"):
                st.markdown(f'<div class="muted">Kept from earlier: {esc(", ".join(n for n, _ in files))}</div>', unsafe_allow_html=True)
                st.button("Clear kept files", key="clear_pdfs", on_click=_clear_pdfs)
            st.caption(f"Up to {MAX_FILES} files at a time. Use made-up data only; this demo is not set up for real supplier or bank details.")
            if len(files) > MAX_FILES:
                st.warning(f"Only the first {MAX_FILES} files will be checked.")
        elif mode == MODES[1]:
            sample_id = st.selectbox("Invoice", key="sample_pick", options=list(INVOICES.keys()))
            inv, thumb = INVOICES[sample_id], sample_thumb(sample_id)
            left, right = st.columns([4, 1.3])
            with left:
                st.markdown(f"**{inv['invoice_number']}** ({sample_id})")
                st.write(f"Supplier {SUPPLIERS.get(inv['supplier_id'], {}).get('name', inv['supplier_id'])}")
                st.write(f"PO {inv.get('po_number') or 'none'} · Total {money(inv['stated_total'])}")
                if thumb:
                    st.download_button("Download PDF", data=lambda: sample_pdf(sample_id), file_name=f"{sample_id}.pdf",
                                       mime="application/pdf", icon=":material/download:")
            with right:
                if thumb:
                    st.image(thumb, width=130, caption="Preview (blurred on purpose)")
                else:
                    st.info("No PDF is available for this sample invoice.")
        else:
            st.write("Upload an invoice as a JSON file, or paste it below. Same format as the example.")
            up = st.file_uploader("Invoice file (.json)", type=["json"], key="jsonfile", on_change=_sync_json)
            if st.session_state.get("kept_json") and not up:
                st.markdown('<div class="muted">A JSON file from earlier is kept and will be used.</div>', unsafe_allow_html=True)
                st.button("Clear kept file", key="clear_json", on_click=_clear_json)
            pasted = st.text_area("Or paste invoice JSON", value="", height=200, placeholder=EXAMPLE, key="paste_text")
            with st.expander("Show example format"):
                st.code(EXAMPLE, language="json")
        run = st.button("Review for payment", type="primary", width="stretch", disabled=(mode == MODES[0] and not files))

    if (mode == MODES[0] and files) or mode != MODES[0]:
        warm_up()   # intent shown: preload the review engine while the user finishes

    def build_jobs():
        jobs = []
        if mode == MODES[0]:
            for fname, data in files[:MAX_FILES]:
                rec, method, err = extract_record(data)
                jobs.append({"name": fname, "invoice": rec, "invoice_id": rec["invoice_id"] if rec else None,
                             "source": ("pdf-" + method) if method else None, "method": method, "pdf": data, "error": err})
        elif mode == MODES[1]:
            jobs.append({"name": sample_id, "invoice": None, "invoice_id": sample_id, "source": "sample", "method": None, "pdf": None, "error": None})
        else:
            text = st.session_state.get("kept_json") or pasted.strip()
            rec, err = None, None
            if not text:
                err = "Upload a JSON file or paste an invoice first."
            else:
                try:
                    rec = json.loads(text)
                    err = validate(rec)
                except json.JSONDecodeError as e:
                    err = f"That is not valid JSON: {e}"
            ok = not err
            rec = normalize(rec) if ok else None
            jobs.append({"name": rec["invoice_id"] if ok else "Pasted JSON", "invoice": rec, "invoice_id": rec["invoice_id"] if ok else None,
                         "source": "json", "method": None, "pdf": None, "error": err})
        return jobs

    def run_one(job, pause):
        G = gate()
        status, detail, final = {a: "Pending" for _, a in G.ORDER}, {}, None
        board = st.empty()
        status["RecordReader"] = "Running"
        board.markdown(steps_html(status, live=True), unsafe_allow_html=True)
        time.sleep(pause)   # short pause so each stage is visible; the checks themselves take milliseconds
        for i, (_, agent, state) in enumerate(G.stream_review(job["invoice_id"], job["invoice"]), 1):
            final = state
            status[agent] = state["status"][agent]
            detail[agent] = (state["logs"][-1].split(": ", 1)[-1] if state["logs"] else "Done").replace("_", " ")
            nxt = G.ORDER[i][1] if i < len(G.ORDER) else None
            if nxt and status[agent] != "Failed":
                status[nxt] = "Running"
            board.markdown(steps_html(status, detail, live=True), unsafe_allow_html=True)
            if nxt:
                time.sleep(pause)
        return final

    # ---- results (Past Reviews lives on its own page)
    if run:
        st.session_state["open_input"] = False
        with st.spinner("Reading the invoices"):
            jobs = build_jobs()
        good = [j for j in jobs if not j["error"]]
        out, done = [], 0
        pause = 0.3 if len(good) <= 1 else 0.1
        with st.status(f"Reviewing {len(good)} invoice(s)" if good else "Nothing to review", expanded=True) as box:
            overall = st.progress(0.0, text="Starting")
            for j in jobs:
                if j["error"]:
                    st.markdown(f"**{j['name']}**")
                    (st.warning if hasattr(j["error"], "text") else st.error)(j["error"])
                    out.append({**j, "state": None, "saved": None, "when": now_label()})
                    continue
                if len(jobs) > 1:
                    st.markdown(f"**{j['name']}** ({j['invoice_id']})")
                final = run_one(j, pause)
                saved = storage.save_review(j["pdf"], j["name"], j["invoice"] or INVOICES[j["invoice_id"]],
                                            final["case"], j["source"]) if storage.enabled() else None
                item = {**j, "state": final, "saved": saved, "when": now_label()}
                out.append(item)
                remember(item)
                done += 1
                overall.progress(done / len(good), text=f"{done} of {len(good)} invoices reviewed")
            box.update(label=f"Review complete: {done} of {len(jobs)} invoice(s)", state="complete", expanded=False)
        st.session_state["results"] = out
        load_saved.clear()
        st.session_state.pop("saved_rows", None)
        st.rerun()   # redraw so the top bar and Past Reviews rail show the new review

    if not results:
        st.markdown(f'<div class="card"><div class="head">{svg(LEDGER, "#1f6f4a", 28)}<div class="title">No case open</div></div>'
                    '<div class="muted" style="margin-top:6px">Choose Upload invoices, Sample invoice or Paste JSON above, then press '
                    '"Review for payment". Four agents check the invoice and recommend approve, reject or hold. A person always decides.</div></div>',
                    unsafe_allow_html=True)
    elif len(results) == 1:
        show_case(results[0], 0)
    else:
        rows = ""
        unreadable = '<span class="pill gray">Not reviewed</span>'
        for r in results:
            case = r["state"]["case"] if r["state"] else None
            rows += (f'<tr><td>{esc(r["name"])}</td><td>{esc(r["invoice_id"] or "-")}</td>'
                     f'<td>{pill(case["recommendation"]) if case else unreadable}</td>'
                     f'<td>{len(case["open_concerns"]) if case else "-"}</td></tr>')
        st.markdown('<div class="card"><h3>Summary</h3><div class="muted" style="margin-bottom:8px">'
                    f'{len(results)} files checked</div><table style="width:100%;border-collapse:collapse">'
                    '<thead><tr style="text-align:left;color:#6b7280;font-size:.85rem"><th>File</th><th>Invoice</th>'
                    f'<th>Recommendation</th><th>Open concerns</th></tr></thead><tbody>{rows}</tbody></table></div>', unsafe_allow_html=True)
        for i, (tab, r) in enumerate(zip(st.tabs([r["name"] for r in results]), results)):
            with tab:
                show_case(r, i)


def page_history():
    st.markdown('<div class="crumb">Past Reviews</div>', unsafe_allow_html=True)
    saved_rows = st.session_state.get("saved_rows")
    if storage.enabled():
        label = "Refresh saved reviews" if saved_rows is not None else "Load saved reviews"
        if st.button(label, key="load_saved", icon=":material/history:"):
            load_saved.clear()
            with st.spinner("Loading saved reviews"):
                st.session_state["saved_rows"] = saved_rows = load_saved(50)
    if saved_rows is not None:
        items, kind = saved_items(saved_rows), "saved"
    else:
        items, kind = st.session_state.get("history", []), "from this visit"
        if not storage.enabled():
            st.info("Reviews are only kept for this visit. Connect Supabase to keep them (see README).")
    st.caption(f"{len(items)} {kind}")
    if not items:
        st.write("Nothing here yet." if storage.enabled() is False else "Nothing here yet. Press Load saved reviews to fetch earlier ones.")
    for i, it in enumerate(items):
        with st.container(border=True):
            a, b, c, d = st.columns([2, 2, 3, 1.4])
            a.markdown(f"**{esc(it['record_id'])}**")
            b.markdown(pill(it["verdict"]), unsafe_allow_html=True)
            c.caption(f"{SOURCE.get(it['source'], it['source'])} · {it['when']}")
            if it.get("path") and d.button("View PDF", key=f"hist_{i}", width="stretch", icon=":material/visibility:"):
                view_pdf(it["path"], it["record_id"])


@st.cache_resource(show_spinner=False)
def ref_rows():
    """Supplier and PO tables, built once and shared."""
    sup = [{"Supplier": s["supplier_id"], "Name": s["name"], "Bank account on file": s["bank_account"]} for s in SUPPLIERS.values()]
    pos = [{"PO": p["po_number"], "Supplier": p["supplier_id"], "SKU": l["sku"], "Description": l.get("description", ""),
            "Qty": l["quantity"], "Unit price": l["unit_price"], "Amended price": (p.get("price_amendments") or {}).get(l["sku"], "")}
           for p in POS.values() for l in p["lines"]]
    return sup, pos


def page_refs():
    st.markdown('<div class="crumb">Suppliers and Purchase Orders</div>', unsafe_allow_html=True)
    st.caption("The master data the agents compare invoices against. These are made-up sample records.")
    sup, pos = ref_rows()
    st.markdown("**Suppliers**")
    st.dataframe(sup, width="stretch", hide_index=True)
    st.markdown("**Purchase orders**")
    st.dataframe(pos, width="stretch", hide_index=True)


pages = [st.Page(page_desk, title="Review Desk", icon=":material/receipt_long:", default=True),
         st.Page(page_history, title="Past Reviews", icon=":material/history:", url_path="past-reviews"),
         st.Page(page_refs, title="Suppliers and POs", icon=":material/inventory_2:", url_path="suppliers-and-pos")]
nav = st.navigation(pages, position="hidden")
with st.sidebar:
    st.markdown(f'<div class="brand">{svg(LEDGER, "#fbbf24", 34, 1.8)}<div class="t">Invoice<br>Payment Gate</div></div>', unsafe_allow_html=True)
    for p in pages:
        st.page_link(p)
    st.markdown(f'<div class="side-note">{svg(LEDGER, "#94a3b8", 18)}<span>Demo. Use made-up data only.</span></div>',
                unsafe_allow_html=True)
keep_inputs()   # runs on every page, so the intake choices survive a page change
nav.run()
