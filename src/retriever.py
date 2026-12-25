"""TF-IDF retrieval over the metric-definition docs in metrics/.

Pure standard library: front-matter parsing, tokenization, TF-IDF vectors,
cosine similarity. The retrieved doc is load-bearing — the SQL generator
uses its formula and the answer cites it — so retrieval quality is measured
in the eval harness (hit@1 / hit@3 against each question's expected doc).
"""

import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METRICS_DIR = ROOT / "metrics"

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "what", "which", "how",
    "do", "does", "did", "of", "for", "by", "with", "vs", "versus", "and",
    "or", "to", "in", "on", "at", "from", "than", "then", "that", "this",
    "it", "its", "per", "each", "me", "show", "list", "give", "tell",
    "many", "much", "more", "most", "have", "has", "had", "be", "been",
}


def tokenize(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower())
            if t not in STOPWORDS and len(t) > 1]


def parse_doc(path):
    text = path.read_text(encoding="utf-8")
    meta = {}
    body = text
    if text.startswith("---"):
        end = text.find("---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    meta[key.strip()] = value.strip()
            body = text[end + 3:].strip()
    return {"path": path, "meta": meta, "body": body,
            "metric_id": meta.get("metric_id", path.stem),
            "title": meta.get("title", path.stem)}


class Retriever:
    def __init__(self, metrics_dir=METRICS_DIR):
        self.docs = [parse_doc(p) for p in sorted(Path(metrics_dir).glob("*.md"))
                     if p.name != "README.md"]
        self._build_index()

    def _doc_tokens(self, doc):
        # Title + aliases are the strongest signals: weight them x3.
        head = doc["title"] + " " + doc["meta"].get("aliases", "")
        return tokenize(head) * 3 + tokenize(doc["body"])

    def _build_index(self):
        n = len(self.docs)
        df = Counter()
        doc_counts = []
        for doc in self.docs:
            counts = Counter(self._doc_tokens(doc))
            doc_counts.append(counts)
            for term in counts:
                df[term] += 1
        self.idf = {t: math.log((n + 1) / (c + 0.5)) + 1.0 for t, c in df.items()}
        self.vectors = []
        for counts in doc_counts:
            vec = {t: (1 + math.log(c)) * self.idf[t] for t, c in counts.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.vectors.append({t: v / norm for t, v in vec.items()})

    def search(self, query, k=3):
        qcounts = Counter(tokenize(query))
        if not qcounts:
            return []
        qvec = {t: (1 + math.log(c)) * self.idf.get(t, 1.0)
                for t, c in qcounts.items() if t in self.idf}
        if not qvec:
            return []
        norm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
        qvec = {t: v / norm for t, v in qvec.items()}
        qnorm = " " + re.sub(r"\s+", " ", query.lower()) + " "
        scored = []
        for doc, vec in zip(self.docs, self.vectors):
            score = sum(qv * vec.get(t, 0.0) for t, qv in qvec.items())
            # Hybrid lexical bonus: verbatim alias phrases and the doc
            # title in the query are strong intent signals TF-IDF dilutes.
            aliases = [a.strip() for a in doc["meta"].get("aliases", "").split(",")]
            phrase_hits = sum(1 for a in aliases if a and a in qnorm)
            score += 0.15 * min(phrase_hits, 2)
            if doc["title"].lower() in qnorm:
                score += 0.10
            scored.append((score, doc))
        scored.sort(key=lambda s: -s[0])
        return [{"score": round(s, 4), "metric_id": d["metric_id"],
                 "title": d["title"], "meta": d["meta"], "body": d["body"],
                 "source": f"metrics/{d['path'].name}"}
                for s, d in scored[:k] if s > 0]

    def get(self, metric_id):
        for doc in self.docs:
            if doc["metric_id"] == metric_id:
                return {"metric_id": doc["metric_id"], "title": doc["title"],
                        "meta": doc["meta"], "body": doc["body"],
                        "source": f"metrics/{doc['path'].name}"}
        return None
