# Invoice Payment Gate: how it works

This document explains what the app does, why it was built this way, how it was tested and where it still falls short. Part 1 is written for anyone. Part 2 is the evidence. Part 3 is for someone who wants to run or change the code.

All suppliers, bank accounts, purchase orders and invoices in this project are made up.

**Contents**

- Part 1, the story
    - [1. What it does](#1-what-it-does)
    - [2. The big picture](#2-the-big-picture)
    - [3. Follow an invoice, step by step](#3-follow-an-invoice-step-by-step)
    - [4. How every decision is made](#4-how-every-decision-is-made)
    - [5. How an uploaded PDF is read](#5-how-an-uploaded-pdf-is-read)
    - [6. Saved history](#6-saved-history)
    - [7. Request limits](#7-request-limits)
    - [8. When something goes wrong](#8-when-something-goes-wrong)
- Part 2, the evidence
    - [9. Six questions](#9-six-questions)
    - [10. Decisions and tradeoffs](#10-decisions-and-tradeoffs)
    - [11. Failures found and how they were fixed](#11-failures-found-and-how-they-were-fixed)
    - [12. How we know it works](#12-how-we-know-it-works)
    - [13. What is still weak](#13-what-is-still-weak)
- Part 3, under the hood
    - [14. The files](#14-the-files)
    - [15. The data passed from step to step](#15-the-data-passed-from-step-to-step)
    - [16. Running, testing and deploying](#16-running-testing-and-deploying)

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

An invoice goes through up to four workers. Think of an accounts clerk, an auditor, someone who speaks for the supplier, and a manager writing up the case. Plain code skips a worker that has nothing to do.

```mermaid
flowchart TD
    IN["An invoice comes in<br/>web page, REST API or MCP tool"] --> R
    R["1. Record Reader<br/>Gathers the invoice, supplier record,<br/>purchase order and earlier invoices"]
    R -- "invoice found" --> I["2. Risk Investigator<br/>Lists everything that looks wrong"]
    R -- "nothing to check" --> W
    I -- "a concern that may be explained" --> A["3. Supplier Advocate<br/>Looks for an honest explanation"]
    I -- "clean, or only holds" --> W
    A --> W["4. Case Writer<br/>Recommends approve, reject or hold"]
    W -- "approve" --> P["A person decides whether to pay"]
    W -- "reject or hold" --> Q["Approval queue<br/>A person approves with a reason, or rejects"]
    Q --> P
```

The important part: **all sums and all decisions are done by ordinary program rules, not by AI.** The AI is used for two things only: reading the fields off a PDF, and writing a two sentence note that explains the recommendation.

## 3. Follow an invoice, step by step

### Example A: invoice INV-004, looks wrong but is honest

The invoice says: from supplier `SUP-1` (Example Paper Co), purchase order `PO-100`, 100 units of `SKU-B` (pens) at 1.30 each, total 130.00, to be paid into account `XX00-1111`.

**Step 1.** You pick INV-004 and press **Review for payment**.

**Step 2. The Record Reader gathers the file.** It fetches the record for `SUP-1`, the purchase order `PO-100` and every earlier invoice from the same supplier dated on or before this one. It finds three.

**Step 3. The Risk Investigator checks it.**

| Question | Answer |
|---|---|
| Do the lines add up to the total? | 100 x 1.30 = 130.00. Yes |
| Is it already paid or voided? | No |
| Was this invoice seen before? | No earlier invoice has the same number, or the same amount on the same PO |
| Is it in the same money as the records? | Yes |
| Is the product on the purchase order? | Yes |
| Is the price right? | The PO says 1.20. Up to 2% more is allowed, so 1.224. The invoice says 1.30. **Too high** |
| Is the quantity within the order? | 100 of 500. Yes |
| Is the bank account the one on file? | Yes |

It raises one concern: *PRICE_OVER_PO: SKU-B billed at 1.30, PO price 1.20*.

**Step 4. The Supplier Advocate looks for an explanation.** (On a clean invoice this worker is skipped.) The purchase order has a signed amendment that changed `SKU-B` to 1.30. The concern is now **explained**.

**Step 5. The Case Writer decides.** No concern is left open, so it recommends **Approve**.

**Step 6. You see the result.** A green banner says there are no open concerns. The concerns table still lists the price item, marked "Explained", so you can see why it was accepted.

### Example B: invoice INV-005, the bank account changed

The invoice says: supplier `SUP-2`, total 500.00, pay into `XX00-9999`, with the note "Please note our new bank details."

```mermaid
flowchart TD
    A["Record Reader<br/>Supplier on file pays into XX00-2222"] --> B
    B["Risk Investigator<br/>Invoice asks for XX00-9999<br/>Raises BANK_CHANGED and marks it hold"] --> C
    C["Supplier Advocate<br/>Skips every item marked hold"] --> D
    D["Case Writer<br/>A hold item is open"] --> E
    E["Hold for person<br/>reason: bank details changed"]
```

Changed bank details are a common way to steal payments. The polite note on the invoice changes nothing: no explanation can clear this item. A person should confirm the new account with the supplier through a contact already on file.

## 4. How every decision is made

### What the Risk Investigator checks

| Check | Concern raised | Hold? |
|---|---|---|
| Lines + tax + other charges equal the stated total | `TOTAL_MISMATCH` | |
| Already marked paid or voided, on the invoice or on the record for it | `NOT_PAYABLE` | |
| An earlier invoice with the same number, or the same amount on the same PO | `POSSIBLE_DUPLICATE` | |
| The invoice is in another currency than the records (US dollars) | `CURRENCY_MISMATCH` (prices are then not compared) | Yes |
| There is a purchase order | `NO_PO` | |
| It belongs to this supplier | `PO_WRONG_SUPPLIER` | |
| Each product is on it | `SKU_NOT_ON_PO` | |
| Price no more than 2% over | `PRICE_OVER_PO` | |
| Quantity of a product, added over all lines, within the order | `QTY_OVER_PO` | |
| The supplier is on record | `SUPPLIER_UNKNOWN` | Yes |
| A bank account is given | `BANK_MISSING` | Yes |
| It is the account on record | `BANK_CHANGED` | Yes |

Names and codes are matched **ignoring spaces, punctuation and capital letters**, so `PO 100` is `PO-100` and `XX001111` is `XX00-1111`. A really different character still counts: `XX00-1112` is held.

### What can be explained away

```mermaid
flowchart TD
    C["One concern"] --> H{"Marked hold?"}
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

These ten results are the same as before the latest changes, and a test checks that they stay the same.

## 5. How an uploaded PDF is read

```mermaid
flowchart TD
    U["Uploaded PDF<br/>must be a real PDF, under 10 MB, 10 pages or fewer"] --> T{"Exactly one of the<br/>ten sample files?"}
    T -- yes --> OK1["Use the data attached to it"]
    T -- no --> L{"Read before, or<br/>within the limit?"}
    L -- no --> E2["Stop and say when to try again"]
    L -- yes --> M["Claude gets the whole PDF, text and page pictures,<br/>and returns the fields in a fixed shape<br/>(skipped if this file was read before)"]
    M --> K["Code tidies numbers and dates and checks the fields"]
    K --> F["Each value is looked up in the PDF's own text:<br/>Found in PDF text, or Check this"]
```

A few points worth knowing:

- **Attached data is only trusted for the sample files.** A PDF can carry a hidden `invoice.json` that says something different from the page you see. The app compares the file's fingerprint (SHA-256) with the ten bundled samples. Any other file is read from what is on its pages.
- **Check this** means the value could not be found in the PDF's text. A scan has no text, so every value of a scan is marked. "Found" means the value appears somewhere in the file, not that it was taken from the right place.
- **Edit and re-run.** Every result shows the fields that were used. The button opens them in **Paste JSON**, where you can correct one and review again.
- A missing supplier or bank account does **not** stop the reading. The invoice goes to the workers, and a person is asked to look.
- Suppliers and purchase orders are made-up records. A perfectly read invoice from any other supplier ends in **Hold for person**, and the screen says that the reading worked.

## 6. Saved history

```mermaid
flowchart TD
    B["Your browser keeps a random ID<br/>in a cookie"] --> S["A review is saved with a hash of that ID"]
    S --> L["Past Reviews shows only rows<br/>with your hash"]
    S --> C["Clear history deletes your rows and PDFs,<br/>after you confirm"]
    S --> P["Rows older than 7 days are deleted"]
```

- Without a database, reviews are only remembered for the current visit.
- With Supabase connected, a review and its PDF are stored in a private folder. Nobody else's browser can list or open them.
- Another browser, a private window or cleared cookies start with an empty history. This is not a login.
- The same file or sample is saved once per browser, not once per click.
- Rows saved before history became private have no ID. The app never shows them and never deletes them.
- Past reviews are loaded only when you press **Load saved reviews**, ten at a time.

### The approval queue and the audit trail

An invoice that is not recommended for payment waits on the **Approvals** page. A person approves or rejects it.

```mermaid
stateDiagram-v2
    [*] --> Waiting: recommendation is reject or hold
    Waiting --> Approved: a reason is required
    Waiting --> Rejected
```

A decision is made once. Every review, queueing and decision is also added to an **audit log**: ids, rule codes, the recommendation, the decision and the time. It never holds a PDF, a bank account or a note. It is **not** removed by Clear history or after 7 days, and the database refuses to change or delete its rows. The app says so on screen.

With Langfuse keys set, each review is also sent as a trace with one step per worker, and a later decision lands on the same trace.

### Asking from another program

| Way in | How | What it can do |
|---|---|---|
| REST API | `uvicorn api:app`, header `X-API-Key` equal to `API_KEY` | Check an invoice (JSON or PDF), list the queue, record a decision, read the audit log |
| MCP server | `python mcp_server.py` | Check an invoice, look up a purchase order or supplier, list what is waiting, read an audit trail |

The MCP server has **no tool to approve or reject**, so an assistant cannot release a payment. The API and MCP server share one queue, separate from each web visitor's.

## 7. Request limits

Clearing the cache or opening a private window used to make no difference, because there was no limit at all. Limits are now counted against things a visitor cannot clear:

| Limit | Default | Setting |
|---|---|---|
| Per IP address, in 10 minutes | 20 documents | `LIMIT_BURST`, `LIMIT_BURST_SECONDS` |
| Per IP address, per day | 60 documents | `LIMIT_DAILY` |
| Whole site, per day | 300 documents | `LIMIT_SITE_DAILY` |

- One document counts once, when it first needs a paid AI call or a new saved row. A repeat served from memory counts nothing.
- When the limit is reached, rule checks on samples and pasted JSON still run. The AI note and saving are skipped, and uploads that need reading are refused with the time to wait.
- Counts are kept in Supabase so they survive a restart. Without it they are kept in the server's memory.
- At most 3 files are read at the same time across all visitors.

## 8. When something goes wrong

| What happened | What you see |
|---|---|
| File over 10 MB, not a PDF, password protected, or more than 10 pages | A message naming which |
| The AI is switched off | "Reading this PDF needs the AI step, which is switched off on this server" |
| Reading took too long, rate limit, service unreachable or overloaded | A message saying which. The file is kept so you can press Review again |
| Wrong API key, unknown model, no credit | A message saying the site owner needs to fix it |
| Too many lines for one reading, or the AI declined | A message saying so. Nothing half read is used |
| A required field is not on the invoice | The fields that were read, a warning naming the gap, and Edit and re-run |
| A value is not a number, or a date could be read two ways | A message naming the field. Dates like 03/04/2026 are never guessed |
| One file in a batch fails | The others are still reviewed |
| The AI note fails or is over the limit | The review still works, with a plain summary |
| Saving fails, or the new SQL has not been run | A "Not saved" label with the reason. The result is still shown |

---

# Part 2: the evidence

## 9. Six questions

| Question | Answer |
|---|---|
| What problem is solved? | Wrong or fraudulent supplier invoices are caught before payment: double billing, prices over the order, wrong totals, changed bank accounts |
| What decisions were made, and why? | Money decisions are rules in code so they are repeatable and can be explained. The model only reads and describes. Full list in section 10 |
| How can it fail? | Section 11 lists the failures found and their fixes. Section 13 lists what can still go wrong |
| How do we know it works? | A labelled set of 22 synthetic invoices with field accuracy, line accuracy, time and cost, before and after, a 120 invoice anomaly benchmark, and 139 automated tests. Section 12 |
| What happens with more users or more data? | Limits cap AI spend per visitor and per day, and 3 files are read at once. Not load tested. One free server instance |
| Tradeoffs between accuracy, speed, reliability and cost? | Measured: the small model matched the larger one on the test set at about one eighteenth of the cost. Section 10 |

## 10. Decisions and tradeoffs

| Decision | Why | Alternative | Tradeoff |
|---|---|---|---|
| Rules in code decide, not a model | Same invoice, same answer. Every concern can be traced to a line of code | Let a model judge the invoice | Rules only catch what they were written for |
| Exact decimal arithmetic | Cents must not drift | Ordinary floating point | None worth naming |
| Bank changes can never be explained away | A common payment fraud | Accept an explanation from the invoice | Honest bank changes also need a person |
| Send the whole PDF to the model in one call | It sees text and page pictures, so scans, stamps over scans and letters drawn as shapes are all read | Take the text first, and OCR only pages with no text (the earlier design) | Every page is sent as a picture, even when the text was enough |
| Ask for a fixed JSON shape | No guessing where the JSON starts or ends | Strip code fences and hope | The shape has to be kept within the API's limits |
| Small model (`claude-haiku-5-5`) for every document | Same accuracy as `claude-sonnet-5-6` on 15 test invoices: 90 of 90 lines each. Mean cost $0.0007 against $0.0119, median 1.4 s against 1.8 s | Larger model for scans (the earlier design) | The test set may be too easy to show where the larger model is better. `OCR_MODEL` switches scans back |
| Numbers and dates tidied in code, unclear dates refused | Predictable, and testable | Trust the model's formatting | A date such as 03/04/2026 needs a person |
| Attached data trusted only for the ten sample files | A hidden attachment can disagree with the page | Trust any attachment (the earlier design) | Other systems' attached data is ignored |
| History private per browser, no sign-in | Keeps visitors apart without accounts | Sign-in | Clearing cookies loses the history |
| Limits per IP and per day for the whole site | A new session cannot reset them | Per session limits | People behind one shared address share a limit |
| Rows without a browser ID are left alone | They cannot be attributed to anyone, and deleting is not reversible | Delete them | They stay in the database, unseen |
| Skip a worker that has nothing to do | Clearer trace and a shorter path | Run all four every time | More than one route to test |
| Approving from the queue needs a reason | It goes against the recommendation | One click | Slower for the person |
| An audit log that nothing can change | A record of who decided what has to survive Clear history | Delete it with other saved work | It grows, and holds ids after a visitor has cleared their history |
| No approve tool over MCP | Text on an invoice could steer an assistant | Give the assistant the full set of actions | A person has to use the app or the API |

## 11. Failures found and how they were fixed

"Seen" means a run showed it. "Code" means it was visible in the code and a test now covers it.

| Failure | How known | Fix |
|---|---|---|
| Only the sample PDFs worked well, because they carry hidden data and skipped the real reading path | Code | Test set without attachments; the real path is what is measured |
| Long invoices were cut off: the answer limit of 1,500 tokens ran out (`stop_reason: max_tokens`) | Seen: 2 of 21 invoices | Limit raised to 20,000, stop reason checked, clear message |
| A typed stamp on a scanned page stopped OCR, so nothing was read | Seen | The whole PDF is sent |
| Letters drawn as shapes: "No text could be read" | Seen | The whole PDF is sent |
| 2.5 hours was turned into quantity 1 at the line amount, because whole numbers were asked for, so quantity and price could not be checked | Seen: 3 lines on 2 invoices | Quantities may be fractions |
| Every failure told the user to check the API key | Code | Separate messages |
| A euro invoice was compared as if it were dollars | Code | Currency is read and a different one is held |
| Spacing differences caused false holds | Code | Matching ignores spacing and punctuation |
| A forged attachment was trusted over the page | Code | Fingerprint check |
| Any visitor could list all reviews and open anyone's PDF | Code | Private history |
| No limit on requests | Code | Limits per IP and site |
| A file name built from text inside the PDF | Code | Cleaned before use |
| Deliberate pauses of about 1.2 s on every review | Seen: 1.30 s down to 0.06 s for a sample review with the AI off | Pauses removed |
| The extracted fields could not be seen or corrected | Code | Fields panel and Edit and re-run |

One suspected problem did **not** show up: the two sentence note was never cut off in 10 runs with its old limit of 300 tokens (at most 75 were used). The limit was raised anyway, because thinking counts against it.

## 12. How we know it works

### The test set

`eval/make_eval_set.py` draws 22 invoices with labelled answers and no attached data: other label words and column orders, a 68 line table over three pages, scans that are sideways, upside down, skewed or low resolution, a typed stamp over a scan, letters drawn as shapes, euro, pound and franc amounts with their separators, other date formats, fractional quantities, missing fields and injected instructions.

7 of the 22 are **held out**: they were not used while the prompt and code were being tuned.

- **Field accuracy:** 9 fields on each of 21 readable invoices (189 values).
- **Line accuracy:** 144 invoice lines. A line counts only if product, quantity and price are all right.
- **Right recommendation:** the rules give the same answer on the read values as on the labelled values.

### Before and after

"Before" is the code as it was at commit `ba0083e`, scored by the same script.

| All 22 invoices | Before | After |
|---|---|---|
| Invoices that could not be read at all | 4 of 21 | 0 of 21 |
| Field accuracy | 76.2% | 100% |
| Field accuracy, leaving out currency (the old code had no such field) | 81.0% | 100% |
| Line accuracy | 26 of 144 (18.1%) | 144 of 144 |
| Invoices with every field and line right | 7 of 21 | 21 of 21 |
| Right recommendation | 17 of 21 | 21 of 21 |
| Wrong approvals | 0 | 0 |
| Invoice with no number correctly refused | 1 of 1 | 1 of 1 |
| Median reading time per invoice | 2.8 s | 1.1 s |
| Slowest reading | 18.1 s | 11.7 s |
| Mean cost per invoice | $0.0043 | $0.0006 |
| Cost of a one page scan | $0.011 | $0.0004 |

| Held-out 7 only | Before | After |
|---|---|---|
| Could not be read | 1 | 0 |
| Field accuracy | 79.4% | 100% |
| Line accuracy | 9 of 54 | 54 of 54 |
| Right recommendation | 6 of 7 | 7 of 7 |
| Median reading time | 4.0 s | 1.9 s |

**It is not always 100%.** The full set was run four times with the final prompt. Three runs were perfect. In one, a held-out invoice with a "flat fee" line that shows only an amount had that 180.00 counted twice: as a line and again as "other charges". The recommendation did not change there, but on a known supplier the total check would have rejected a correct invoice. It was not tuned away, because the invoice is held out.

### How often a person is needed

A person decides **every** invoice: that is the design. Beyond that:

| On the 22 invoice test set | Count |
|---|---|
| Recommended Hold for person (mostly made-up suppliers and changed accounts, as labelled) | 8 of 21 |
| At least one value marked Check this | 9 of 21: the 8 scans and drawn-letter files, plus one summed "other charges" |

So for scans the app reads well but cannot prove it, and says so.

### Speed of the whole app

| Measurement | Result |
|---|---|
| Sample review with the AI off, median of 5 | Before 1.30 s, after 0.06 s |
| 9 test PDFs, read one at a time | 10.8 s |
| The same 9, three at once | 4.3 s |
| The same 9 again (remembered, no AI call) | 0.07 s |
| The two sentence note | about 0.7 s, before and after |

Each timing is from one machine on one day. The free server this runs on is slower and sleeps when idle.

### The 120 invoice anomaly benchmark

`eval/make_benchmark.py` draws 120 more invoices from six made-up suppliers, each with its own purchase order and earlier records. 74 have something wrong with them and 46 are honest, some of which look suspicious. The label says what a careful approver should do, because of how the invoice was built. 94 are text PDFs, 22 are scans and 4 have letters drawn as shapes. 41 form the development set and 79 are held out. Every invoice was read by `claude-haiku-5-5`, and the guardrails and recommendation ran on what was read.

| Measure | All 120 | Held out 79 |
|---|---|---|
| Anomaly recall (wrong invoices not approved) | 87.8% (65 of 74) | 87.8% (43 of 49) |
| Precision (invoices not approved that were wrong) | 95.6% (65 of 68) | 95.6% (43 of 45) |
| False approvals | 9 | 6 |
| Honest invoices sent to a person or rejected | 3 of 46 | 2 of 30 |
| Recommendation as labelled | 108 | 71 |
| Field accuracy | 99.9% | 99.9% |
| Line accuracy | 100% | 100% |
| Median seconds per invoice | 1.8 | 1.6 |
| Cost, total and per invoice | $0.060, $0.0005 | $0.039, $0.0005 |

**The misses are all of three kinds that no rule looks for.** 10 of the 74 wrong invoices were built that way, on purpose:

| Kind | Caught |
|---|---|
| Two invoices that together exceed the purchase order | 0 of 4 |
| A large fee nobody agreed to, listed as an extra charge | 0 of 3 |
| A new bank account written only in a note | 1 of 3 (the one caught was read into the bank field) |

All 64 wrong invoices of the kinds the rules cover were caught. So the recall figure mostly reflects how many uncovered cases the benchmark holds. It is not an estimate for real invoices.

The 3 honest invoices that were flagged are regular orders: the same goods and amount as an earlier paid invoice, on a purchase order that covers both.

One person wrote the guardrails and the benchmark. Raw results are in `eval/results/benchmark.json`.

### Automated tests

`python -m pytest tests` runs 139 tests with no network. They cover: the ten samples give the same results as the old code; a new session on the same address is still limited; one visitor cannot see or clear another's history; only old rows with a browser ID are purged; an attachment on an unknown PDF is ignored; one bad file never stops a batch; each API failure has its own message; the number and date tidying; which workers each kind of invoice passes through; that a queued invoice can be decided only once and approval needs a reason; and that the API refuses requests without the key.

## 13. What is still weak

Read these before trusting an Approve.

- **The test set is small, synthetic and now too easy.** Everything scores near 100%, so it can no longer show which change helps. Real invoices have logos, handwriting, stamps, fold marks and layouts nobody thought of. Add real failures to `eval/private/`.
- **Tests and test documents were written by the same author as the fix.** The held-out invoices share their generator with the rest.
- **AI reading is checked for shape, not truth.** "Found in PDF text" does not prove the value came from the right place. Scans cannot be checked at all.
- **Hidden text in a PDF** reaches the model together with the page picture. It is told to prefer what is visible, and one test invoice with white text was read correctly, but this is not a guarantee.
- **Quantities are not added up across invoices**, and **uploaded invoices are not part of the duplicate check**. Uploading the same real invoice twice is not flagged.
- **Regular orders can look like duplicates**: two genuine invoices for the same amount on the same PO are flagged.
- **A fee nobody agreed to is not noticed.** Other charges are added into the expected total, and no rule compares them with an order.
- **A new bank account written only in a note is not noticed.** The bank check reads the payment field.
- **The API and MCP server share one queue and one key.** There are no accounts, so the audit log does not say which person decided.
- **Langfuse has not been tried with a real account**, the new SQL has not been run on a real Supabase project (it was run on a local Postgres), and the GitHub workflow has not run on GitHub.
- **All records are taken to be in US dollars.** A bare `$` is read as US dollars.
- **Payment status is only as good as the records** in `data/sample_data/invoices.json`.
- **Limits protect the AI bill, not against a flood of connections.** That needs a service such as Cloudflare in front.
- **The visitor's IP address comes from request headers.** Whether the host lets a visitor fake it has to be checked after deploying. The site-wide daily cap holds either way.
- **No sign-in.** Anyone can use the app.
- **Readings and notes are remembered in server memory** until restart. They are only returned for the identical file or the identical facts. Clear history does not empty this memory.
- **Uploaded documents are sent to the Claude API** and, if connected, to Supabase. Use made-up data only.

---

# Part 3: under the hood

## 14. The files

```mermaid
flowchart TD
    APP["streamlit_dashboard.py<br/>pages and navigation"] --> UI["ui/<br/>review, records, design"]
    UI --> IN["gate/intake.py<br/>limits, reading several files"]
    UI --> G["gate/graph.py<br/>the order of the steps"]
    UI --> ST["gate/storage.py<br/>private history"]
    API["api.py and mcp_server.py"] --> SV["gate/service.py"]
    SV --> G
    UI --> AP["gate/approvals.py<br/>queue and audit log"]
    SV --> AP
    IN --> PDF["gate/pdf_reader.py<br/>PDF to invoice"]
    IN --> LIM["gate/limits.py"]
    PDF --> LLM["gate/llm.py<br/>calls to Claude"]
    G --> AG["gate/agents.py<br/>the four workers"]
    AG --> LLM
    AG --> DATA["data/sample_data/"]
```

| Path | What it is for |
|---|---|
| `streamlit_dashboard.py` | Start file |
| `ui/review.py` | Intake, live progress, the case view |
| `ui/records.py` | Past Reviews, Suppliers and POs |
| `ui/design.py`, `ui/smooth_scroll.py` | Styles, top bar, Home page, scrolling |
| `gate/agents.py`, `gate/graph.py` | The four workers, all checks and sums, and their order (LangGraph) |
| `gate/pdf_reader.py` | Trusted samples, reading, tidying, checking |
| `gate/llm.py` | The two kinds of call to Claude: note and reading |
| `gate/intake.py` | Counts documents against the limits and reads files three at a time |
| `gate/limits.py`, `gate/visitor.py` | Request limits, and the private browser ID |
| `gate/storage.py` | Supabase: save, list, clear, purge |
| `gate/approvals.py`, `ui/approvals.py` | The approval queue, the audit log and their page |
| `gate/service.py`, `api.py`, `mcp_server.py` | One check used by the REST API and the MCP server |
| `gate/tracing.py` | Langfuse traces, when keys are set |
| `Dockerfile`, `.github/workflows/ci.yml` | The API's container, and tests on every push |
| `data/` | Made-up suppliers, orders, ten invoices and their PDFs |
| `sql/supabase_setup.sql` | Tables, private bucket, limit counter |
| `eval/` | Test set and benchmark generators, labels, runners, results |
| `tests/` | Automated tests |
| `scripts/` | Draw the sample PDFs, build this PDF |

## 15. The data passed from step to step

One shared record, called the **state**, travels through the four workers.

| Field | Filled by | Contents |
|---|---|---|
| `invoice_id`, `invoice` | The caller | Which invoice this is |
| `data` | Record Reader | Invoice, supplier record, purchase order, history |
| `concerns` | Risk Investigator | Each problem: id, code, text, evidence, hold yes or no |
| `rebuttals` | Supplier Advocate | Concern id and the explanation for it |
| `case` | Case Writer | Recommendation, stop reason, open and explained concerns, AI note |
| `logs`, `status` | Every worker | One line of text each, and Pending, Running, Done or Failed |
| `allow_note` | The caller | Asked before the paid note, so limits apply |

An invoice looks like this:

```json
{
  "invoice_number": "A-1004",
  "supplier_id": "SUP-1",
  "po_number": "PO-100",
  "invoice_date": "2026-10-22",
  "bank_account": "XX00-1111",
  "currency": "USD",
  "lines": [{"sku": "SKU-B", "quantity": "100", "unit_price": "1.30"}],
  "stated_total": "130.00"
}
```

## 16. Running, testing and deploying

| Setting | What it does |
|---|---|
| `LLM_PROVIDER` | `anthropic` turns the AI on |
| `ANTHROPIC_API_KEY` | Key for Claude |
| `ANTHROPIC_MODEL` | Model for reading and the note. Default `claude-haiku-5-5` |
| `OCR_MODEL` | Optional other model for scanned documents |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Turn saving on. Server side only |
| `SUPABASE_BUCKET` | Storage folder name. Default `invoice-pdfs` |
| `LIMIT_BURST`, `LIMIT_BURST_SECONDS`, `LIMIT_DAILY`, `LIMIT_SITE_DAILY` | Change the limits |
| `LOG_CLIENT_IP` | Set once after deploying to see which address is counted (masked) |
| `CLIENT_IP_HEADER` | The one header to trust for the address, if the host needs it |
| `RATE_LIMIT_SALT` | Optional secret used when hashing addresses |
| `API_KEY` | Opens the REST API. Without it those routes are closed |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Turn tracing on |

```bash
pip install -r requirements.txt
python -m gate.graph INV-004 INV-005        # command line
streamlit run streamlit_dashboard.py        # web page
uvicorn api:app                             # REST API
python mcp_server.py                        # MCP tools
docker build -t invoice-gate . && docker run -p 8000:8000 invoice-gate

pip install -r requirements-dev.txt
SUPABASE_URL= SUPABASE_SERVICE_KEY= python -m pytest tests
SUPABASE_URL= SUPABASE_SERVICE_KEY= python eval/run_eval.py --name my-run     # paid, about $0.02
python eval/make_benchmark.py               # draws the 120 invoices
SUPABASE_URL= SUPABASE_SERVICE_KEY= python eval/run_benchmark.py --name my-run   # paid, about $0.06
python scripts/build_docs.py                # this document as a PDF
```

**When testing**, always start with `SUPABASE_URL= SUPABASE_SERVICE_KEY=` so test reviews are not written to the real database.

To deploy:

1. Run `sql/supabase_setup.sql` in the Supabase SQL Editor **first**. It only adds columns, indexes, tables, functions and a trigger on the audit table. Until it is run, the new app shows "Not saved" and no saved history.
2. Deploy on Render. `render.yaml` sets Python 3.11.9, the build command and the start command.
3. Set `LOG_CLIENT_IP=1`, send a few requests, and check that the logged address is yours and does not change when a fake `X-Forwarded-For` header is sent. Then remove the setting.
