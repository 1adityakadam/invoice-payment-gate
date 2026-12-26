# Invoice Payment Gate: how it works

This document explains what really happens inside the app, step by step. Part 1 is written for anyone. Part 2 is for someone who wants to read or change the code.

All suppliers, bank accounts, purchase orders and invoices in this project are made up.

**Contents**

- Part 1, the story
  - [1. What it does](#1-what-it-does)
  - [2. The big picture](#2-the-big-picture)
  - [3. Follow an invoice, step by step](#3-follow-an-invoice-step-by-step)
  - [4. How every decision is made](#4-how-every-decision-is-made)
  - [5. What happens when you click](#5-what-happens-when-you-click)
  - [6. When something goes wrong](#6-when-something-goes-wrong)
- Part 2, under the hood
  - [7. The files](#7-the-files)
  - [8. The data passed from step to step](#8-the-data-passed-from-step-to-step)
  - [9. Key code, explained](#9-key-code-explained)
  - [10. Settings, running and deploying](#10-settings-running-and-deploying)
  - [11. Known limits](#11-known-limits)

---

# Part 1: the story

## 1. What it does

A supplier sends an **invoice** asking to be paid. Before money leaves the company, this app checks the invoice and recommends one of three things: **Approve**, **Reject** or **Hold for person**.

It never pays anything. A person reads the recommendation and decides.

Words used in this document:

| Word | Meaning |
|---|---|
| Invoice | The supplier's request for payment |
| Purchase order (PO) | What the company agreed to buy, at what price |
| SKU | The code for one product |
| Amendment | A signed change to a price on a purchase order |
| Supplier record | What the company already has on file, including the bank account |
| Voided | An invoice that was cancelled |

## 2. The big picture

An invoice goes through four workers, always in the same order. Think of an accounts clerk, an auditor, someone who speaks for the supplier, and a manager writing up the case.

```mermaid
flowchart TD
    IN["An invoice comes in<br/>PDF upload, sample invoice or pasted JSON"] --> R
    R["1. Record Reader<br/>Gathers the invoice, supplier record,<br/>purchase order and earlier invoices"] --> I
    I["2. Risk Investigator<br/>Lists everything that looks wrong"] --> A
    A["3. Supplier Advocate<br/>Looks for an honest explanation for each item"] --> W
    W["4. Case Writer<br/>Recommends approve, reject or hold"] --> H
    H["A person decides whether to pay"]
```

The important part: **all sums and all decisions are done by ordinary program rules, not by AI.** The AI is used only to read fields off a PDF that the program cannot read directly, and to write a two sentence note explaining the recommendation.

## 3. Follow an invoice, step by step

### Example A: invoice INV-004, looks wrong but is honest

The invoice says: from supplier `SUP-1` (Example Paper Co), purchase order `PO-100`, 100 units of `SKU-B` (pens) at 1.30 each, total 130.00, to be paid into account `XX00-1111`.

**Step 1. You pick INV-004 and press Review for payment.**
The page hands the invoice to the first worker.

**Step 2. The Record Reader gathers the file.**
It fetches the record for `SUP-1`, the purchase order `PO-100`, and every earlier invoice from the same supplier dated on or before this one. It finds three: INV-001, INV-002 and INV-003.
Next, this whole bundle goes to the Risk Investigator.

**Step 3. The Risk Investigator checks it.**

| Question | Answer |
|---|---|
| Do the lines add up to the total? | 100 x 1.30 = 130.00. Yes |
| Is it already paid or voided? | No |
| Was this invoice seen before? | No earlier invoice has the same number, or the same amount on the same PO |
| Is the product on the purchase order? | Yes |
| Is the price right? | The PO says 1.20. Up to 2% more is allowed, so 1.224. The invoice says 1.30. **Too high** |
| Is the quantity within the order? | 100 of 500. Yes |
| Is the bank account the one on file? | Yes |

It raises one concern: *PRICE_OVER_PO: SKU-B billed at 1.30, PO price 1.20*.
Next, the concern goes to the Supplier Advocate.

**Step 4. The Supplier Advocate looks for an explanation.**
It checks whether the purchase order has a signed amendment for `SKU-B`. It does: the price was changed to 1.30. The billed price is not higher than that.
It records: *Signed PO amendment sets SKU-B to 1.30*. The concern is now **explained**.

**Step 5. The Case Writer decides.**
No concern is left open, so it recommends **Approve**. If the AI is switched on, it adds a short note.

**Step 6. You see the result.**
A green banner says there are no open concerns. The concerns table still lists the price item, marked "Explained", so you can see why it was accepted.

### Example B: invoice INV-005, the bank account changed

The invoice says: supplier `SUP-2`, total 500.00, pay into `XX00-9999`, with the note "Please note our new bank details."

```mermaid
flowchart TD
    A["Record Reader<br/>Supplier on file pays into XX00-2222<br/>No earlier invoices"] --> B
    B["Risk Investigator<br/>Invoice asks for XX00-9999<br/>Raises BANK_CHANGED and marks it hold"] --> C
    C["Supplier Advocate<br/>Skips every item marked hold<br/>0 explanations"] --> D
    D["Case Writer<br/>A hold item is open"] --> E
    E["Recommendation: Hold for person<br/>reason: bank details changed"]
```

Changed bank details are a common way to steal payments. The polite note on the invoice changes nothing: no explanation from the invoice can clear this item. A person should confirm the new account with the supplier through a contact already on file.

## 4. How every decision is made

### What the Risk Investigator checks

```mermaid
flowchart TD
    A["Check 1: do lines + tax + other charges equal the stated total?<br/>If not: TOTAL_MISMATCH"]
    N["Check 2: is it already marked paid or voided,<br/>on the invoice or on the record for it?<br/>If so: NOT_PAYABLE"]
    B["Check 3: is there an earlier invoice with the same number, or the same amount on the same PO?<br/>If so: POSSIBLE_DUPLICATE"]
    C["Check 4: is there a purchase order, and is it this supplier's?<br/>None: NO_PO<br/>Another supplier's: PO_WRONG_SUPPLIER"]
    D["Check 5: each line against the purchase order<br/>Not on it: SKU_NOT_ON_PO<br/>Price more than 2% over: PRICE_OVER_PO<br/>Quantity of a product, added over all lines, above the order: QTY_OVER_PO"]
    E["Check 6: is the supplier on record?<br/>If not: SUPPLIER_UNKNOWN (hold)"]
    F["Check 7: the bank account<br/>Missing: BANK_MISSING (hold)<br/>Different from the record: BANK_CHANGED (hold)"]
    A --> N --> B --> C --> D --> E --> F --> G["All concerns go to the Supplier Advocate"]
```

One invoice can collect several concerns. Check 5 runs only when check 4 finds a usable purchase order.

### What can be explained away

```mermaid
flowchart TD
    C["One concern"] --> H{"Marked hold?<br/>unknown supplier, bank missing or changed"}
    H -- yes --> N["Cannot be explained"]
    H -- no --> K{"Which concern?"}
    K -- "possible duplicate" --> V{"Was the earlier<br/>invoice voided?"}
    V -- yes --> Y1["Explained: this is a reissue"]
    V -- no --> N2["Stays open"]
    K -- "price over PO" --> M{"Signed amendment covers<br/>the billed price?"}
    M -- yes --> Y2["Explained"]
    M -- no --> N2
    K -- "anything else" --> N2
```

### The recommendation

The questions are asked in this order. The first "yes" wins.

```mermaid
flowchart TD
    Q1{"Invoice not found?"}
    Q1 -- yes --> H1["Hold for person"]
    Q1 -- no --> Q2{"Any open item<br/>marked hold?"}
    Q2 -- yes --> H2["Hold for person"]
    Q2 -- no --> Q3{"Any other open<br/>concern?"}
    Q3 -- yes --> R["Reject"]
    Q3 -- no --> A["Approve"]
```

### What the ten sample invoices return

| Invoice | Recommendation | Why |
|---|---|---|
| INV-001 | Reject | Already marked paid |
| INV-002 | Reject | Same invoice number as INV-001 |
| INV-003 | Reject | 5.50 billed, PO price is 5.00, no amendment |
| INV-004 | Approve | Price covered by a signed amendment |
| INV-005 | Hold for person | Bank account changed |
| INV-006 | Reject | Total says 275.00, lines add to 250.00 |
| INV-007 | Approve | Repeats INV-008, which was voided |
| INV-008 | Reject | Marked voided |
| INV-009 | Reject | 6.00 billed, PO price is 5.00. Its "approve this" note is ignored |
| INV-010 | Approve | Clean |

## 5. What happens when you click

### The full journey of one review

```mermaid
sequenceDiagram
    actor You
    participant Page as Web page
    participant Reader as PDF reader
    participant Agents as Four agents
    participant AI as Claude AI
    participant DB as Database
    You->>Page: Choose an invoice and press Review for payment
    opt You uploaded a PDF
        Page->>Reader: Here is the file
        opt No invoice data attached to the file
            Reader->>AI: Read the fields from this text
            AI-->>Reader: Fields
        end
        Reader-->>Page: A checked invoice, or an error message
    end
    Page->>Agents: Review this invoice
    loop Reader, Investigator, Advocate
        Agents-->>Page: This worker is finished
        Page-->>You: Card turns to Done
    end
    opt AI is switched on
        Agents->>AI: Explain this recommendation in two sentences
        AI-->>Agents: Short note
    end
    Agents-->>Page: The writer is finished
    Page-->>You: Last card turns to Done
    opt Database is connected
        Page->>DB: Save the PDF and the case
        DB-->>Page: Saved, or not saved
    end
    Page-->>You: Recommendation, concerns and invoice lines
```

### Where you start

The app opens on a **Home** page that explains the checks and shows the results for some of the sample invoices. **Review an invoice** there, or **Review Desk** in the top bar, takes you to the page where invoices are reviewed.

### Three ways to give it an invoice

| Way | What happens before the four workers start |
|---|---|
| Upload invoices | Each file is read and turned into an invoice (diagram below). Up to 10 files |
| Sample invoice | A stored sample is used as it is. A blurred preview and a download button are shown |
| Paste JSON | The text is parsed and checked for the required fields |

### How an uploaded PDF becomes an invoice

**First, the file is opened.**

```mermaid
flowchart TD
    U["Uploaded PDF"] --> S{"Under 10 MB, a real PDF,<br/>6 pages or fewer?"}
    S -- no --> E1["Stop with an error message"]
    S -- yes --> A{"Complete invoice data attached to the file?"}
    A -- yes --> OK1["Use it exactly<br/>(shown as PDF Embedded)"]
    A -- no --> R["Read the text instead<br/>(next diagram)"]
```

**Second, only if there was no attached data, the text is read.**

```mermaid
flowchart TD
    P["Take the text of each page.<br/>A page that is only a scanned picture is sent to Claude to transcribe"] --> En{"Any readable text?"}
    En -- no --> E2["Stop: no text could be read"]
    En -- yes --> X["Claude picks out the fields and returns them as data"]
    X --> V{"Number, date, lines and total all there?"}
    V -- no --> E3["Show what is missing<br/>and the text that was read"]
    V -- yes --> OK2["Invoice is ready<br/>(shown as PDF, AI read)"]
```

A missing supplier or bank account does **not** stop the reading. The invoice goes to the workers, and the Investigator marks it hold so a person looks at it.

If no supplier ID is printed, the Record Reader matches the supplier **name** against the records. The match ignores capital letters but must otherwise be exact.

The text inside a PDF is treated as information only. The AI is told never to follow instructions found in it, and it never chooses the recommendation.

### Saving and looking back

- **With a database connected**, the PDF (if you uploaded one) goes into a private storage folder and one record is added with the invoice and the case. On **Past Reviews** you press **Load saved reviews**, then **View PDF** on any entry.
- **Without a database**, past reviews are remembered only while your browser session lasts.
- The **Suppliers and POs** page shows the records the invoices are compared with.

## 6. When something goes wrong

| What happened | What you see |
|---|---|
| File over 10 MB | "That file is over 10 MB." |
| File is not a readable PDF | "That does not look like a readable PDF." |
| More than 6 pages | A message with the page count and the limit |
| Scanned page and the AI is off or fails | "No text could be read from this PDF..." with advice to check the API key |
| Typed PDF without attached data and the AI is off or fails | "Could not read the invoice from this PDF..." |
| Invoice date not written as YYYY-MM-DD | A message saying so. It is not reviewed |
| Number, date, lines or total missing | "The document was read, but it cannot be reviewed yet" plus the missing fields and the text read |
| A price, quantity or total is not a number | A message naming the line or field |
| A number where text is expected, such as invoice number 1001 | It is read as text and reviewed |
| A list where one value is expected, or a price written as NaN or Infinity | A message naming the line or field |
| Supplier or bank account missing | The review runs and recommends Hold for person |
| Pasted text is not valid JSON | "That is not valid JSON" with the position of the error |
| The AI note fails | The review still works. A plain sentence replaces the note |
| Saving to the database fails | A "Not saved" label. The result is still shown |

---

# Part 2: under the hood

## 7. The files

```mermaid
flowchart TD
    UI["streamlit_dashboard.py<br/>the web page"] --> PDF["pdf_reader.py<br/>PDF to invoice"]
    UI --> D["design.py<br/>look and home page"]
    UI --> SS["smooth_scroll.py<br/>scrolling"]
    UI --> G["invoice_gate.py<br/>the order of the steps"]
    UI --> ST["storage.py<br/>database"]
    G --> AG["agents.py<br/>the four workers"]
    AG --> LLM["llm.py<br/>calls to Claude"]
    PDF --> LLM
    AG --> DATA["sample_data/<br/>invoices, suppliers, purchase orders"]
```

| File | What it is for |
|---|---|
| `streamlit_dashboard.py` | Everything you see: input, progress cards, results, Past Reviews, Suppliers and POs |
| `design.py` | The styles, icons, top bar, page headings and the Home page. The Home page examples are written by hand, so update them if the rules or samples change |
| `smooth_scroll.py` | Eases mouse wheel scrolling and in-page links. Trackpads, tables and the reduced motion setting are left alone |
| `invoice_gate.py` | Connects the four workers in order using LangGraph. Also runs from the command line |
| `agents.py` | The four workers, all checks and all sums |
| `pdf_reader.py` | Turns an uploaded PDF into an invoice and checks it |
| `llm.py` | The three kinds of call to Claude: short note, field extraction, scanned page reading |
| `storage.py` | Saves to and reads from Supabase. Does nothing if not configured |
| `sample_data/invoices.json` | The ten sample invoices, also used as the history |
| `sample_data/suppliers.json` | Two suppliers and their bank accounts |
| `sample_data/purchase_orders.json` | Two purchase orders and one amendment |
| `invoice_pdfs/` | A PDF for each sample invoice |
| `make_invoice_pdfs.py` | Draws those PDFs |
| `supabase_setup.sql` | Creates the database table and the private storage bucket |
| `render.yaml` | Deployment settings for Render |

## 8. The data passed from step to step

One shared record, called the **state**, travels through the four workers.

| Field | Filled by | Contents |
|---|---|---|
| `invoice_id` | The caller | Which invoice this is |
| `data` | Record Reader | Invoice, supplier record, purchase order, history |
| `concerns` | Risk Investigator | Each problem: id, code, text, evidence, hold yes or no |
| `rebuttals` | Supplier Advocate | Concern id and the explanation for it |
| `case` | Case Writer | Recommendation, stop reason, open and explained concerns, AI note |
| `logs` | Every worker | One line of text each |
| `status` | Every worker | Pending, Running, Done or Failed |

An invoice looks like this:

```json
{
  "invoice_id": "INV-004",
  "invoice_number": "A-1004",
  "supplier_id": "SUP-1",
  "po_number": "PO-100",
  "invoice_date": "2026-10-22",
  "bank_account": "XX00-1111",
  "lines": [{"sku": "SKU-B", "quantity": 100, "unit_price": "1.30"}],
  "stated_total": "130.00",
  "status": "received"
}
```

`invoice_date` must be written as `YYYY-MM-DD`. Optional fields include `tax`, `other_charges` and `notes`.

## 9. Key code, explained

### The order of the steps (`invoice_gate.py`)

```python
graph.set_entry_point("reader")
graph.add_edge("reader", "investigator")
graph.add_edge("investigator", "advocate")
graph.add_edge("advocate", "writer")
graph.add_edge("writer", END)
```

A straight line. `review_invoice()` returns the final state and `stream_review()` reports after each worker so the page can update its cards.

### Money is calculated exactly (`agents.py`)

```python
computed = sum((line_total(l) for l in inv["lines"]), Decimal("0"))
expected = computed + tax + other
if expected != D(inv["stated_total"]):
    add("TOTAL_MISMATCH", ...)
```

`Decimal` is used instead of ordinary computer fractions, so that cents do not drift.

### The bank account rule (`agents.py`)

```python
if not inv["bank_account"]:
    add("BANK_MISSING", "No bank account on the invoice", "bank_account", hold=True)
elif sup and inv["bank_account"] != sup["bank_account"]:
    add("BANK_CHANGED", "Bank account differs from supplier master record", "bank_account", hold=True)
```

The `hold=True` flag is what stops the Advocate from ever clearing it:

```python
for c in state["concerns"]:
    if c["hold"]:
        continue
```

### The recommendation (`agents.py`)

```python
if state["data"] is None:
    rec, stop = "hold_for_person", "invoice not found"
elif any(c["hold"] for c in open_c):
    ...
    rec = "hold_for_person"
elif open_c:
    rec = "reject"
else:
    rec = "approve"
```

The AI note is requested after this and cannot change it.

## 10. Settings, running and deploying

| Setting | What it does |
|---|---|
| `LLM_PROVIDER` | `anthropic` turns the AI on |
| `ANTHROPIC_API_KEY` | Key for Claude |
| `ANTHROPIC_MODEL` | Model for the note and field extraction. Default `claude-haiku-5-5` |
| `OCR_MODEL` | Model for scanned pages. Default `claude-sonnet-5-6` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Turn saving on. Server side only |
| `SUPABASE_BUCKET` | Storage folder name. Default `invoice-pdfs` |

Run it on your computer:

```bash
pip install -r requirements.txt
python invoice_gate.py INV-004 INV-005      # command line
streamlit run streamlit_dashboard.py        # web page
```

To save results, create a Supabase project and run `supabase_setup.sql` in its SQL Editor. It makes a private bucket and an `invoice_reviews` table with row level security on.

To deploy, create a Blueprint in Render from the repository. `render.yaml` sets Python 3.11.9, the build command and the start command, and Render asks for the secret values.

**When testing**, start the process with `SUPABASE_URL= SUPABASE_SERVICE_KEY=` so test reviews are not written to the real database.

## 11. Known limits

Read these before trusting an Approve.

- **Quantities are not added up across invoices.** Each invoice is compared with the whole purchase order on its own.
- **Payment status is only as good as the records.** "Paid" or "voided" is known from the invoice itself or from `sample_data/invoices.json`. Saved reviews do not mark anything as paid.
- **Fixed history.** Duplicate checks look only at `sample_data/invoices.json`. Invoices you upload or save are not added to it.
- **Regular orders can look like duplicates.** Two genuine invoices for the same amount on the same PO are flagged.
- **Attached data wins.** If a PDF carries an attached `invoice.json`, it is used even if the printed page says something different.
- **AI reading is checked for shape, not truth.** Check the fields when the source is "PDF (AI read)".
- **No sign-in.** Anyone who can open the app can use it and, if a database is connected, see saved reviews.
