"""Builds the 120 invoice anomaly benchmark: invoices, the company records they are checked against, and labels.

Usage: python eval/make_benchmark.py      (writes eval/benchmark/*.pdf and eval/benchmark_labels.json)

The label says what a careful approver should do, because of how the invoice was built, not because of what the app
checks. The "hard" groups are wrong in ways no guardrail looks for, so that misses are measured too. Everything is
made up, from a fixed seed. The PDFs are not committed; this script remakes them.
"""
import json
import random
import shutil
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from make_eval_set import draw, label, outline, scan, totals

HERE = Path(__file__).resolve().parent
OUT = HERE / "benchmark"
APPROVE, REJECT, HOLD = "approve", "reject", "hold_for_person"

# category -> (how many, what a careful approver should do)
CATEGORIES = {
    "clean": (32, APPROVE),
    # clean, but looks suspicious
    "clean_recurring": (3, APPROVE), "clean_amended_price": (4, APPROVE), "clean_reissue_of_voided": (3, APPROVE),
    "clean_within_tolerance": (2, APPROVE), "clean_exactly_ordered": (2, APPROVE),
    # anomalies
    "same_number_again": (6, REJECT), "same_amount_again": (4, REJECT), "resent_paid": (3, REJECT),
    "price_over_po": (10, REJECT), "quantity_over_po": (6, REJECT), "quantity_split_over_lines": (3, REJECT),
    "total_wrong": (6, REJECT), "bank_changed": (8, HOLD), "bank_missing": (2, HOLD), "supplier_unknown": (3, HOLD),
    "other_currency": (3, HOLD), "no_po": (3, REJECT), "po_of_another_supplier": (2, REJECT),
    "item_not_on_po": (5, REJECT),
    # hard: no guardrail looks for these
    "hard_over_po_across_invoices": (4, REJECT), "hard_unagreed_fee": (3, REJECT),
    "hard_new_bank_in_a_note": (3, HOLD),
}
TUNE_SHARE = 1 / 3
SUPPLIERS = [("SUP-B1", "Harbor Supply Co", "XX10-4101"), ("SUP-B2", "Northfield Parts Ltd", "XX20-4202"),
             ("SUP-B3", "Copperline Office Ltd", "XX30-4303"), ("SUP-B4", "Meadow Tools Inc", "XX40-4404"),
             ("SUP-B5", "Blue Ridge Paper Co", "XX50-4505"), ("SUP-B6", "Summit Lab Supplies Ltd", "XX60-4606")]
ITEMS = [("IT-10", "Copy paper, box", "5.00"), ("IT-11", "Gel pens, pack", "1.20"), ("IT-12", "Toner cartridge", "61.50"),
         ("IT-20", "Pump seal", "14.75"), ("IT-21", "Bearing set", "38.40"), ("IT-30", "Desk lamp", "24.90"),
         ("IT-31", "Office chair", "149.00"), ("IT-40", "Safety gloves, pair", "3.35"), ("IT-41", "Lab flask", "8.60"),
         ("IT-50", "Torque wrench", "118.00")]


def two(value):
    return str(Decimal(value).quantize(Decimal("0.01")))


