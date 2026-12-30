# Invoice Payment Gate

Live @ https://invoice-payment-gate.onrender.com/

<img width="1155" height="885" alt="Screenshot 2026-12-26 at 3 48 37 AM" src="https://github.com/user-attachments/assets/10098f6c-5c70-4f09-958f-211838793f24" />
<img width="1157" height="916" alt="Screenshot 2026-12-26 at 3 48 49 AM" src="https://github.com/user-attachments/assets/51877261-1a49-4289-916f-b6496b72cd72" />
<img width="1116" height="936" alt="Screenshot 2026-12-26 at 3 49 12 AM" src="https://github.com/user-attachments/assets/b6b583ea-783a-4d00-b4d1-9f979c9dbf0c" />




Agents review a supplier invoice before payment. A person decides.

1. **Record Reader**: loads the invoice, supplier, purchase order and earlier invoices.
2. **Risk Investigator**: looks for double billing, wrong prices and changed bank details.
3. **Supplier Advocate**: looks for an honest explanation (voided earlier invoice, signed PO amendment). It can never explain away changed bank details.
4. **Case Writer**: recommends `approve`, `reject` or `hold_for_person`.

Plain code routes between them: a clean invoice goes straight to the Case Writer.

## Approvals, API, MCP and tracing

- **Approvals page**: rejected and held invoices wait for a person. Approving needs a reason. Reviews and decisions go to an append-only audit log that Clear history does not remove.
- **REST API**: `uvicorn api:app`, header `X-API-Key` equal to `API_KEY`. Routes: `/v1/reviews`, `/v1/reviews/pdf`, `/v1/approvals`, `/v1/audit`. `/health` needs no key.
- **MCP server**: `python mcp_server.py` (stdio). It can check and look up, and cannot approve or reject.
- **Docker**: `docker build -t invoice-gate . && docker run -p 8000:8000 -e API_KEY=choose-one invoice-gate`
- **Langfuse**: set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` to trace each review and decision.

## LLM

`gate/llm.py` reads `LLM_PROVIDER`, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` from `.env`. Claude does two things: it reads the fields off an uploaded PDF, and it adds a short note to the final case. Every decision is plain code. Without a key the samples and pasted JSON still work, only without the note; other PDFs cannot be read.

## Uploading supplier invoices

The first intake mode reads supplier invoices from text or scanned PDFs, up to 10 at a time, 10 MB and 10 pages each. Claude gets the whole PDF (text and page pictures) and returns the fields in a fixed shape; code tidies and checks them, and marks values that are not in the PDF's text with "Check this". Every result has an "Edit and re-run" button. The ten sample PDFs carry their data inside and are read exactly; an attachment on any other PDF is ignored. If a required field is not on the document, the app does not guess. A missing supplier or bank account, or a currency other than US dollars, puts the invoice on hold for a person. The other modes are a sample invoice (with a tiny preview and a download button) and pasted or uploaded JSON.

## Limits and history

Requests are limited per IP address (20 documents per 10 minutes, 60 per day) and for the whole site (300 per day), so clearing the cache or using a private window does not reset them. See `.env.example` to change the numbers.

Saved history is private to each browser, is deleted after 7 days, and can be removed at once with **Clear history**.

To save uploads and keep past reviews:

1. Create a free project at supabase.com (or reuse the one from another app).
2. SQL Editor: paste and run `sql/supabase_setup.sql` (private `invoice-pdfs` bucket, `invoice_reviews`, `invoice_queue` and `invoice_audit_events` tables, request counter). Safe to run again. Run it **before** deploying a new version.
3. Project Settings > API Keys: copy the Project URL and the secret key into `.env` (or Render's environment variables) as `SUPABASE_URL` and `SUPABASE_SERVICE_KEY`.

Without these the app works the same but saves nothing. Past reviews load only when you ask, and a stored PDF is fetched only when you click View PDF on it. The service key stays on the server and the bucket is private. Use made-up data only.

## Run

```bash
pip install -r requirements.txt
python -m gate.graph INV-001 INV-002
streamlit run streamlit_dashboard.py
```

## Test and measure

```bash
pip install -r requirements-dev.txt
SUPABASE_URL= SUPABASE_SERVICE_KEY= python -m pytest tests
SUPABASE_URL= SUPABASE_SERVICE_KEY= python eval/run_eval.py --name my-run   # paid model calls, about $0.02
python eval/make_benchmark.py                                               # draws the 120 invoices
SUPABASE_URL= SUPABASE_SERVICE_KEY= python eval/run_benchmark.py --name my-run   # paid, about $0.06
python scripts/build_docs.py                                                # docs/DOCUMENTATION.pdf
```

On a synthetic benchmark of 120 invoices (74 wrong), the guardrails caught 88% of the wrong ones with 96% precision. All 9 misses were of kinds no rule covers, 10 of which were put in on purpose.

How it works, the decisions behind it, the measured results and the limits: [`docs/DOCUMENTATION.md`](docs/DOCUMENTATION.md).

## Folders

`gate/` (reading, rules, limits, storage), `ui/` (pages and styles), `data/` (made-up records and sample PDFs), `sql/`, `eval/` (test set and results), `tests/`, `scripts/`, `docs/`.

## Deploy on Render

1. Push this folder to its own GitHub repo.
2. In Render: New > Blueprint, pick the repo. It reads `render.yaml`.
3. Render asks for `ANTHROPIC_API_KEY` (marked secret in `render.yaml`). Paste it there. `.env` is git-ignored and is not uploaded.
