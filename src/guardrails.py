"""SQL guardrails: validate generated SQL before it ever touches the DB.

Layers (defense in depth — any one failing blocks execution):
1. Single statement, SELECT/WITH only; DML/DDL keywords rejected.
2. Table allowlist (FROM/JOIN targets must be known tables or CTE names).
3. Column allowlist (identifiers must be known columns, aliases, or SQL
   keywords/functions).
4. PII rule: customerID may not be selected per-row, grouped by, or used
   as a direct lookup filter — aggregates and joins only.
5. LIMIT enforced (appended if missing, clamped if excessive).
6. Execution on a read-only connection (mode=ro + PRAGMA query_only)
   with a wall-clock deadline and a result-row cap.
"""

import re
import sqlite3
import time
from pathlib import Path

from schema import ALLOWED_COLUMNS, ALLOWED_TABLES, PII_COLUMNS

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "telecom.db"
MAX_LIMIT = 1000
DEFAULT_LIMIT = 100
QUERY_TIMEOUT_S = 5.0

BLOCKED_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "attach", "detach", "pragma", "vacuum", "reindex", "truncate",
    "grant", "revoke", "analyze",
}

SQL_WORDS = {
    "select", "from", "where", "group", "by", "order", "having", "limit",
    "offset", "as", "and", "or", "not", "in", "is", "null", "case", "when",
    "then", "else", "end", "between", "like", "exists", "distinct", "all",
    "union", "intersect", "except", "with", "recursive", "join", "left",
    "right", "inner", "outer", "cross", "on", "using", "asc", "desc",
    "count", "sum", "avg", "min", "max", "round", "abs", "coalesce",
    "nullif", "cast", "ntile", "row_number", "rank", "over", "partition",
    "window", "filter", "real", "integer", "text", "true", "false",
}


def _strip_literals(sql):
    """Remove string literals and comments so keyword checks see structure."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"'[^']*'", "''", sql)
    sql = re.sub(r'"[^"]*"', '""', sql)
    return sql


def _cte_names(clean):
    names = set()
    m = re.match(r"\s*with\s+(?:recursive\s+)?(.+?)\bselect\b", clean,
                 flags=re.I | re.S)
    if m:
        for part in re.finditer(r"(?:^|,)\s*([a-zA-Z_][\w]*)\s*(?:\([^)]*\))?\s+as\s*\(",
                                m.group(1), flags=re.I):
            names.add(part.group(1).lower())
    return names


def validate_sql(sql):
    """Return (ok, reason, cleaned_sql). cleaned_sql has LIMIT enforced."""
    if not sql or not sql.strip():
        return False, "empty SQL", sql
    raw = sql.strip().rstrip(";").strip()
    clean = _strip_literals(raw)

    if ";" in clean:
        return False, "multiple statements are not allowed", sql
    if not re.match(r"(?is)^\s*(select|with)\b", clean):
        return False, "only SELECT queries are allowed (read-only assistant)", sql

    words = set(re.findall(r"[a-zA-Z_][\w]*", clean.lower()))
    blocked = words & BLOCKED_KEYWORDS
    if blocked:
        return False, f"blocked keyword(s): {', '.join(sorted(blocked))}", sql

    # Table allowlist.
    ctes = _cte_names(clean)
    targets = re.findall(r"\b(?:from|join)\s+([a-zA-Z_][\w]*)", clean, flags=re.I)
    for t in targets:
        if t.lower() not in ALLOWED_TABLES and t.lower() not in ctes:
            return False, f"table '{t}' is not in the allowlist", sql

    # Column allowlist: identifiers that are not keywords, tables, CTEs,
    # aliases (defined via AS), or known columns are rejected.
    aliases = {a.lower() for a in re.findall(r"\bas\s+([a-zA-Z_][\w]*)", clean, flags=re.I)}
    known = {c.lower() for c in ALLOWED_COLUMNS} | SQL_WORDS | aliases | ctes \
        | ALLOWED_TABLES
    # table aliases: "FROM customers c" / "JOIN plans p"
    known |= {a.lower() for a in re.findall(
        r"\b(?:from|join)\s+[a-zA-Z_][\w]*\s+(?:as\s+)?([a-zA-Z_][\w]*)", clean, flags=re.I)}
    for ident in re.findall(r"[a-zA-Z_][\w]*", clean):
        if ident.lower() not in known:
            return False, f"identifier '{ident}' is not in the column allowlist", sql

    # PII rule.
    for col in PII_COLUMNS:
        if re.search(rf"\bgroup\s+by\b[^)]*\b{col}\b", clean, flags=re.I):
            return False, f"grouping by {col} would expose per-customer rows", sql
        if re.search(rf"\b{col}\s*(=|in)\b", clean, flags=re.I):
            return False, f"direct {col} lookups are not supported; ask an aggregate question", sql
        select_part = re.split(r"\bfrom\b", clean, flags=re.I)[0]
        # customerID allowed only inside COUNT(DISTINCT ...)
        scrubbed = re.sub(r"count\s*\(\s*distinct\s+[^)]*\)", "count()", select_part, flags=re.I)
        if re.search(rf"\b{col}\b", scrubbed, flags=re.I):
            return False, f"{col} may only be used in aggregates (COUNT DISTINCT)", sql

    # LIMIT enforcement.
    m = re.search(r"\blimit\s+(\d+)", clean, flags=re.I)
    if m:
        if int(m.group(1)) > MAX_LIMIT:
            raw = re.sub(r"(?i)\blimit\s+\d+", f"LIMIT {MAX_LIMIT}", raw)
    else:
        raw = raw + f" LIMIT {DEFAULT_LIMIT}"
    return True, "ok", raw


class QueryTimeout(Exception):
    pass


def execute_readonly(sql, db_path=DB_PATH):
    """Execute validated SQL on a read-only connection. Returns (cols, rows)."""
    uri = f"file:{db_path}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        con.execute("PRAGMA query_only = ON")
        deadline = time.monotonic() + QUERY_TIMEOUT_S

        def progress():
            return 1 if time.monotonic() > deadline else 0

        con.set_progress_handler(progress, 10000)
        try:
            cur = con.execute(sql)
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise QueryTimeout(f"query exceeded {QUERY_TIMEOUT_S}s limit") from exc
            raise
        columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_LIMIT)
        return columns, [list(r) for r in rows]
    finally:
        con.close()
