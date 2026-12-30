"""The Review Desk: intake, live progress and the case view."""
import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st

from gate import approvals, intake, limits, llm, storage, visitor
from gate.agents import INVOICES, POS, SUPPLIERS, find, key
from ui import design
from ui.common import DECISION, SOURCE, esc, money, now_label, pill, plain
from ui.design import ALERT, CHECK, CROSS, DASH, LEDGER, RING, SPIN, TICK, svg

MAX_FILES = intake.MAX_FILES
THUMB_DPI = 18      # tiny and blurry on purpose: the preview must not show invoice details
PDF_DIR = Path(__file__).resolve().parent.parent / "data" / "invoice_pdfs"
MODES = ["Upload invoices", "Sample invoice", "Paste JSON"]
EXAMPLE = json.dumps(INVOICES[next(iter(INVOICES))], indent=2)
AGENTS = {
    "RecordReader": ("1. Record Reader", "Loading the invoice, supplier, purchase order and history"),
    "RiskInvestigator": ("2. Risk Investigator", "Checking totals, duplicates, prices and bank details"),
    "SupplierAdvocate": ("3. Supplier Advocate", "Looking for an honest explanation"),
    "CaseWriter": ("4. Case Writer", "Writing the recommendation and AI note"),
}
FIELD_LABELS = (("invoice_number", "Invoice number"), ("invoice_date", "Invoice date"), ("supplier_name", "Supplier"),
                ("supplier_id", "Supplier ID"), ("po_number", "Purchase order"), ("bank_account", "Bank account"),
                ("currency", "Currency"), ("stated_total", "Total"), ("tax", "Tax"), ("other_charges", "Other charges"))
STATE_ICON = {
    "Pending": svg(RING, "#a0a2a8", 20), "Done": svg(CHECK, "#12a594", 20), "Failed": svg(CROSS, "#d5361b", 20),
    "Skipped": svg(DASH, "#a0a2a8", 20), "Running": '<span class="spin">' + svg(SPIN, "#1673ff", 20) + "</span>",
}


@st.cache_resource(show_spinner=False)
def sample_pdf(iid):
    """A sample PDF's bytes, read from disk once and then shared by reference (never re-read or copied)."""
    path = PDF_DIR / f"{iid}.pdf"
    return path.read_bytes() if path.exists() else None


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
    return importlib.import_module("gate.graph")


@st.cache_resource(show_spinner=False)
def warm_up():
    """Load the heavy libraries in the background, but only once the user shows intent to review (picked a sample,
    pasted JSON or uploaded a file). Doing it at page load would compete with the first clicks on a slow server."""
    import importlib
    import threading

    def go():
        names = ["gate.graph", "pymupdf"]
        if llm.enabled():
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


