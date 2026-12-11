# Ticket Triage Assistant

A web app that reads a support ticket (pasted or uploaded as CSV) and returns a **category, priority (P1-P4), sentiment, the team to route to, and a drafted first reply**. A dashboard shows ticket volume by category and urgency.

**No LLM and no network calls.** The triage engine is a set of transparent rules (regex signals with weights), so it runs fully offline, instantly, and every decision can be traced.

## Run it

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
# open http://127.0.0.1:8000
```

Click **Load sample tickets** to fill the dashboard with 35 example tickets, or paste your own.
Results are stored in SQLite at `data/triage.db` (created automatically; set `TRIAGE_DB` to change the path).

## Measure accuracy

```bash
python evaluate.py
```

Compares the engine with the 20 hand-labelled tickets in `data/labeled_test.csv` and lists every mistake.

| Field | Correct | Accuracy |
|---|---|---|
| Category | 19/20 | 95% |
| Priority | 20/20 | 100% |
| Sentiment | 16/20 | 80% |
| Team | 19/20 | 95% |
| All four fields right | 15/20 | 75% |
| **Average per field** | | **92.5%** |

Resume line: *Built a rule-based ticket triage system (no LLM) that classifies, prioritises and drafts replies, reaching 92.5% field-level accuracy on a 20-ticket labelled test set.*

**Read this before quoting the number.** The 20 labels were drafted by the AI assistant that helped build this, and 20 tickets is a tiny sample (one ticket is 5 percentage points). For a number you can defend, relabel `labeled_test.csv` yourself without looking at the engine's output, then rerun `evaluate.py`. Expect a lower score on tickets written by real customers.

## How it works

| Step | File | What happens |
|---|---|---|
| 1. Category | `app/triage.py` | Each category has weighted regex signals (e.g. "charged twice" = 5 for Billing, "crash" = 4 for Bug report). Highest total wins. If nothing scores enough, or the message is pure thanks, it becomes **Other**. |
| 2. Sentiment | `app/triage.py` | Word lists for anger, frustration and praise give Angry, Frustrated, Neutral or Positive. |
| 3. Priority | `app/triage.py` | P1 for security, fraud, safety or outage signals. P2 for urgency words, money lost, blocked users, or an order that never arrived. P4 for feature requests, thanks and how-to questions. Otherwise P3. An angry P3 is raised to P2. |
| 4. Team | `app/triage.py` | Category maps to a team. Account tickets at P1 go to the Security team. |
| 5. Reply | `app/triage.py` | Template chosen by category and the specific issue, filled with the order number and amount found in the text, plus a response-time promise based on priority. |
| 6. Validation | `app/schema.py` | Every result is a Pydantic model (fixed value lists, length limits). Input is capped at 2,000 characters. |

Because there is no model output to go malformed, the "retry on bad JSON" step of an LLM version is not needed. Pydantic still guarantees the response shape.

### Priority levels

| Level | Meaning | Reply promise |
|---|---|---|
| P1 Critical | Security, fraud, health and safety, outage | 1 hour |
| P2 High | Money lost, blocked from using the product, or urgent | 1 business day |
| P3 Normal | Standard issue | 2 business days |
| P4 Low | Question, suggestion, or thanks | 3 to 5 business days |

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/triage` | `{"subject": "...", "text": "..."}` returns the triaged ticket |
| POST | `/api/triage/csv` | `{"csv": "<file contents>"}`, needs a `body` column, optional `id` and `subject`, max 1,000 rows |
| POST | `/api/samples/load` | Triage `data/sample_tickets.csv` |
| GET | `/api/tickets` | Stored tickets, filter with `?category=&priority=&team=` |
| GET | `/api/stats` | Counts for the dashboard |
| DELETE | `/api/tickets` | Clear everything |

## Files

```
app/schema.py      Pydantic models and allowed values
app/triage.py      The rule engine and reply templates
app/db.py          SQLite storage and stats
app/main.py        FastAPI endpoints
static/            index.html, style.css, app.js, chart.umd.js (Chart.js, bundled so it works offline)
data/              sample_tickets.csv (35), labeled_test.csv (20)
evaluate.py        Accuracy script
```

## Known limits

- English only, keyword-based. It misses sarcasm, unusual wording, and anything with no matching signal (those fall to **Other**).
- Sentiment is the weakest field (80%): calm-sounding messages about serious problems, such as a hacked account, read as Neutral.
- When a ticket mixes topics (a refund for a missing item) it picks one category.
- To improve it, add a regex to `CATEGORY_RULES`, `ANGRY`, `FRUSTRATED` or the priority patterns in `app/triage.py`, then rerun `evaluate.py` to check nothing else broke.
