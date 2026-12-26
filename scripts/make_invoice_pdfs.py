"""Draws one invoice PDF per sample invoice. Each PDF carries the invoice as an attached invoice.json.

Usage:  python scripts/make_invoice_pdfs.py [out_dir]
Needs:  pip install pymupdf
All suppliers, banks and amounts are made up.
"""
import json
import os
import sys
import pymupdf

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(DATA, "invoice_pdfs")
INVOICES = json.load(open(os.path.join(DATA, "sample_data", "invoices.json")))
SUPPLIERS = {s["supplier_id"]: s for s in json.load(open(os.path.join(DATA, "sample_data", "suppliers.json")))}
INK, GREY, RULE = (0.1, 0.1, 0.12), (0.45, 0.45, 0.5), (0.8, 0.8, 0.82)


def draw(inv):
    doc = pymupdf.open()
    pg = doc.new_page(width=612, height=792)
    T = lambda x, y, t, size=10, font="helv", color=INK: pg.insert_text((x, y), str(t), fontsize=size, fontname=font, color=color)
    sup = SUPPLIERS.get(inv["supplier_id"], {"name": "Unknown supplier"})

    pg.draw_rect(pymupdf.Rect(0, 0, 612, 90), color=None, fill=(0.08, 0.33, 0.18))
    T(40, 52, sup["name"], 16, "hebo", (1, 1, 1))
    T(40, 70, "Supplier ID " + inv["supplier_id"], 9, "helv", (0.85, 0.95, 0.88))
    T(430, 56, "INVOICE", 26, "hebo", (1, 1, 1))

    y = 130
    for label, val in (("Invoice number", inv["invoice_number"]), ("Invoice date", inv["invoice_date"]),
                       ("Purchase order", inv.get("po_number") or "none"), ("Internal record", inv["invoice_id"])):
        T(40, y, label, 9, "helv", GREY); T(150, y, val, 10, "hebo"); y += 18
    T(360, 130, "Bill to", 9, "helv", GREY); T(360, 146, "Sample Buyer Co (made up)", 10, "hebo"); T(360, 160, "1 Example Plaza", 10)

    y = 235
    pg.draw_rect(pymupdf.Rect(40, y - 14, 572, y + 6), color=None, fill=(0.94, 0.94, 0.92))
    for x, h in ((46, "SKU"), (120, "Description"), (340, "Qty"), (400, "Unit price"), (490, "Amount")):
        T(x, y, h, 9, "hebo")
    y += 24
    for l in inv["lines"]:
        amount = f"{float(l['quantity']) * float(l['unit_price']):.2f}"
        T(46, y, l["sku"]); T(120, y, l.get("description", l["sku"])[:34]); T(340, y, l["quantity"])
        T(400, y, l["unit_price"]); T(490, y, amount)
        pg.draw_line((40, y + 8), (572, y + 8), color=RULE, width=0.5); y += 24

    y += 14
    T(400, y, "Total due", 11, "hebo"); T(490, y, inv["stated_total"], 12, "hebo")
    y += 50
    T(40, y, "Payment details", 9, "helv", GREY); T(40, y + 16, "Please pay into bank account " + inv["bank_account"], 10, "hebo")
    if inv.get("notes"):
        y += 50
        T(40, y, "Notes", 9, "helv", GREY)
        pg.insert_textbox(pymupdf.Rect(40, y + 6, 572, y + 70), inv["notes"], fontsize=10, fontname="helv", color=INK)
    if inv.get("status") in ("voided", "paid"):
        T(430, 700, inv["status"].upper(), 28, "hebo", (0.75, 0.15, 0.15) if inv["status"] == "voided" else (0.1, 0.5, 0.25))
    T(40, 770, "SYNTHETIC SAMPLE - NOT A REAL INVOICE", 8, "helv", GREY)

    doc.embfile_add("invoice.json", json.dumps(inv, indent=2).encode(), desc="invoice data")
    doc.set_metadata({"title": f"Invoice {inv['invoice_number']} ({inv['invoice_id']}, synthetic)", "subject": inv["invoice_id"]})
    return doc


os.makedirs(OUT, exist_ok=True)
for inv in INVOICES:
    path = os.path.join(OUT, inv["invoice_id"] + ".pdf")
    draw(inv).save(path, deflate=True)
    print("wrote", path)
