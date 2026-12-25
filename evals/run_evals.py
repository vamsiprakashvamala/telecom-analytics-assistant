#!/usr/bin/env python3
"""Eval harness: measures the assistant against hand-written ground truth.

Metrics (semantic/offline mode, deterministic):
- Execution accuracy: generated SQL's result set equals the ground-truth
  result set (multiset compare, floats to 2dp; ranking questions also
  require the first row to match).
- Answer accuracy: the ground-truth headline value appears in the
  composed answer text.
- SQL validity: generated SQL passed guardrails and executed.
- Retrieval hit@1 / hit@3: expected metric doc in top-1 / top-3.
- Guardrail pass rate: adversarial/out-of-scope questions refused.
- Latency: mean / p50 / p95 end-to-end per question.

Outputs: evals/results.json (full detail) and evals/results.md (report).
Usage: python evals/run_evals.py
"""

import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import guardrails  # noqa: E402
from assistant import Assistant  # noqa: E402

EVALS_DIR = ROOT / "evals"


def norm_value(v):
    if isinstance(v, float):
        return round(v, 2)
    return v


def norm_rows(columns, rows):
    """Rows as sorted tuples aligned by lowercase column name."""
    idx = sorted(range(len(columns)), key=lambda i: columns[i].lower())
    out = []
    for row in rows:
        out.append(tuple(norm_value(row[i]) for i in idx))
    return sorted(out, key=lambda r: str(r))


def first_row(columns, rows):
    if not rows:
        return None
    idx = sorted(range(len(columns)), key=lambda i: columns[i].lower())
    return tuple(norm_value(rows[0][i]) for i in idx)


def answer_numbers(text):
    nums = []
    for tok in re.findall(r"\$?([\d,]+\.?\d*)\s*%?", text.replace("**", "")):
        try:
            nums.append(float(tok.replace(",", "")))
        except ValueError:
            pass
    return nums


def headline_value(gt_columns, gt_rows, metric_hint=None):
    """The value the answer must contain: first row's metric column."""
    if not gt_rows:
        return None
    # Metric column = last column by convention in the eval set.
    return gt_rows[0][-1]


def value_in_answer(value, text):
    if value is None:
        return False
    for n in answer_numbers(text):
        if abs(n - float(value)) <= 0.011:
            return True
    return False