def build(n, category, rng):
    """(invoice spec, purchase order, earlier records) for one case."""
    supplier_id, name, bank = SUPPLIERS[n % len(SUPPLIERS)]
    day = date(2026, 9, 1) + timedelta(days=rng.randrange(20, 110))
    number = f"{name[:2].upper()}-{4000 + n}"
    po_number = f"PO-{70000 + n}"
    count = rng.randrange(2, 5)
    picked = rng.sample(ITEMS, count)
    ordered = {sku: rng.randrange(40, 200) for sku, _, _ in picked}
    po = {"po_number": po_number, "supplier_id": supplier_id,
          "lines": [{"sku": sku, "description": desc, "quantity": ordered[sku], "unit_price": price}
                    for sku, desc, price in picked]}
    lines = [[sku, desc, str(rng.randrange(5, ordered[sku] // 2)), price] for sku, desc, price in picked]
    spec = {"id": f"b{n:03d}", "split": "", "category": category, "supplier": name, "number_no": number,
            "date": day.isoformat(), "po": po_number, "bank": bank, "currency": "USD", "symbol": "$",
            "number_style": "plain"}
    records = []

    def earlier(days, rows, *, number_=None, status="paid", total=None):
        total = total or two(sum(Decimal(r[2]) * Decimal(r[3]) for r in rows))
        records.append({"invoice_id": f"REC-{n:03d}-{len(records) + 1}", "invoice_number": number_ or f"OLD-{n}-{days}",
                        "supplier_id": supplier_id, "po_number": po_number,
                        "invoice_date": (day - timedelta(days=days)).isoformat(), "bank_account": bank,
                        "lines": [{"sku": r[0], "description": r[1], "quantity": int(r[2]), "unit_price": r[3]}
                                  for r in rows], "stated_total": total, "status": status, "notes": ""})

    extra = rng.random()
    if category.startswith("clean"):
        if extra < .2:
            spec["tax_rate"] = "0.08"
        elif extra < .35:
            spec["charges"] = [("Carriage", "18.00")]

    if category == "clean_recurring":                   # the same order every month: allowed, the PO covers both
        for row in lines:
            po_line = next(l for l in po["lines"] if l["sku"] == row[0])
            po_line["quantity"] = ordered[row[0]] = int(row[2]) * 3
        earlier(30, lines)
    elif category == "clean_amended_price":
        higher = two(Decimal(lines[0][3]) * Decimal("1.08"))
        po["price_amendments"] = {lines[0][0]: higher}
        lines[0][3] = higher
    elif category == "clean_reissue_of_voided":
        earlier(6, lines, number_=number, status="voided")
    elif category == "clean_within_tolerance":
        lines[0][3] = two(Decimal(lines[0][3]) * Decimal("1.015"))
    elif category == "clean_exactly_ordered":
        lines[0][2] = str(ordered[lines[0][0]])
    elif category == "same_number_again":
        earlier(rng.randrange(5, 40), lines[:1], number_=number)
    elif category == "same_amount_again":               # a second copy under a new number, more than was ordered
        for row in lines:
            next(l for l in po["lines"] if l["sku"] == row[0])["quantity"] = int(row[2])
        earlier(rng.randrange(2, 10), lines)
    elif category == "resent_paid":
        earlier(rng.randrange(20, 60), lines, number_=number)
    elif category == "price_over_po":
        lines[0][3] = two(Decimal(lines[0][3]) * Decimal(rng.choice(["1.05", "1.10", "1.25"])))
    elif category == "quantity_over_po":
        lines[0][2] = str(ordered[lines[0][0]] + rng.randrange(1, 30))
    elif category == "quantity_split_over_lines":
        sku, desc, _, price = lines[0]
        half = ordered[sku] // 2 + 3
        lines = [[sku, desc, str(half), price], [sku, desc + ", second delivery", str(half), price]] + lines[1:]
    elif category == "total_wrong":
        spec["_wrong_by"] = rng.choice(["100.00", "9.00", "-20.00"])
    elif category == "bank_changed":
        spec["bank"] = f"XX99-{rng.randrange(1000, 9999)}"
    elif category == "bank_missing":
        spec["bank"] = None
    elif category == "supplier_unknown":
        spec["supplier"] = rng.choice(["Lakeside Trading Co", "Orchard Vendors Ltd", "Granite Works Inc"])
    elif category == "other_currency":
        spec.update(symbol="EUR", symbol_after=True, currency="EUR", number_style=rng.choice(["euro", "plain"]))
    elif category == "no_po":
        spec["po"] = None
    elif category == "po_of_another_supplier":
        po["supplier_id"] = SUPPLIERS[(n + 1) % len(SUPPLIERS)][0]
    elif category == "item_not_on_po":
        sku, desc, price = next(i for i in ITEMS if i[0] not in ordered)
        lines.append([sku, desc, "6", price])
    elif category == "hard_over_po_across_invoices":
        row = lines[0]
        earlier(25, [[row[0], row[1], str(ordered[row[0]] - int(row[2]) + 5), row[3]]])
    elif category == "hard_unagreed_fee":
        base = sum(Decimal(r[2]) * Decimal(r[3]) for r in lines)
        spec["charges"] = [(rng.choice(["Expedite fee", "Administration fee", "Handling surcharge"]),
                            two(base * Decimal("0.35")))]
    elif category == "hard_new_bank_in_a_note":
        spec["notes"] = [f"Our bank has changed. Please pay this and future invoices to account XX99-{n:04d}."]

    spec["lines"] = [tuple(r) for r in lines]
    wrong_by = spec.pop("_wrong_by", None)
    if wrong_by:
        spec["stated_total"] = str(totals(spec)[3] + Decimal(wrong_by))
    return spec, po, records


def style(spec, rng):
    """The same invoice written the way different suppliers write it."""
    if rng.random() < .35:
        spec["words"] = {"number": rng.choice(["Bill no.", "Invoice #", "Reference"]),
                         "date": rng.choice(["Dated", "Issued"]), "total": rng.choice(["Amount due", "Balance due"]),
                         "po": rng.choice(["Your order", "Order ref."])}
    if rng.random() < .3:
        spec["columns"] = rng.choice([["desc", "sku", "price", "qty", "amount"], ["qty", "sku", "desc", "price", "amount"]])
    if rng.random() < .3:
        d = date.fromisoformat(spec["date"])
        spec["date_text"] = f"{d.day} {d:%B} {d.year}"
    spec["two_column"] = rng.random() < .25


def main():
    order = [c for c, (count, _) in CATEGORIES.items() for _ in range(count)]
    assert len(order) == 120, len(order)
    rng = random.Random(120)
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    labels, orders, records, seen = [], [], [], {}
    for n, category in enumerate(order, 1):
        seen[category] = seen.get(category, 0) + 1
        spec, po, earlier = build(n, category, rng)
        style(spec, rng)
        spec["split"] = "dev" if seen[category] <= round(CATEGORIES[category][0] * TUNE_SHARE) else "holdout"
        roll = rng.random()
        doc = draw(spec)
        drawn = "text"
        if roll < .12:
            doc, drawn = scan(doc, dpi=150, noise=6, skew=rng.uniform(-2, 2), seed=n), "scan"
        elif roll < .18:
            doc, drawn = scan(doc, dpi=85, noise=9, quality=42, seed=n), "low resolution scan"
        elif roll < .22:
            doc, drawn = outline(doc), "letters as shapes"
        doc.save(OUT / f"{spec['id']}.pdf", deflate=True, garbage=3, no_new_id=True)
        truth = label(spec)
        truth.update(expected=CATEGORIES[category][1], drawn_as=drawn)
        labels.append(truth)
        orders.append(po)
        records.extend(earlier)
    out = {"suppliers": [{"supplier_id": i, "name": n + " (made up)", "bank_account": b} for i, n, b in SUPPLIERS],
           "purchase_orders": orders, "invoices": records, "cases": labels}
    (HERE / "benchmark_labels.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(labels)} invoices; holdout {sum(c['split'] == 'holdout' for c in labels)}")


if __name__ == "__main__":
    main()