CONCERN_LABELS = {
    "SUPPLIER_UNKNOWN": "Unknown supplier", "BANK_MISSING": "No bank account", "CURRENCY_MISMATCH": "Different currency",
    "TOTAL_MISMATCH": "Total does not match the lines", "POSSIBLE_DUPLICATE": "Possible duplicate invoice",
    "NO_PO": "No purchase order", "SKU_NOT_ON_PO": "SKU not on the purchase order",
    "PRICE_OVER_PO": "Price over the purchase order", "QTY_OVER_PO": "Quantity over the purchase order",
    "BANK_CHANGED": "Bank details changed", "NOT_PAYABLE": "Already paid or voided",
    "PO_WRONG_SUPPLIER": "Purchase order of another supplier",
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
    if r["to_check"]:
        out += ["", "## Compare with the document", "Not found in the PDF's text: " + ", ".join(r["to_check"])]
    if case.get("ai_note"):
        out += ["", "## AI note", case["ai_note"]]
    out += ["", "## Agent logs"] + [f"- {l}" for l in r["state"]["logs"]]
    return "\n".join(out)


# ------------------------------------------------------------------ the fields, and editing them
def as_json(fields):
    """What was read, ready to correct by hand. Missing required fields are left blank to fill in."""
    record = {k: v for k, v in (fields or {}).items() if v not in (None, "")}
    for k in ("invoice_number", "invoice_date", "stated_total"):
        record.setdefault(k, "")
    record.setdefault("lines", [])
    return json.dumps(record, indent=2, ensure_ascii=False)


def _edit_and_rerun(text):
    st.session_state.update(mode=MODES[2], paste_text=text, kept_json="", open_input=True)
    st.session_state["json_round"] = st.session_state.get("json_round", 0) + 1   # forget an uploaded .json file


def field_rows(r):
    fields, read_by_ai = r["invoice"] or r["fields"] or {}, r["method"] == "ai"

    def status(found):
        return "Found in PDF text" if found else "Check this"

    rows = []
    for name, label in FIELD_LABELS:
        value = fields.get(name)
        empty = value in (None, "")
        if empty and (not read_by_ai or name in ("supplier_id", "tax", "other_charges")):
            continue
        row = {"Field": label, "Value": "Not on the invoice" if empty else str(value)}
        if read_by_ai:
            row["Check"] = "" if empty else status(r["checks"].get(name, False))
        rows.append(row)
    lines = fields.get("lines") or []
    row = {"Field": "Lines", "Value": f"{len(lines)} line{'s' if len(lines) != 1 else ''}"}
    if read_by_ai:
        row["Check"] = status(all(r["line_checks"]))
    return rows + [row]


def fields_panel(r, idx):
    with st.container(border=True, key=f"box_fields_{idx}"):
        st.markdown('<h3 style="font-size:1.05rem;padding:0;margin:0 0 8px">Invoice fields</h3>', unsafe_allow_html=True)
        rows = field_rows(r)
        st.dataframe(rows, hide_index=True, width="stretch")
        if any(row.get("Check") == "Check this" for row in rows):
            st.caption("Check this: the value was not found in the PDF's own text (always so for a scan). "
                       "Compare it with the document.")
        st.button("Edit and re-run", key=f"edit_{idx}", icon=":material/edit:", on_click=_edit_and_rerun,
                  args=(as_json(r["invoice"] or r["fields"]),))


# ------------------------------------------------------------------ the case view
def show_case(r, idx):
    if r["error"]:
        if r["fields"] is not None:
            st.warning(f"{plain(r['name'])}: {plain(r['error'])}")
            fields_panel(r, idx)
        else:
            st.error(f"{plain(r['name'])}: {plain(r['error'])}")
        return
    state, case = r["state"], r["state"]["case"]
    data = state["data"] or {}
    inv = data.get("invoice") or r.get("invoice") or INVOICES.get(case["invoice_id"]) or {}
    sup = data.get("supplier") or find(SUPPLIERS, inv.get("supplier_id")) or {}
    po = data.get("po")
    currency = str(inv.get("currency") or "USD").upper()
    label, cls = DECISION.get(case["recommendation"], (case["recommendation"], "gray"))
    saved = r.get("saved")
    saved_html = ""
    if saved:
        tick = svg(TICK, "#0b7564", 13, 3)
        saved_html = (f'<span class="pill ok" title="{esc(saved[1])}">Saved {tick}</span>' if saved[0]
                      else f'<span class="pill warn" title="{esc(saved[1])}">Not saved</span>')
    n_open, n_exp = len(case["open_concerns"]), len(case["explained_concerns"])
    n_lines = len(inv.get("lines", []))
    iid = esc(case["invoice_id"])

    top, exp = st.columns([3, 1.2])
    top.markdown(
        f'<div class="head"><span class="title">Invoice {esc(inv.get("invoice_number", case["invoice_id"]))}</span>'
        f'{pill(case["recommendation"])}{saved_html}</div>'
        f'<div class="muted" style="margin:4px 0 0">{esc(sup.get("name") or inv.get("supplier_name") or "Unknown supplier")}'
        f' · PO {esc(inv.get("po_number") or "none")}'
        f' · Source: {esc(SOURCE.get(r["source"], r["source"]))} · Checked: {esc(r["when"])} · {esc(r["name"])}</div>',
        unsafe_allow_html=True)
    exp.download_button("Export", report_markdown(r), file_name=f"{case['invoice_id']}-case.md", mime="text/markdown",
                        key=f"export_{idx}", width="stretch", icon=":material/download:")
    if saved and not saved[0]:
        st.caption(plain(saved[1]))
    if r.get("notice"):
        st.info(plain(r["notice"]))
    if case["recommendation"] in approvals.NEEDS_PERSON and r.get("review_id"):
        st.info("This invoice is waiting for a decision on the Approvals page.", icon=":material/how_to_reg:")
    if r["method"] == "ai":
        st.caption("This invoice was read from the PDF by AI. Please check the fields below against the document.")
        if not sup:
            st.info("The invoice was read. It is held because this supplier is not in the made-up demo records, "
                    "not because the reading failed.")

    tiles = [("Invoice total", esc(money(inv.get("stated_total", 0), currency)), "#1673ff", ""),
             ("Open concerns", n_open, "#f59e0b", "#d5361b" if n_open else "#0b7564"),
             ("Explained", n_exp, "#12a594", ""),
             (f"Line item{'s' if n_lines != 1 else ''}", n_lines, "#2cc4fb", "")]
    st.markdown('<div class="metrics">' + "".join(
        f'<div class="metric"><div class="l" style="border-color:{bar}">{label}</div><div class="n" style="color:{ink}">{value}</div></div>'
        for label, value, bar, ink in tiles) + "</div>", unsafe_allow_html=True)
    st.write("")

    if case["recommendation"] == "approve":
        icon, head = svg(CHECK, "#12a594", 26), f"Safe to pay: no open concerns for {iid}."
    elif case["recommendation"] == "reject":
        icon, head = svg(CROSS, "#d5361b", 26), f"Do not pay {iid}: {n_open} open concern{'s' if n_open != 1 else ''}."
    else:
        why = esc((case["stop_reason"] or "unresolved concern").replace("_", " "))
        icon, head = svg(ALERT, "#d97706", 26), f"A person needs to look at {iid}: {why}."
    note = case.get("ai_note")
    summary = note or f"Recommendation is {label.lower()} with {n_open} open concern{'s' if n_open != 1 else ''}."
    st.markdown(f'<div class="banner {cls}">{icon}<div><div class="m">{head}</div>'
                f'<div class="s">{"AI summary" if note else "Summary"}: {esc(" ".join(summary.split()))}</div></div></div>',
                unsafe_allow_html=True)

    # agent pipeline sits right under the banner here
    st.markdown('<div class="card" style="margin-bottom:14px"><h3>Agent Pipeline &amp; Verification</h3>'
                '<div class="muted">The checks are plain code. An agent with nothing to do is skipped.</div>'
                + steps_html(state["status"], agent_details(state)) + "</div>", unsafe_allow_html=True)

    po_prices = {key(l["sku"]): l["unit_price"] for l in (po or {}).get("lines", [])}
    line_rows = []
    for i, l in enumerate(inv.get("lines", [])):
        pp = po_prices.get(key(l["sku"]))
        try:
            total = Decimal(str(l["quantity"])) * Decimal(str(l["unit_price"]))
            over = (pp is not None and currency == "USD"
                    and Decimal(str(l["unit_price"])) > Decimal(str(pp)) * Decimal("1.02"))
        except InvalidOperation:
            total, over = None, False
        row = {"SKU": str(l["sku"]), "Description": str(l.get("description", "")), "Qty": str(l["quantity"]),
               "Unit price": money(l["unit_price"], currency), "PO price": money(pp) if pp else "-",
               "Line total": money(total, currency) if total is not None else "-", "Over PO": "Yes" if over else ""}
        if r["method"] == "ai" and i < len(r["line_checks"]) and not all(r["line_checks"]):
            row["Check"] = "" if r["line_checks"][i] else "Check this"
        line_rows.append(row)

    with st.container(border=True, key=f"box_concerns_{idx}"):
        st.markdown('<h3 style="font-size:1.05rem;padding:0;margin:0 0 8px">Concerns</h3>', unsafe_allow_html=True)
        crow = []
        for status, concerns in (("Open", case["open_concerns"]), ("Explained", case["explained_concerns"])):
            for c in concerns:
                code, text = split_concern(c)
                crow.append({"Status": status, "Concern": code, "Detail": text})
        if crow:
            st.dataframe(crow, hide_index=True, width="stretch")
        else:
            st.write("No concerns were raised for this invoice.")
    with st.container(border=True, key=f"box_lines_{idx}"):
        st.markdown('<h3 style="font-size:1.05rem;padding:0;margin:0 0 8px">Invoice lines</h3>', unsafe_allow_html=True)
        st.dataframe(line_rows, hide_index=True, width="stretch")
        extra = [f"{name} {money(inv[k], currency)}" for k, name in (("tax", "Tax"), ("other_charges", "Other charges"))
                 if inv.get(k)]
        if extra:
            st.caption(plain(", ".join(extra)) + " (as printed on the invoice)")
        if r["method"] == "ai" and inv.get("notes"):
            st.text(f"Reading notes: {inv['notes']}")
        if inv.get("bank_account") and sup.get("bank_account"):
            if key(inv["bank_account"]) == key(sup["bank_account"]):
                st.caption(f"Pay to {plain(inv['bank_account'])}: matches the supplier record.")
            else:
                st.caption(f"Pay to {plain(inv['bank_account'])}: differs from the supplier record ({plain(sup['bank_account'])}).")

    fields_panel(r, idx)
    with st.expander("Technical Agent Logs (RecordReader, RiskInvestigator, SupplierAdvocate, CaseWriter)"):
        st.code("\n".join(state["logs"]))


# ------------------------------------------------------------------ intake
def _open_input():
    st.session_state["open_input"] = True


KEEP_KEYS = ("mode", "sample_pick", "paste_text")


def keep_inputs():
    """Streamlit forgets a widget's value when the widget is not drawn in a run (page change, other intake mode).
    Re-assigning the values at the top of each run keeps them, so nothing the user entered is thrown away."""
    for k in KEEP_KEYS:
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]