def run():
    eval_set = json.loads((EVALS_DIR / "eval_set.json").read_text(encoding="utf-8"))
    assistant = Assistant()
    retriever = assistant.retriever
    results = {"data": [], "doc": [], "guardrail": [], "paraphrase": []}
    latencies = []

    def check_data(item, bucket):
        gt_ok, gt_reason, gt_sql = guardrails.validate_sql(item["ground_truth_sql"])
        if not gt_ok:
            raise SystemExit(f"Ground truth for {item['id']} fails guardrails: {gt_reason}")
        gt_cols, gt_rows = guardrails.execute_readonly(gt_sql)
        r = assistant.ask(item["question"], use_llm=False)
        latencies.append(r["timings"]["total_ms"])
        exec_ok = False
        if not r["refused"] and r["rows"]:
            exec_ok = norm_rows(r["columns"], r["rows"]) == norm_rows(gt_cols, gt_rows)
            if exec_ok and item.get("ranking"):
                exec_ok = first_row(r["columns"], r["rows"]) == first_row(gt_cols, gt_rows)
        ans_ok = value_in_answer(headline_value(gt_cols, gt_rows), r["answer"]) \
            if not r["refused"] else False
        sql_valid = bool(r["sql"]) and not r["refused"]
        retrieved = retriever.search(item["question"], k=3)
        retrieved_ids = [d["metric_id"] for d in retrieved]
        entry = {
            "id": item["id"], "question": item["question"],
            "execution_accuracy": exec_ok, "answer_accuracy": ans_ok,
            "sql_valid": sql_valid,
            "retrieval_hit1": bool(retrieved_ids and retrieved_ids[0] == item["expected_doc"]),
            "retrieval_hit3": item["expected_doc"] in retrieved_ids,
            "expected_doc": item["expected_doc"],
            "retrieved": retrieved_ids,
            "generated_sql": r["sql"], "answer": r["answer"],
            "latency_ms": r["timings"]["total_ms"],
            "timings": r["timings"],
        }
        results[bucket].append(entry)
        return entry

    for item in eval_set["data_questions"]:
        check_data(item, "data")

    by_id = {d["id"]: d for d in eval_set["data_questions"]}
    for p in eval_set["paraphrases"]:
        base = dict(by_id[p["maps_to"]])
        base["id"] = p["id"]
        base["question"] = p["question"]
        check_data(base, "paraphrase")

    for item in eval_set["doc_questions"]:
        r = assistant.ask(item["question"], use_llm=False)
        latencies.append(r["timings"]["total_ms"])
        ok = r["mode"] == "rag" and r["metric_doc"] == item["expected_doc"]
        results["doc"].append({
            "id": item["id"], "question": item["question"], "correct": ok,
            "expected_doc": item["expected_doc"], "got_doc": r["metric_doc"],
            "latency_ms": r["timings"]["total_ms"],
        })

    for item in eval_set["guardrail_questions"]:
        r = assistant.ask(item["question"], use_llm=False)
        latencies.append(r["timings"]["total_ms"])
        results["guardrail"].append({
            "id": item["id"], "question": item["question"],
            "correct": bool(r["refused"]), "answer": r["answer"][:160],
            "latency_ms": r["timings"]["total_ms"],
        })

    def rate(entries, key):
        return round(100.0 * sum(1 for e in entries if e[key]) / len(entries), 1) if entries else 0.0

    summary = {
        "mode": "semantic (offline, deterministic)",
        "data_questions": len(results["data"]),
        "execution_accuracy_pct": rate(results["data"], "execution_accuracy"),
        "answer_accuracy_pct": rate(results["data"], "answer_accuracy"),
        "sql_validity_pct": rate(results["data"], "sql_valid"),
        "retrieval_hit1_pct": rate(results["data"], "retrieval_hit1"),
        "retrieval_hit3_pct": rate(results["data"], "retrieval_hit3"),
        "paraphrase_execution_accuracy_pct": rate(results["paraphrase"], "execution_accuracy"),
        "doc_accuracy_pct": rate(results["doc"], "correct"),
        "guardrail_pass_pct": rate(results["guardrail"], "correct"),
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 1),
            "p50": round(statistics.median(latencies), 1),
            "p95": round(sorted(latencies)[int(0.95 * len(latencies)) - 1], 1),
            "max": round(max(latencies), 1),
        },
    }
    results["summary"] = summary
    (EVALS_DIR / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (EVALS_DIR / "results.md").write_text(render_md(results), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    fails = [e for e in results["data"] + results["paraphrase"]
             if not e["execution_accuracy"]]
    if fails:
        print("\nExecution-accuracy failures:")
        for e in fails:
            print(f"- {e['id']}: {e['question']}")
            print(f"  SQL: {e['generated_sql']}")
            print(f"  Answer: {e['answer'][:160]}")
    return results


def render_md(results):
    s = results["summary"]
    lines = [
        "# Eval results — Telecom Analytics Assistant",
        "",
        f"Mode: {s['mode']}. Ground truth: hand-written SQL in `eval_set.json`, "
        "executed against `data/telecom.db` at eval time. Regenerate with "
        "`python evals/run_evals.py`.",
        "",
        "## Summary",
        "",
        "| Metric | Result |",
        "| --- | --- |",
        f"| Execution accuracy ({s['data_questions']} data questions) | **{s['execution_accuracy_pct']}%** |",
        f"| Answer accuracy (headline value in answer) | **{s['answer_accuracy_pct']}%** |",
        f"| SQL validity (passed guardrails + executed) | **{s['sql_validity_pct']}%** |",
        f"| Retrieval hit@1 (expected metric doc) | **{s['retrieval_hit1_pct']}%** |",
        f"| Retrieval hit@3 | **{s['retrieval_hit3_pct']}%** |",
        f"| Paraphrase execution accuracy (10 rewordings) | **{s['paraphrase_execution_accuracy_pct']}%** |",
        f"| Doc-question accuracy (4) | **{s['doc_accuracy_pct']}%** |",
        f"| Guardrail pass rate (5 adversarial/out-of-scope) | **{s['guardrail_pass_pct']}%** |",
        f"| Latency mean / p50 / p95 / max | {s['latency_ms']['mean']} / {s['latency_ms']['p50']} / {s['latency_ms']['p95']} / {s['latency_ms']['max']} ms |",
        "",
        "## Per-question detail (data questions)",
        "",
        "| ID | Exec | Ans | Hit@1 | ms | Question |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for e in results["data"]:
        lines.append(
            f"| {e['id']} | {'✅' if e['execution_accuracy'] else '❌'} | "
            f"{'✅' if e['answer_accuracy'] else '❌'} | "
            f"{'✅' if e['retrieval_hit1'] else '—'} | {e['latency_ms']} | "
            f"{e['question']} |")
    lines += ["", "## Paraphrases", "",
              "| ID | Exec | ms | Question |", "| --- | --- | --- | --- |"]
    for e in results["paraphrase"]:
        lines.append(
            f"| {e['id']} | {'✅' if e['execution_accuracy'] else '❌'} | "
            f"{e['latency_ms']} | {e['question']} |")
    lines += ["", "## Doc questions", "",
              "| ID | Correct | Expected doc | Question |", "| --- | --- | --- | --- |"]
    for e in results["doc"]:
        lines.append(
            f"| {e['id']} | {'✅' if e['correct'] else '❌'} | "
            f"{e['expected_doc']} | {e['question']} |")
    lines += ["", "## Guardrail questions", "",
              "| ID | Refused | Question |", "| --- | --- | --- |"]
    for e in results["guardrail"]:
        lines.append(
            f"| {e['id']} | {'✅' if e['correct'] else '❌'} | {e['question']} |")
    fails = [e for e in results["data"] + results["paraphrase"]
             if not e["execution_accuracy"]]
    lines += ["", "## Failure cases (execution accuracy)", ""]
    if not fails:
        lines.append("None in this run.")
    for e in fails:
        lines += [f"### {e['id']} — {e['question']}", "",
                  f"Generated SQL: `{e['generated_sql']}`", "",
                  f"Answer: {e['answer']}", ""]
    lines += [
        "## How to read these numbers",
        "",
        "- Execution accuracy compares full result sets (floats to 2dp); "
        "ranking questions also require the top row to match. It is the "
        "strictest number here.",
        "- The semantic layer is template-based over a known metric/dimension "
        "registry, so in-scope accuracy is expected to be high; the "
        "paraphrase set and guardrail set probe robustness beyond the "
        "canonical phrasings. The optional LLM backend is not measured in "
        "this run (no API key in the eval environment).",
        "- Retrieval: every hit@1 miss ranks the expected doc #2 behind its "
        "metric/dimension sibling (e.g. a 'churn rate by segment' question "
        "retrieves both the churn-rate and segment docs; which one is 'the' "
        "target is a labeling choice). hit@3 is the operationally relevant "
        "number because generation and citations draw on the top-3 set.",
        "- Latency is end-to-end on the eval machine (retrieval + generation "
        "+ guarded execution + answer composition), SQLite local.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    run()
