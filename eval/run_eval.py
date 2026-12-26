"""Reads every labelled invoice in eval/set/ with the app's own reading code and scores the answers.

Usage:  SUPABASE_URL= SUPABASE_SERVICE_KEY= python eval/run_eval.py --name after
        --code DIR      score another copy of the app (used for the "before" numbers, from the original commit)
        --model NAME    reading model, overriding ANTHROPIC_MODEL
        --split dev     only the development set (use this while tuning; "holdout" is for the final number)
        --only d01,d05  only these documents
        --cap 1.00      stop before total spend in --ledger passes this many dollars

This makes real, paid model calls. Each result records seconds, tokens, cost and stop_reason per call.
Private documents you add in eval/private/ (git-ignored), with their labels in eval/private/labels.json,
are scored the same way with --set eval/private.
"""
import argparse
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
PRICES = {"claude-haiku": (0.10, 0.50), "claude-sonnet": (2.0, 10.0)}   # dollars per million tokens, in and out
FIELDS = ("invoice_number", "invoice_date", "supplier_name", "po_number", "bank_account", "currency",
          "stated_total", "tax", "other_charges")
MONEY = ("stated_total", "tax", "other_charges")
CALLS = []          # one entry per model call
FALLBACK_PRICE = (2.0, 10.0)


def price(model, tokens_in, tokens_out):
    rate = next((v for k, v in PRICES.items() if model.startswith(k)), FALLBACK_PRICE)
    return (tokens_in * rate[0] + tokens_out * rate[1]) / 1_000_000


def watch_model_calls():
    """Records every call to the model, whatever code makes it."""
    from anthropic.resources.messages import Messages
    real = Messages.create

    def create(self, *args, **kwargs):
        start = time.perf_counter()
        entry = {"model": kwargs.get("model", "?"), "max_tokens": kwargs.get("max_tokens")}
        CALLS.append(entry)
        try:
            response = real(self, *args, **kwargs)
        except Exception as error:
            entry.update(error=type(error).__name__, detail=str(error)[:200], seconds=time.perf_counter() - start)
            raise
        usage = response.usage
        tokens_in = usage.input_tokens + (usage.cache_read_input_tokens or 0) + (usage.cache_creation_input_tokens or 0)
        entry.update(stop_reason=response.stop_reason, input_tokens=tokens_in, output_tokens=usage.output_tokens,
                     seconds=round(time.perf_counter() - start, 2),
                     cost=price(entry["model"], tokens_in, usage.output_tokens),
                     text_chars=sum(len(b.text) for b in response.content if b.type == "text"))
        return response

    Messages.create = create


