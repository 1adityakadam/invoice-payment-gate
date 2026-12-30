from gate.llm import ask
from typing import TypedDict, List, Dict, Callable, Optional
from decimal import Decimal
import json, os, re

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "sample_data")


def load(name):
    with open(os.path.join(DATA, name + ".json")) as f:
        return json.load(f)


SUPPLIERS = {s["supplier_id"]: s for s in load("suppliers")}
POS = {p["po_number"]: p for p in load("purchase_orders")}
INVOICES = {i["invoice_id"]: i for i in load("invoices")}

PRICE_TOLERANCE = Decimal("0.02")   # 2% over PO price is allowed
RECORDS_CURRENCY = "USD"            # a purchase order without a currency is in this money


def key(value):
    """For matching names and codes: spacing, punctuation and capitals are ignored, so "PO 100" is "po-100"."""
    return re.sub(r"[\W_]+", "", str(value or "")).casefold()


def name_key(name):
    """A company name for matching: no remarks in brackets, and Ltd/Limited and Co/Company are the same."""
    words = re.findall(r"[^\W_]+", re.sub(r"\([^)]*\)", " ", str(name or "")).casefold())
    return "".join({"limited": "ltd", "company": "co"}.get(w, w) for w in words)


def find(table, value):
    """The record in `table` whose key matches, ignoring spacing and punctuation."""
    wanted = key(value)
    return next((record for name, record in table.items() if key(name) == wanted), None) if wanted else None


class AgentState(TypedDict):
    invoice_id: str
    invoice: Dict
    data: Dict
    concerns: List[Dict]
    rebuttals: Dict
    case: Dict
    logs: List[str]
    status: Dict
    allow_note: Optional[Callable]   # asked before the paid AI note; None means always allowed
    review_id: str                   # names this review in the audit log and the trace


def D(x):
    return Decimal(str(x))


def line_total(line):
    return (D(line["quantity"]) * D(line["unit_price"])).quantize(Decimal("0.01"))


def payment_status(inv):
    """'paid' or 'voided' if the invoice, or the record already on file for it, says so. Otherwise None."""
    on_file = find(INVOICES, inv["invoice_id"]) or {}
    same = all(key(on_file.get(k)) == key(inv.get(k)) for k in ("supplier_id", "invoice_number"))
    for record in (inv, on_file if same else {}):
        status = str(record.get("status", "")).strip().lower()
        if status in ("paid", "voided"):
            return status
    return None


# ---------------------------------------------------------------- Agent 1
class RecordReaderAgent:
    """Loads the invoice, supplier, PO and earlier invoices."""

    def __call__(self, state: AgentState) -> AgentState:
        state["status"]["RecordReader"] = "Running"
        inv = state.get("invoice") or INVOICES.get(state["invoice_id"])   # an uploaded invoice wins over the samples
        if inv is None:
            state["data"] = None
            state["logs"].append("RecordReader: invoice not found")
            state["status"]["RecordReader"] = "Failed"
            return state
        if not inv.get("supplier_id") and inv.get("supplier_name"):   # no id printed: match the name on file
            name = name_key(inv["supplier_name"])
            found = next((i for i, s in SUPPLIERS.items() if name and name_key(s["name"]) == name), "")
            inv = {**inv, "supplier_id": found}
        supplier = find(SUPPLIERS, inv["supplier_id"])
        if supplier:   # use the id as the records write it
            inv = {**inv, "supplier_id": supplier["supplier_id"]}
        state["data"] = {
            "invoice": inv,
            "supplier": supplier,
            "po": find(POS, inv.get("po_number")),
            "history": [i for i in INVOICES.values()
                        if inv["supplier_id"] and i["supplier_id"] == inv["supplier_id"]
                        and key(i["invoice_id"]) != key(inv["invoice_id"]) and i["invoice_date"] <= inv["invoice_date"]],
        }
        n = len(state["data"]["history"])
        state["logs"].append(f"RecordReader: loaded {inv['invoice_id']} with {n} earlier invoice{'s' if n != 1 else ''}")
        state["status"]["RecordReader"] = "Done"
        return state