def _sync_pdfs(widget):
    """Runs when the user adds or removes uploaded PDFs: remember them so they survive a page or mode change."""
    st.session_state["kept_pdfs"] = {f.name: f.getvalue() for f in (st.session_state.get(widget) or [])}


def _sync_json(widget):
    f = st.session_state.get(widget)
    if f and f.size > intake.PASTE_CAP:
        st.session_state["kept_json"] = " " * (intake.PASTE_CAP + 1)   # reported as too long, without keeping it
    else:
        st.session_state["kept_json"] = f.getvalue().decode("utf-8", "replace") if f else ""


def _clear_pdfs():
    st.session_state["kept_pdfs"] = {}


def _clear_json():
    st.session_state["kept_json"] = ""


def intake_panel(mode):
    """Draws the chosen intake mode. Returns (files, pasted text, sample id)."""
    files, pasted, sample_id = [], "", None
    if mode == MODES[0]:
        st.write("Upload one or more supplier invoices as text or scanned PDFs. Each invoice is read and checked before payment.")
        widget = f"pdfs_{st.session_state.get('pdf_round', 0)}"
        st.file_uploader("Invoice PDFs", type=["pdf"], accept_multiple_files=True, key=widget,
                         label_visibility="collapsed", on_change=_sync_pdfs, args=(widget,))
        files = list(st.session_state.get("kept_pdfs", {}).items())   # (name, bytes), kept across pages and modes
        if files and not st.session_state.get(widget):
            st.markdown(f'<div class="muted">Kept from earlier: {esc(", ".join(n for n, _ in files))}</div>',
                        unsafe_allow_html=True)
            st.button("Clear kept files", key="clear_pdfs", on_click=_clear_pdfs)
        st.caption(f"Up to {MAX_FILES} files at a time, 10 MB and 10 pages each. Files are sent to an AI service to be "
                   "read. Use made-up data only; this demo is not set up for real supplier or bank details.")
        if len(files) > MAX_FILES:
            st.warning(f"Only the first {MAX_FILES} files will be checked.")
    elif mode == MODES[1]:
        sample_id = st.selectbox("Invoice", key="sample_pick", options=list(INVOICES.keys()))
        inv, thumb = INVOICES[sample_id], sample_thumb(sample_id)
        left, right = st.columns([4, 1.3])
        with left:
            st.markdown(f"**{inv['invoice_number']}** ({sample_id})")
            st.write(f"Supplier {SUPPLIERS.get(inv['supplier_id'], {}).get('name', inv['supplier_id'])}")
            st.write(plain(f"PO {inv.get('po_number') or 'none'} · Total {money(inv['stated_total'])}"))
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
        widget = f"jsonfile_{st.session_state.get('json_round', 0)}"
        up = st.file_uploader("Invoice file (.json)", type=["json"], key=widget, on_change=_sync_json, args=(widget,))
        if st.session_state.get("kept_json") and not up:
            st.markdown('<div class="muted">A JSON file from earlier is kept and will be used.</div>', unsafe_allow_html=True)
            st.button("Clear kept file", key="clear_json", on_click=_clear_json)
        pasted = st.text_area("Or paste invoice JSON", height=200, placeholder=EXAMPLE, key="paste_text",
                              max_chars=intake.PASTE_CAP)
        with st.expander("Show example format"):
            st.code(EXAMPLE, language="json")
    return files, pasted, sample_id


