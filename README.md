# Invoice Payment Gate

Four agents review a supplier invoice before payment. A person decides.

1. **Record Reader**: loads the invoice, supplier, purchase order and earlier invoices.
2. **Risk Investigator**: looks for double billing, wrong prices and changed bank details.
3. **Supplier Advocate**: looks for an honest explanation (voided earlier invoice, signed PO amendment). It can never explain away changed bank details.
4. **Case Writer**: recommends `approve`, `reject` or `hold_for_person`.

## LLM

`llm.py` reads `LLM_PROVIDER`, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` from `.env` and adds a short AI note to the final case. If the key is missing or the call fails, the app still works without the note.

## Run

```bash
pip install -r requirements.txt
python invoice_gate.py INV-001 INV-002
streamlit run streamlit_dashboard.py
```

Files: `agents.py` (agents), `invoice_gate.py` (graph), `streamlit_dashboard.py` (UI), `sample_data/` (made-up data).

## Deploy on Render

1. Push this folder to its own GitHub repo.
2. In Render: New > Blueprint, pick the repo. It reads `render.yaml`.
3. Render asks for `ANTHROPIC_API_KEY` (marked secret in `render.yaml`). Paste it there. `.env` is git-ignored and is not uploaded.
