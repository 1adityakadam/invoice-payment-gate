# Invoice Payment Gate

Live @ https://invoice-payment-gate.onrender.com/

<img width="2904" height="1632" alt="image" src="https://github.com/user-attachments/assets/87a91d04-db78-486e-803b-76a954110157" />
<img width="2102" height="1468" alt="image" src="https://github.com/user-attachments/assets/e5ab8beb-c115-499d-b868-edb8c9e0569f" />
<img width="2080" height="1226" alt="image" src="https://github.com/user-attachments/assets/e04c8957-398c-4882-b4c0-546d2d4e2e59" />
<img width="2106" height="862" alt="image" src="https://github.com/user-attachments/assets/d32c79b4-b247-4f4c-b1c0-425ea9109924" />




Four agents review a supplier invoice before payment. A person decides.

1. **Record Reader**: loads the invoice, supplier, purchase order and earlier invoices.
2. **Risk Investigator**: looks for double billing, wrong prices and changed bank details.
3. **Supplier Advocate**: looks for an honest explanation (voided earlier invoice, signed PO amendment). It can never explain away changed bank details.
4. **Case Writer**: recommends `approve`, `reject` or `hold_for_person`.

## LLM

`llm.py` reads `LLM_PROVIDER`, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` from `.env` and adds a short AI note to the final case. If the key is missing or the call fails, the app still works without the note.

## Uploading supplier invoices and saving to Supabase

The first intake mode reads supplier invoices from text or scanned PDFs, one or many at a time. PDFs from `make_invoice_pdfs.py` carry their data inside and are read exactly; any other PDF is read by Claude and the result is validated by code. Scanned PDFs work too: each page without a text layer is first read with OCR (Claude vision, using the same API key; the model is `claude-sonnet-5-6` unless `OCR_MODEL` says otherwise, because smaller models misread low resolution forms). If a required field is not on the document, the app does not guess. A missing supplier or bank account puts the invoice on hold for a person; if the number, date, lines or total are missing, the app lists them and shows the text it read. Printed tax and other charges are included in the total check. The other modes are a sample invoice (with a tiny preview and a download button) and pasted or uploaded JSON.

To save uploads and keep past reviews:

1. Create a free project at supabase.com (or reuse the one from another app).
2. SQL Editor: paste and run `supabase_setup.sql` (makes a private `invoice-pdfs` bucket and a `invoice_reviews` table).
3. Project Settings > API Keys: copy the Project URL and the secret key into `.env` (or Render's environment variables) as `SUPABASE_URL` and `SUPABASE_SERVICE_KEY`.

Without these the app works the same but saves nothing. Past reviews load only when you ask, and a stored PDF is fetched only when you click View PDF on it. The service key stays on the server and the bucket is private. Use made-up data only.

## Run

```bash
pip install -r requirements.txt
python invoice_gate.py INV-001 INV-002
streamlit run streamlit_dashboard.py
```

Files: `agents.py` (agents), `invoice_gate.py` (graph), `streamlit_dashboard.py` (UI), `design.py` (styles, top nav and home page), `smooth_scroll.py` (scrolling), `sample_data/` (made-up data).

## Deploy on Render

1. Push this folder to its own GitHub repo.
2. In Render: New > Blueprint, pick the repo. It reads `render.yaml`.
3. Render asks for `ANTHROPIC_API_KEY` (marked secret in `render.yaml`). Paste it there. `.env` is git-ignored and is not uploaded.
