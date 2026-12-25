"""Optional LLM backend (OpenAI-compatible), standard library only.

Enabled when LLM_API_KEY is set in the environment:
    LLM_API_KEY   required to enable LLM mode
    LLM_BASE_URL  default https://api.openai.com/v1 (any OpenAI-compatible
                  endpoint works: OpenAI, Azure OpenAI gateway, Ollama, vLLM)
    LLM_MODEL     default gpt-4o-mini

Without a key the assistant runs fully offline on the semantic-layer SQL
generator. LLM output always passes through the same guardrails; any LLM
failure falls back to the semantic layer. Numbers in answers always come
from executed SQL, never from the model.
"""

import json
import os
import re
import urllib.request

from schema import describe_schema

SYSTEM_PROMPT = """You are a text-to-SQL engine for a telecom analytics database (SQLite).
Write ONE read-only SELECT query that answers the question.
Rules:
- Use only the tables/columns in the schema. Join on customerID / plan_id.
- Apply the metric definitions provided (formulas, filters, caveats).
- Aggregate questions only: never select raw customerID rows.
- Include COUNT(*) AS customers alongside rates so answers can cite base sizes.
- Order rankings by the metric descending; add LIMIT when the question asks for top N.
- Return ONLY the SQL, no explanation, no markdown fences."""


def llm_available():
    return bool(os.environ.get("LLM_API_KEY"))


def _extract_sql(text):
    text = re.sub(r"```(?:sql)?", "", text or "").strip()
    m = re.search(r"(?is)\b(with|select)\b.*", text)
    return m.group(0).strip().rstrip(";") if m else None


def generate_sql(question, retrieved_docs, timeout=30):
    """Return SQL string or None on any failure (caller falls back)."""
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        return None
    base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    docs_text = "\n\n".join(
        f"### {d['title']} ({d['source']})\n{d['body'][:1200]}"
        for d in retrieved_docs[:2])
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content":
             f"SCHEMA:\n{describe_schema()}\n\nMETRIC DEFINITIONS:\n{docs_text}"
             f"\n\nQUESTION: {question}\n\nSQL:"},
        ],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return _extract_sql(data["choices"][0]["message"]["content"])
    except Exception:
        return None