# ------------------------------------------------------------------ running a review
def run_one(job):
    """Runs the four agents on one job, showing each as it finishes."""
    G = gate()
    status, detail, final = {a: "Pending" for _, a in G.ORDER}, {}, None
    board = st.empty()
    status["RecordReader"] = "Running"
    board.markdown(steps_html(status, live=True), unsafe_allow_html=True)
    for _, agent, state in G.stream_review(job["invoice_id"], job["invoice"], allow_note=job["charge"]):
        final = state
        status.update({a: s for a, s in state["status"].items() if s != "Pending"})
        detail.update(agent_details(state))
        nxt = G.next_agent(agent, state)
        if nxt:
            status[nxt] = "Running"
        board.markdown(steps_html(status, detail, live=True), unsafe_allow_html=True)
    return final


def finish(job, final):
    """The result to keep on screen. The PDF bytes and the limit counter are not kept."""
    saved, charge = None, job["charge"]
    if final and storage.enabled():
        saved = storage.save_review(job["pdf"], job["name"], job["invoice"] or INVOICES[job["invoice_id"]],
                                    final["case"], job["source"], visitor.visitor_id(), job["hash"], allow=charge)
    review_id = None
    if final:
        try:
            review_id = approvals.record_review(visitor.visitor_id(), final, job["source"], job["hash"], allow=charge)
        except approvals.Unavailable:
            pass   # the Approvals page says what to do
    notice = None
    if final and charge.refused and not final["case"].get("ai_note") and llm.enabled():
        notice = f"The AI note was skipped. {charge.refused}"
    to_check = [k for k, found in job["checks"].items() if not found] + ([] if all(job["line_checks"]) else ["lines"])
    if job["source"] == "sample":
        job = {**job, "fields": INVOICES[job["invoice_id"]]}   # so a sample's fields can be shown and edited too
    return {**{k: v for k, v in job.items() if k not in ("pdf", "charge", "retryable")},
            "state": final, "saved": saved, "notice": notice, "review_id": review_id, "to_check": to_check, "when": now_label()}


