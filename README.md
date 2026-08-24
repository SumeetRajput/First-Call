# FirstCall

**An AI lead qualification CRM. Know which lead to call first.**

A normal CRM is a doctor's waiting room with no receptionist — every lead sits in
the list looking equally urgent, and the only way to find out who is having a
heart attack and who is there for a paper cut is to go talk to all of them.

FirstCall is the receptionist. Every lead that enters the pipeline is read against
seven qualification criteria, scored 0–100, banded Hot / Warm / Cold, and filed
into a ranked call queue with a one-line explanation of the verdict.

Built for a corporate spend-management use case — company cards, expense
reconciliation, cross-border payments — but the scoring prompt is one editable
string, so it retargets to any B2B product in about five minutes.

---

## What it does

- **Ranked call queue.** Leads are ordered by score, not by arrival time. Position
  01 is who you call today.
- **Seven-criteria scoring.** Company size, industry, current expense tool,
  estimated monthly card spend, timeline to decide, lead source, and rep notes.
- **A stated reason for every score.** No black-box number — each lead carries a
  one-sentence rationale, the signals that drove it, and a recommended next step.
- **Pipeline stats.** Lead count by band, average fit score, total estimated
  monthly spend, and how much of that sits in Hot leads.
- **Works without an API key.** No key configured means the built-in rule scorer
  takes over, using the same criteria, range and bands. The app is fully usable
  offline and the test suite never touches the network.
- **JSON API.** `GET /api/leads`, `POST /api/leads`, `GET /api/stats` for piping
  leads in from a form, a Zap, or an enrichment script.

---

## How the score is built

Every lead is weighed on seven inputs. The weights below are the rule scorer's;
the Claude scorer is given the same criteria in the same priority order.

| Criterion | Max | What it signals |
|---|---|---|
| Company size | 15 | More employees means more cards issued and more transaction volume |
| Industry | 6 | Logistics, export and trading carry heavy cross-border spend, so FX savings land harder |
| Current expense tool | 12 | A **named competitor scores higher than no tool at all** — they have already proven they will pay for this category |
| Est. monthly card spend | 24 | Maps directly to revenue, so it carries the heaviest single weight |
| Timeline to decide | 18 | Reps have limited hours; urgency decides who gets called first |
| Lead source | 9 | Someone who requested a demo raised their hand; cold outbound did not |
| Notes | 16 | The most important field — read for concrete pain: FX markups, manual reconciliation, slow reimbursements, multiple subsidiaries |

Bands: **75–100 Hot** · **45–74 Warm** · **0–44 Cold**

One rule overrides the arithmetic: **a lead with no stated pain in the notes is
capped at 55.** A large company with a big budget and no articulated problem is
not a hot lead, and a scorer that says otherwise is just flattering the pipeline.

The two dashboard numbers are plain arithmetic, not extra model calls — average
fit score is the mean of stored scores, and estimated monthly spend is the sum of
the spend figures already entered.

---

## Getting started

```bash
git clone https://github.com/SumeetRajput/firstcall.git
cd firstcall

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # add your key, or skip and use rule scoring
python run.py
```

Open http://localhost:5000.

To load the sample pipeline — six leads spanning the full score range:

```bash
export FLASK_APP=run.py            # Windows: set FLASK_APP=run.py
flask seed --reset
```

Run the tests:

```bash
pytest -q
```

---

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | *unset* | Enables Claude scoring. Unset falls back to the rule scorer. |
| `FIRSTCALL_MODEL` | `claude-sonnet-4-5` | Model used for qualification |
| `FIRSTCALL_SECRET_KEY` | `dev-only-change-me` | Flask session key — change before deploying |
| `FIRSTCALL_DB` | `instance/firstcall.db` | SQLite file path |

The status pill in the header shows which scorer is live.

---

## Project layout

```
firstcall/
├── run.py                  entry point
├── firstcall/
│   ├── __init__.py         app factory, CLI commands (seed, requalify-all)
│   ├── scoring.py          ClaudeScorer, RuleScorer, prompt, bands
│   ├── db.py               SQLite schema and queries
│   ├── routes.py           pages and JSON API
│   ├── seed.py             sample pipeline
│   ├── templates/          Jinja templates
│   └── static/css/app.css
└── tests/                  16 tests, no network required
```

`scoring.py` is the whole product. Both scorers return the same `Verdict`, so
swapping the engine changes nothing downstream.

---

## Retargeting it to another product

Edit `SYSTEM_PROMPT` in `firstcall/scoring.py` — change what the product does and
what counts as pain in the notes. Then adjust `PAIN_PHRASES` and the weight tables
so the rule fallback tracks the same logic. Nothing else needs to move.

---

## API

```bash
# Add a lead and get the verdict back
curl -X POST http://localhost:5000/api/leads \
  -H "Content-Type: application/json" \
  -d '{"name":"Priya Nair","company":"Corville Logistics",
       "company_size":"51-200","industry":"Logistics",
       "current_tool":"Excel","monthly_spend":22000,
       "timeline":"This quarter","source":"Inbound demo request",
       "notes":"Paying 3% FX markup, reconciling 60+ invoices a month by hand."}'

# The call queue, already ordered
curl http://localhost:5000/api/leads

# Just the hot ones
curl "http://localhost:5000/api/leads?band=hot"
```

---

## Notes and limits

- SQLite and Flask's development server are fine for a demo or a single user. A
  real deployment wants Postgres and a WSGI server.
- There is no authentication. Do not put real customer data on a public host
  without adding it.
- Qualification is one API call per save. Scores are stored, so browsing the
  queue costs nothing.

## License

MIT — see [LICENSE](LICENSE).
