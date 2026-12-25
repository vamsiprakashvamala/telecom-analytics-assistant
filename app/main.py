#!/usr/bin/env python3
"""FastAPI service for the Telecom Analytics Assistant.

Run:
    uvicorn app.main:app --reload --port 8000
(from the repo root, with the project venv active)

Endpoints:
    GET  /              web UI
    POST /api/ask       {question} -> answer, SQL, rows, citations, timings
    GET  /api/schema    tables/columns the assistant can query
    GET  /api/examples  example questions
    GET  /api/evals     latest eval summary (evals/results.json)
    GET  /api/health    liveness + mode
"""

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import llm_client  # noqa: E402
from assistant import EXAMPLE_QUESTIONS, Assistant  # noqa: E402
from schema import TABLES  # noqa: E402

app = FastAPI(title="Telecom Analytics Assistant", version="1.0.0")
assistant = Assistant()


class AskRequest(BaseModel):
    question: str


@app.get("/api/health")
def health():
    return {"status": "ok",
            "mode": "llm+semantic" if llm_client.llm_available() else "semantic (offline)"}


@app.post("/api/ask")
def ask(req: AskRequest):
    return assistant.ask(req.question)


@app.get("/api/schema")
def schema():
    return {table: {"description": meta["description"],
                    "columns": meta["columns"]}
            for table, meta in TABLES.items()}


@app.get("/api/examples")
def examples():
    return {"examples": EXAMPLE_QUESTIONS}


@app.get("/api/evals")
def evals():
    path = ROOT / "evals" / "results.json"
    if not path.exists():
        return JSONResponse({"error": "evals not run yet — run python evals/run_evals.py"},
                            status_code=404)
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"summary": data["summary"],
            "failures": [e["id"] for e in data["data"] if not e["execution_accuracy"]]}


@app.get("/")
def index():
    return FileResponse(ROOT / "app" / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