def remember(r):
    case = r["state"]["case"]
    history = st.session_state.setdefault("history", [])
    history.insert(0, {"record_id": case["invoice_id"], "verdict": case["recommendation"], "source": r["source"],
                       "when": r["when"], "path": None})
    del history[50:]


def review(mode, files, pasted, sample_id):
    """Reads, reviews and saves everything that was handed in, then redraws the page with the results."""
    st.session_state["open_input"] = False
    ip = limits.client_ip()
    with st.status("Reviewing", expanded=True) as box:
        overall = st.progress(0.0, text="Starting")
        if mode == MODES[0]:
            batch = files[:MAX_FILES]
            overall.progress(0.0, text=f"Reading {len(batch)} file{'s' if len(batch) != 1 else ''}")
            jobs = intake.read_files(batch, ip, progress=lambda done, n: overall.progress(done / n, text=f"Read {done} of {n} files"))
        elif mode == MODES[1]:
            jobs = [intake.sample_job(sample_id, ip)]
        else:
            jobs = [intake.read_json(st.session_state.get("kept_json") or pasted.strip(), ip)]

        good = sum(not j["error"] for j in jobs)
        out, done, again = [], 0, {}
        for j in jobs:
            if len(jobs) > 1 or j["error"]:
                st.markdown(f"**{plain(j['name'])}**")
            if j["error"]:
                (st.warning if j["fields"] is not None else st.error)(plain(j["error"]))
                if j["retryable"] and j["pdf"]:
                    again[j["name"]] = j["pdf"]
                out.append(finish(j, None))
                continue
            try:
                final = run_one(j)
                item = finish(j, final)
            except Exception as error:   # one invoice that trips the rules must not stop the others
                st.error("This invoice could not be reviewed.")
                out.append(finish({**j, "error": f"This invoice could not be reviewed ({type(error).__name__}).",
                                   "fields": None}, None))
                continue
            out.append(item)
            remember(item)
            done += 1
            overall.progress(done / good, text=f"{done} of {good} invoices reviewed")
        box.update(label=f"Review complete: {done} of {len(jobs)} invoice(s)", state="complete", expanded=False)

    if mode == MODES[0]:   # drop the uploaded bytes; keep only files worth sending again
        st.session_state["kept_pdfs"] = again
        st.session_state["pdf_round"] = st.session_state.get("pdf_round", 0) + 1
    st.session_state["results"] = out
    st.session_state.pop("saved_rows", None)
    st.rerun()   # redraw so the top bar and Past Reviews show the new review