# ---------------------------------------------------------------- Agent 2
class RiskInvestigatorAgent:
    """Raises concerns using plain-code checks. All math is code, never a model."""

    def __call__(self, state: AgentState) -> AgentState:
        state["status"]["RiskInvestigator"] = "Running"
        d = state["data"]
        concerns = []

        def add(code, claim, evidence, hold=False, **extra):
            concerns.append({"id": f"C{len(concerns) + 1}", "code": code, "claim": claim,
                             "evidence": evidence, "hold": hold, **extra})

        if d:
            inv, po, sup = d["invoice"], d["po"], d["supplier"]

            computed = sum((line_total(l) for l in inv["lines"]), Decimal("0"))
            tax, other = D(inv.get("tax") or 0), D(inv.get("other_charges") or 0)
            expected = computed + tax + other
            if expected != D(inv["stated_total"]):
                parts = f"sum of lines {computed}" + (f" + tax {tax}" if tax else "") + (f" + other charges {other}" if other else "")
                add("TOTAL_MISMATCH", f"Stated total {inv['stated_total']} != {parts}", "stated_total")

            status = payment_status(inv)
            if status:
                add("NOT_PAYABLE", f"This invoice is already marked {status}", "status")

            for prev in d["history"]:
                same_number = key(prev["invoice_number"]) == key(inv["invoice_number"])
                same_amount = (D(prev["stated_total"]) == D(inv["stated_total"])
                               and key(prev.get("po_number")) == key(inv.get("po_number")))
                if same_number or same_amount:
                    add("POSSIBLE_DUPLICATE",
                        f"Matches earlier invoice {prev['invoice_id']} ({'same number' if same_number else 'same amount and PO'})",
                        prev["invoice_id"], prev_id=prev["invoice_id"])

            currency = str(inv.get("currency") or "").upper()
            records = str((po or {}).get("currency") or RECORDS_CURRENCY)
            other_money = bool(currency) and currency != records   # prices cannot be compared then
            if other_money:
                add("CURRENCY_MISMATCH", f"Invoice is in {currency}, but the price records are in {records}",
                    "currency", hold=True)

            if not po:
                add("NO_PO", "No purchase order found", "po_number")
            elif sup and key(po["supplier_id"]) != key(inv["supplier_id"]):
                add("PO_WRONG_SUPPLIER", f"{po['po_number']} belongs to {po['supplier_id']}, not {inv['supplier_id']}", "po_number")
            else:
                po_lines = {key(l["sku"]): l for l in po["lines"]}
                billed_qty = {}   # per SKU, so splitting a quantity over several lines cannot get past the PO
                for l in inv["lines"]:
                    pl = po_lines.get(key(l["sku"]))
                    if pl is None:
                        add("SKU_NOT_ON_PO", f"{l['sku']} is not on the PO", l["sku"])
                        continue
                    if not other_money and D(l["unit_price"]) > D(pl["unit_price"]) * (1 + PRICE_TOLERANCE):
                        add("PRICE_OVER_PO", f"{l['sku']} billed at {l['unit_price']}, PO price {pl['unit_price']}",
                            l["sku"], sku=pl["sku"], billed=l["unit_price"])
                    billed_qty[pl["sku"]] = billed_qty.get(pl["sku"], Decimal("0")) + max(D(l["quantity"]), Decimal("0"))
                for sku, qty in billed_qty.items():
                    ordered = po_lines[key(sku)]["quantity"]
                    if qty > D(ordered):
                        add("QTY_OVER_PO", f"{sku} qty {qty} > PO qty {ordered}", sku)

            if not sup:
                named = inv["supplier_id"] or inv.get("supplier_name")
                add("SUPPLIER_UNKNOWN", f"Supplier {named} is not in the supplier records" if named
                    else "No supplier ID on the invoice", "supplier_id", hold=True)
            if not inv["bank_account"]:
                add("BANK_MISSING", "No bank account on the invoice", "bank_account", hold=True)
            elif sup and key(inv["bank_account"]) != key(sup["bank_account"]):
                add("BANK_CHANGED", "Bank account differs from supplier master record", "bank_account", hold=True)

        state["concerns"] = concerns
        state["logs"].append(f"RiskInvestigator: raised {len(concerns)} concern{'s' if len(concerns) != 1 else ''}")
        state["status"]["RiskInvestigator"] = "Done"
        return state