def words(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def tight(value):
    return re.sub(r"[^0-9a-z]", "", words(value))


def number(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def same_field(name, want, got):
    blank = got in (None, "")
    if name in MONEY:
        if want is None:
            return blank or number(got) == 0
        return not blank and number(got) == number(want)
    if name == "currency" and want is None:
        return blank or str(got).upper() == "USD"       # no symbol on the page: USD is the app's default
    if want is None:
        return blank
    if blank:
        return False
    if name == "supplier_name":
        return tight(str(got).replace("(made up)", "")) == tight(want)
    if name in ("po_number", "bank_account"):
        return tight(got) == tight(want)
    return words(got) == words(want)


def same_line(want, got):
    if number(got.get("quantity")) != number(want["quantity"]) or number(got.get("unit_price")) != number(want["unit_price"]):
        return False
    if want["sku"]:
        return tight(got.get("sku")) == tight(want["sku"])
    return words(got.get("description")) == words(want["description"])


def matched_lines(want, got):
    left, found = list(got), 0
    for line in want:
        for i, other in enumerate(left):
            if same_line(line, other):
                found += 1
                del left[i]
                break
    return found


def truth_record(label):
    """The invoice as the agents would receive it from a perfect reading."""
    fields = label["fields"]
    record = {k: v for k, v in fields.items() if v is not None}
    record.update(invoice_id=fields["invoice_number"], bank_account=fields["bank_account"] or "",
                  po_number=fields["po_number"], supplier_id="", notes="", status="received",
                  lines=[{**x, "sku": x["sku"] or x["description"]} for x in label["lines"]])
    return record


class App:
    """The reading code and the rules of one copy of the app, old layout or new."""

    def __init__(self, root):
        sys.path.insert(0, str(root))
        if (root / "gate").is_dir():
            from gate import graph, pdf_reader
        else:
            import invoice_gate as graph
            import pdf_reader
        self.graph, self.reader = graph, pdf_reader

    def read(self, data):
        """(invoice or None, method, error message or None, names of fields to check or None)."""
        if hasattr(self.reader, "read_pdf"):
            result = self.reader.read_pdf(data)
            return result.record, result.method, result.error, result.to_check()
        record, method, error = self.reader.extract_record(data)
        return record, method, (str(error) if error else None), None

    def recommend(self, record):
        saved, os.environ["LLM_PROVIDER"] = os.environ.get("LLM_PROVIDER", ""), "none"   # no paid note here
        try:
            state = self.graph.review_invoice(record["invoice_id"], dict(record))
            return state["case"]["recommendation"]
        finally:
            os.environ["LLM_PROVIDER"] = saved


def score(app, label, data):
    CALLS.clear()
    start = time.perf_counter()
    record, method, error, to_check = app.read(data)
    seconds = time.perf_counter() - start
    calls = [dict(c) for c in CALLS]
    row = {"id": label["file"][:-4], "split": label["split"], "category": label["category"], "expect": label["expect"],
           "seconds": round(seconds, 2), "cost": round(sum(c.get("cost", 0) for c in calls), 6), "calls": calls,
           "method": method, "read": record is not None, "message": error}
    if label["expect"] == "unreviewable":
        row["correctly_refused"] = record is None and bool(error) and "invoice_number" in error
        return row
    got = record or {}
    row["wrong_fields"] = {k: {"want": label["fields"][k], "got": got.get(k)} for k in FIELDS
                           if record is None or not same_field(k, label["fields"][k], got.get(k))}
    row["fields_right"] = len(FIELDS) - len(row["wrong_fields"])
    row["lines_total"] = len(label["lines"])
    row["lines_right"] = matched_lines(label["lines"], got.get("lines", [])) if record else 0
    row["lines_extra"] = max(len(got.get("lines", [])) - row["lines_right"], 0)
    row["exact"] = bool(record) and not row["wrong_fields"] and row["lines_right"] == row["lines_total"] and not row["lines_extra"]
    row["to_check"] = to_check
    row["expected_recommendation"] = app.recommend(truth_record(label))
    row["recommendation"] = app.recommend(record) if record else None
    return row


def summary(rows):
    scored = [r for r in rows if r["expect"] == "read"]
    refused = [r for r in rows if r["expect"] == "unreviewable"]
    if not scored:
        return {}
    fields = len(scored) * len(FIELDS)
    lines = sum(r["lines_total"] for r in scored)
    currency_wrong = sum("currency" in r["wrong_fields"] for r in scored)
    out = {
        "documents": len(rows), "readable_documents": len(scored),
        "could_not_read": sum(not r["read"] for r in scored),
        "field_accuracy": round(sum(r["fields_right"] for r in scored) / fields, 4),
        "field_accuracy_without_currency": round(
            (sum(r["fields_right"] for r in scored) - (len(scored) - currency_wrong)) / (fields - len(scored)), 4),
        "line_accuracy": round(sum(r["lines_right"] for r in scored) / lines, 4),
        "lines_right": sum(r["lines_right"] for r in scored), "lines_total": lines,
        "exact_documents": sum(r["exact"] for r in scored),
        "right_recommendation": sum(r["recommendation"] == r["expected_recommendation"] for r in scored),
        "wrong_approvals": sum(r["recommendation"] == "approve" != r["expected_recommendation"] for r in scored),
        "correctly_refused": f"{sum(r['correctly_refused'] for r in refused)}/{len(refused)}",
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 2),
        "mean_seconds": round(statistics.mean(r["seconds"] for r in rows), 2),
        "max_seconds": round(max(r["seconds"] for r in rows), 2),
        "mean_cost": round(statistics.mean(r["cost"] for r in rows), 6),
        "total_cost": round(sum(r["cost"] for r in rows), 5),
    }
    if any(r.get("to_check") is not None for r in scored):
        out["documents_with_a_field_to_check"] = sum(bool(r["to_check"]) or not r["read"] for r in scored)
    return out


def spent(ledger):
    return json.loads(ledger.read_text())["spent"] if ledger and ledger.exists() else 0.0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True)
    parser.add_argument("--code", default=str(REPO))
    parser.add_argument("--model")
    parser.add_argument("--set", default=str(HERE))
    parser.add_argument("--split", choices=["dev", "holdout"])
    parser.add_argument("--only")
    parser.add_argument("--ledger", help="a small file that adds up spend across runs")
    parser.add_argument("--cap", type=float, default=1.0)
    args = parser.parse_args()

    os.environ.setdefault("SUPABASE_URL", "")
    os.environ.setdefault("SUPABASE_SERVICE_KEY", "")
    if os.environ["SUPABASE_URL"] or os.environ["SUPABASE_SERVICE_KEY"]:
        sys.exit("Start this with SUPABASE_URL= SUPABASE_SERVICE_KEY= so nothing reaches the real database.")
    os.environ["LLM_PROVIDER"] = "anthropic"
    if args.model:
        os.environ["ANTHROPIC_MODEL"] = os.environ["OCR_MODEL"] = args.model
    from dotenv import load_dotenv
    load_dotenv(REPO / ".env")          # the key only; values already set here are kept
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set.")

    watch_model_calls()
    app = App(Path(args.code).resolve())
    folder = Path(args.set).resolve()
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    pdfs = folder / "set" if (folder / "set").is_dir() else folder
    only = set(args.only.split(",")) if args.only else None
    ledger = Path(args.ledger) if args.ledger else None

    rows = []
    for label in labels:
        doc_id = label["file"][:-4]
        if (args.split and label["split"] != args.split) or (only and doc_id not in only):
            continue
        if ledger and spent(ledger) >= args.cap:
            print("Spend cap reached, stopping.")
            break
        row = score(app, label, (pdfs / label["file"]).read_bytes())
        rows.append(row)
        if ledger:
            ledger.write_text(json.dumps({"spent": spent(ledger) + row["cost"]}))
        stops = ",".join(str(c.get("stop_reason") or c.get("error")) for c in row["calls"])
        result = ("refused" if row["expect"] == "unreviewable" and row["correctly_refused"] else
                  f"fields {row.get('fields_right', '-')}/{len(FIELDS)} lines {row.get('lines_right', '-')}/{row.get('lines_total', '-')}")
        print(f"{doc_id} {row['seconds']:6.1f}s ${row['cost']:.4f} [{stops}] {result}"
              + ("" if row["read"] else f"  | {row['message']}"), flush=True)

    result = {"name": args.name, "when": datetime.now().isoformat(timespec="seconds"),
              "model": os.getenv("ANTHROPIC_MODEL") or "claude-haiku-5-5",
              "all": summary(rows), "dev": summary([r for r in rows if r["split"] == "dev"]),
              "holdout": summary([r for r in rows if r["split"] == "holdout"]), "documents": rows}
    out = HERE / "results" / f"{args.name}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("all", "dev", "holdout")}, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
