"""FastAPI backend: triage endpoints, ticket log, dashboard stats, static frontend."""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import db
from .schema import MAX_CHARS, CsvIn, StoredTicket, TicketIn
from .triage import triage

ROOT = Path(__file__).resolve().parent.parent
MAX_CSV_ROWS = 1000

app = FastAPI(title="Ticket Triage Assistant", version="1.0")


def _triage_and_store(ref: str, subject: str, body: str) -> dict:
    result = triage(subject, body)  # TriageResult is validated by Pydantic on construction
    return db.save(ref, subject, body, result)


@app.post("/api/triage", response_model=StoredTicket)
def triage_one(ticket: TicketIn):
    ref = ticket.id or "manual"
    return _triage_and_store(ref, ticket.subject, ticket.text)


def _parse_csv(text: str) -> tuple[list[dict], int]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise HTTPException(422, "CSV is empty.")
    cols = {c.strip().lower(): c for c in reader.fieldnames if c}
    body_col = cols.get("body") or cols.get("text") or cols.get("description")
    if not body_col:
        raise HTTPException(422, "CSV needs a 'body' column (optional: 'id', 'subject').")
    rows, skipped = [], 0
    for i, raw in enumerate(reader, 1):
        if i > MAX_CSV_ROWS:
            raise HTTPException(422, f"Too many rows. The limit is {MAX_CSV_ROWS} tickets per upload.")
        body = (raw.get(body_col) or "").strip()
        if not body:
            skipped += 1
            continue
        rows.append(
            {
                "id": (raw.get(cols.get("id", ""), "") or str(i)).strip()[:64],
                "subject": (raw.get(cols.get("subject", ""), "") or "").strip()[:200],
                "body": body[:MAX_CHARS],
            }
        )
    return rows, skipped


@app.post("/api/triage/csv")
def triage_csv(payload: CsvIn):
    rows, skipped = _parse_csv(payload.csv)
    if not rows:
        raise HTTPException(422, "No tickets found in the CSV.")
    stored = [_triage_and_store(r["id"], r["subject"], r["body"]) for r in rows]
    return {"processed": len(stored), "skipped": skipped, "tickets": stored[-50:]}


@app.post("/api/samples/load")
def load_samples():
    path = ROOT / "data" / "sample_tickets.csv"
    rows, _ = _parse_csv(path.read_text(encoding="utf-8"))
    for r in rows:
        _triage_and_store(r["id"], r["subject"], r["body"])
    return {"processed": len(rows)}


@app.get("/api/tickets")
def tickets(
    category: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    team: Optional[str] = Query(None),
):
    return db.list_tickets(category, priority, team)


@app.get("/api/stats")
def stats():
    return db.stats()


@app.delete("/api/tickets")
def clear_tickets():
    db.clear()
    return {"cleared": True}


@app.exception_handler(ValidationError)
async def _validation_handler(_, exc: ValidationError):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