# ---------------------------------------------------------------- Agent 3
class SupplierAdvocateAgent:
    """Looks for an honest explanation for each concern. Can never explain away changed bank details."""

    def __call__(self, state: AgentState) -> AgentState:
        state["status"]["SupplierAdvocate"] = "Running"
        d = state["data"]
        out = {}
        for c in state["concerns"]:
            if c["hold"]:
                continue
            if c["code"] == "POSSIBLE_DUPLICATE":
                prev = next((h for h in d["history"] if h["invoice_id"] == c["prev_id"]), None)
                if prev and prev["status"] == "voided":
                    out[c["id"]] = f"Earlier invoice {c['prev_id']} was voided, so this is a reissue"
            elif c["code"] == "PRICE_OVER_PO" and d["po"]:
                new_price = d["po"].get("price_amendments", {}).get(c["sku"])
                if new_price is not None and D(c["billed"]) <= D(new_price):   # the price on this concern's own line
                    out[c["id"]] = f"Signed PO amendment sets {c['sku']} to {new_price}"
        state["rebuttals"] = out
        state["logs"].append(f"SupplierAdvocate: offered {len(out)} explanation{'s' if len(out) != 1 else ''}")
        state["status"]["SupplierAdvocate"] = "Done"
        return state


# ---------------------------------------------------------------- Agent 4
class CaseWriterAgent:
    """Writes the case for the human approver. It recommends; it never pays."""

    def __call__(self, state: AgentState) -> AgentState:
        state["status"]["CaseWriter"] = "Running"
        for agent, why in (("RiskInvestigator", "there is no invoice to check"),
                           ("SupplierAdvocate", "nothing it may explain")):
            if state["status"][agent] == "Pending":   # the graph routed past it
                state["status"][agent] = "Skipped"
                state["logs"].append(f"{agent}: skipped, {why}")
        open_c = [c for c in state["concerns"] if c["id"] not in state["rebuttals"]]
        resolved = [c for c in state["concerns"] if c["id"] in state["rebuttals"]]
        stop = None
        if state["data"] is None:
            rec, stop = "hold_for_person", "invoice not found"
        elif any(c["hold"] for c in open_c):
            held = {c["code"] for c in open_c if c["hold"]}
            rec = "hold_for_person"
            stop = ("bank details changed" if "BANK_CHANGED" in held else
                    "supplier or bank details are missing" if held & {"SUPPLIER_UNKNOWN", "BANK_MISSING"} else
                    "the invoice is in another currency")
        elif open_c:
            rec = "reject"
        else:
            rec = "approve"
        state["case"] = {
            "invoice_id": state["invoice_id"],
            "recommendation": rec,
            "stop_reason": stop,
            "open_concerns": [f"{c['code']}: {c['claim']}" for c in open_c],
            "explained_concerns": [f"{c['code']}: {state['rebuttals'][c['id']]}" for c in resolved],
        }
        reason = f"Stop reason: {stop}. " if stop else ""
        facts = f"Recommendation: {rec}. {reason}Open concerns: {state['case']['open_concerns']}. Explained concerns: {state['case']['explained_concerns']}."
        state["case"]["ai_note"] = ask(facts, "You help a person who makes the final decision. In two plain sentences explain why this recommendation was reached. Use ONLY the facts given. Do not add numbers or names that are not given. Do not change the recommendation.", allow=state.get("allow_note"))
        state["logs"].append(f"CaseWriter: recommends {rec}")
        state["status"]["CaseWriter"] = "Done"
        return state
