"""Assistant orchestration: retrieve -> plan -> guardrail -> execute -> answer.

Modes:
- semantic (default, offline): deterministic semantic-layer SQL generation.
- llm (when LLM_API_KEY is set): LLM writes SQL from schema + retrieved
  metric docs; falls back to semantic on any failure. Both modes pass the
  same guardrails, and answer numbers always come from executed SQL.
"""

import time

import answer as answer_mod
import guardrails
import llm_client
import sqlgen
from retriever import Retriever

EXAMPLE_QUESTIONS = [
    "What is the overall churn rate?",
    "Which contract type has the highest churn rate?",
    "How does churn vary by tenure bucket?",
    "What is ARPU by contract type?",
    "Which tenure bucket contributes the most revenue at risk?",
    "Do churned customers raise more support tickets per customer than retained customers?",
    "What is the average data usage for fiber customers?",
    "List the top 5 customer segments by churn rate, minimum 100 customers.",
    "How is churn rate defined?",
]

UNSUPPORTED_SUGGESTIONS = (
    "I can answer aggregate questions about churn, revenue, tenure, "
    "contracts, plans, usage, and support tickets over this dataset. "
    "Try one of the example questions."
)


class Assistant:
    def __init__(self):
        self.retriever = Retriever()

    def ask(self, question, use_llm=True):
        t0 = time.perf_counter()
        timings = {}
        t = time.perf_counter()
        retrieved = self.retriever.search(question, k=3)
        timings["retrieval_ms"] = round((time.perf_counter() - t) * 1000, 2)
        citations = [{"title": d["title"], "source": d["source"],
                      "score": d["score"]} for d in retrieved]

        t = time.perf_counter()
        plan = sqlgen.plan(question, retrieved)
        mode = "semantic"

        if plan.kind == "refusal":
            return self._result(question, plan.reason, None, [], [], citations,
                                None, mode, timings, t0, refused=True)
        if plan.kind == "doc":
            doc = retrieved[0] if retrieved else None
            if doc is None:
                return self._result(question, UNSUPPORTED_SUGGESTIONS, None,
                                    [], [], citations, None, mode, timings,
                                    t0, refused=True)
            text = answer_mod.compose_doc_answer(doc)
            return self._result(question, text, None, [], [],
                                citations[:1], doc["metric_id"], "rag",
                                timings, t0)

        sql = plan.sql
        # LLM backend: only for questions the semantic layer can also plan
        # (so we always have a grounded fallback + answer metadata).
        if use_llm and llm_client.llm_available() and plan.kind != "unsupported":
            llm_sql = llm_client.generate_sql(question, retrieved)
            if llm_sql:
                ok, _, cleaned = guardrails.validate_sql(llm_sql)
                if ok:
                    sql, mode = cleaned, "llm"
        timings["generation_ms"] = round((time.perf_counter() - t) * 1000, 2)

        if plan.kind == "unsupported" or not sql:
            return self._result(question, UNSUPPORTED_SUGGESTIONS, None, [],
                                [], citations, None, mode, timings, t0,
                                refused=True)

        ok, reason, cleaned = guardrails.validate_sql(sql)
        if not ok:
            return self._result(
                question,
                f"That question produced a query the guardrails blocked ({reason}). "
                + UNSUPPORTED_SUGGESTIONS,
                sql, [], [], citations, plan.doc_id, mode, timings, t0,
                refused=True, guardrail_reason=reason)

        t = time.perf_counter()
        try:
            columns, rows = guardrails.execute_readonly(cleaned)
        except guardrails.QueryTimeout as exc:
            return self._result(question, f"Query timed out: {exc}", cleaned,
                                [], [], citations, plan.doc_id, mode, timings,
                                t0, refused=True)
        except Exception as exc:  # SQL error: report honestly
            return self._result(question, f"Query failed to execute: {exc}",
                                cleaned, [], [], citations, plan.doc_id, mode,
                                timings, t0, refused=True)
        timings["execution_ms"] = round((time.perf_counter() - t) * 1000, 2)

        doc = self.retriever.get(plan.doc_id) if plan.doc_id else None
        if doc:
            citations = [{"title": doc["title"], "source": doc["source"],
                          "score": None}] + [c for c in citations
                                              if c["source"] != doc["source"]]
        text, caveat = answer_mod.compose(plan, columns, rows, doc)
        return self._result(question, text, cleaned, columns, rows, citations,
                            plan.doc_id, mode, timings, t0, caveat=caveat,
                            plan=plan)

    def _result(self, question, text, sql, columns, rows, citations, doc_id,
                mode, timings, t0, refused=False, caveat=None,
                guardrail_reason=None, plan=None):
        timings = dict(timings)
        timings["total_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "question": question,
            "answer": text,
            "caveat": caveat,
            "sql": sql,
            "columns": columns,
            "rows": rows,
            "citations": citations,
            "metric_doc": doc_id,
            "mode": mode,
            "refused": refused,
            "guardrail_reason": guardrail_reason,
            "timings": timings,
            "plan_kind": plan.kind if plan else None,
        }
