# Invoice Payment Gate: rehearsal script (about 3 minutes)

Slides in `invoice-payment-gate.pptx` follow this script in order.

## Slide 1: Title (15 sec)
"Hi everyone. This is Invoice Payment Gate. Reviews supplier invoices before anyone pays them. It is a team of four AI agents, and a person always makes the final decision."

## Slide 2: The problem (30 sec)
"Companies pay supplier invoices all day. Mistakes and fraud look alike: double billing, prices above the purchase order, a wrong total, or a changed bank account. We want to flag real risk without blocking honest invoices."

## Slide 3: How it works (60 sec)
"The system has four agents. Each has one job and passes shared state to the next through a LangGraph pipeline."
1. "The Record Reader. Loads the invoice, supplier, purchase order and earlier invoices."
2. "The Risk Investigator. Raises concerns. Plain code does all the math."
3. "The Supplier Advocate. Looks for honest explanations: a voided invoice, a signed PO amendment."
4. "The Case Writer. Recommends approve, reject or hold."
"Plain code does the math and the rule checks, so a model never decides whether a rule is broken. An LLM only adds a short plain-language note at the end."

## Slide 4: Sample run (45 sec)
"Invoice INV-002 repeats an earlier invoice number, so it is rejected as a possible duplicate. INV-004 is above the PO price, but a signed amendment explains it, so it is approved. INV-005 has a changed bank account. Nobody can explain that away, so it is held for a person."

## Slide 5: The human decision (15 sec)
"Changed bank details always go to a person. The system never pays by itself. The system only recommends."

## Slide 6: What's next (15 sec)
"Next we can add: database instead of json files, signed one-time approval tokens, tests and accuracy checks. Thank you. Any questions?"

## Likely questions
- **Why have an advocate agent?** It stops honest invoices being rejected. If a voided invoice or a signed amendment explains a concern, it clears it.
- **Can anything override the bank-change hold?** No. The advocate can never explain it away.
- **Does it pay invoices?** No. It only recommends. A person approves payment.

## Live demo
```bash
cd ~/Downloads/invoice-payment-gate
python invoice_gate.py INV-002 INV-004 INV-005
streamlit run streamlit_dashboard.py
```
