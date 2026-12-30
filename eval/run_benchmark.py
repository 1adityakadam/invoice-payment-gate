"""Measures the 120 invoice benchmark from make_benchmark.py: reading, guardrails and recommendation.

Usage: SUPABASE_URL= SUPABASE_SERVICE_KEY= python eval/run_benchmark.py --name benchmark
This makes real, paid model calls. Nothing is written to Supabase or Langfuse.

  --max-spend 2    stop before total spend passes this many dollars
  --limit 10       a sample of this many, spread over the set
"""
import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))
import run_eval   # noqa: E402

APPROVE = "approve"


def summarise(rows):
    if not rows:
        return {}
    flagged = [r for r in rows if r["recommendation"] != APPROVE]
    bad = [r for r in rows if r["expected"] != APPROVE]
    caught = [r for r in bad if r["recommendation"] != APPROVE]
    seconds = sorted(r["seconds"] for r in rows)
    ratio = lambda a, b: round(a / b, 4) if b else None
    return {
        "invoices": len(rows), "could_not_read": sum(not r["read"] for r in rows),
        "field_accuracy": ratio(sum(r["fields_right"] for r in rows), len(rows) * len(run_eval.FIELDS)),
        "line_accuracy": ratio(sum(r["lines_right"] for r in rows), sum(r["lines_total"] for r in rows)),
        "right_recommendation": sum(r["recommendation"] == r["expected"] for r in rows),
        "anomalies": len(bad), "flagged": len(flagged), "anomalies_flagged": len(caught),
        "anomaly_recall": ratio(len(caught), len(bad)), "precision": ratio(len(caught), len(flagged)),
        "false_approvals": len(bad) - len(caught), "clean_invoices_flagged": len(flagged) - len(caught),
        "seconds_median": round(statistics.median(seconds), 2), "seconds_mean": round(statistics.mean(seconds), 2),
        "seconds_p95": round(seconds[int(0.95 * (len(seconds) - 1))], 2),
        "cost_total": round(sum(r["cost"] for r in rows), 4),
        "cost_per_invoice": round(sum(r["cost"] for r in rows) / len(rows), 5),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", default="benchmark")
    parser.add_argument("--max-spend", type=float, default=2.0)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    os.environ["SUPABASE_URL"] = os.environ["SUPABASE_SERVICE_KEY"] = ""          # never touch the real database
    os.environ["LANGFUSE_PUBLIC_KEY"] = os.environ["LANGFUSE_SECRET_KEY"] = ""    # nor send traces
    os.environ["LLM_PROVIDER"] = "anthropic"
    from dotenv import load_dotenv
    load_dotenv(REPO / ".env")
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set.")
    run_eval.watch_model_calls()
    from gate import agents, graph, pdf_reader

    data = json.loads((HERE / "benchmark_labels.json").read_text(encoding="utf-8"))
    for table, key, rows_ in ((agents.SUPPLIERS, "supplier_id", data["suppliers"]),
                              (agents.POS, "po_number", data["purchase_orders"]),
                              (agents.INVOICES, "invoice_id", data["invoices"])):
        table.clear()                                   # the benchmark company's books, not the sample ones
        table.update({r[key]: r for r in rows_})
    cases = data["cases"]
    if args.limit:
        cases = cases[::max(len(cases) // args.limit, 1)][:args.limit]

    out = HERE / "results" / f"{args.name}.json"
    out.parent.mkdir(exist_ok=True)
    rows = []

    def save():
        result = {"name": args.name, "spent": round(sum(r["cost"] for r in rows), 5),
                  "all": summarise(rows), "dev": summarise([r for r in rows if r["split"] == "dev"]),
                  "holdout": summarise([r for r in rows if r["split"] == "holdout"]),
                  "by_category": {c: {"invoices": len(g), "right": sum(r["recommendation"] == r["expected"] for r in g),
                                      "flagged": sum(r["recommendation"] != APPROVE for r in g)}
                                  for c in dict.fromkeys(r["category"] for r in rows)
                                  for g in [[r for r in rows if r["category"] == c]]},
                  "rows": rows}
        out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        return result

    for case in cases:
        if sum(r["cost"] for r in rows) > args.max_spend - 0.1:
            print("Spend cap reached, stopping.")
            break
        content = (HERE / "benchmark" / case["file"]).read_bytes()
        run_eval.CALLS.clear()
        start = time.perf_counter()
        reading = pdf_reader.read_pdf(content)
        record = reading.record
        state = graph.review_invoice(record["invoice_id"], dict(record)) if record else None
        seconds = round(time.perf_counter() - start, 2)
        calls = list(run_eval.CALLS)
        got = record or {}
        wrong = {k: {"want": case["fields"][k], "got": got.get(k)} for k in run_eval.FIELDS
                 if record is None or not run_eval.same_field(k, case["fields"][k], got.get(k))}
        right_lines = run_eval.matched_lines(case["lines"], got.get("lines", [])) if record else 0
        row = {"id": case["file"][:-4], "split": case["split"], "category": case["category"],
               "drawn_as": case["drawn_as"], "expected": case["expected"],
               "recommendation": state["case"]["recommendation"] if state else "not_read",
               "concerns": [c["code"] for c in state["concerns"]] if state else [],
               "read": record is not None, "error": reading.error if record is None else None, "wrong_fields": wrong,
               "fields_right": len(run_eval.FIELDS) - len(wrong), "lines_right": right_lines,
               "lines_total": len(case["lines"]), "seconds": seconds,
               "cost": round(sum(c.get("cost", 0) for c in calls), 6), "models": sorted({c["model"] for c in calls})}
        rows.append(row)
        print(f"{row['id']} {row['category']:30} {'ok ' if row['recommendation'] == row['expected'] else 'NO '}"
              f"{row['recommendation']:16} {seconds:5.1f}s ${row['cost']:.4f}", flush=True)
        save()

    result = save()
    print(json.dumps({k: result[k] for k in ("spent", "all", "dev", "holdout")}, indent=1))


if __name__ == "__main__":
    main()