# ------------------------------------------------------------------ the page
def page_desk():
    keep_inputs()
    st.session_state.setdefault("mode", MODES[0])
    results = st.session_state.get("results")
    current = results[0]["invoice_id"] if results and results[0].get("invoice_id") else "New review"

    # ---- page heading, then the intake picker on its own row so neither can crowd the other
    design.page_head("Review", "Review Desk,", esc(current))
    st.segmented_control("Intake mode", MODES, key="mode", label_visibility="collapsed", on_change=_open_input, width="stretch")
    mode = st.session_state.get("mode") or MODES[0]

    with st.expander(f"New review: {mode}", expanded=st.session_state.get("open_input", not results)):
        files, pasted, sample_id = intake_panel(mode)
        run = st.button("Review for payment", type="primary", width="stretch", disabled=(mode == MODES[0] and not files))

    if (mode == MODES[0] and files) or mode != MODES[0]:
        warm_up()   # intent shown: preload the review engine while the user finishes
    if run:
        review(mode, files, pasted, sample_id)

    if not results:
        st.markdown(f'<div class="card empty"><div class="tile">{svg(LEDGER, "#1673ff", 30, 1.8)}</div>'
                    '<div class="head" style="justify-content:center"><div class="title">No case open</div></div>'
                    '<div class="muted">Choose Upload invoices, Sample invoice or Paste JSON above, then press '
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
        for i, (tab, r) in enumerate(zip(st.tabs([plain(r["name"]) for r in results]), results)):
            with tab:
                show_case(r, i)
