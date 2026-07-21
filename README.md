# PulseMap — Real-Time Skill & Tech Trend Signal Engine

PulseMap ingests signals from **GitHub**, **Hacker News**, and a **job-postings dataset**, resolves them to canonical technologies, scores momentum with a cross-platform **Trend Score**, and serves a real-time dashboard with AI-generated insights.

It runs **fully offline** out of the box: every data source falls back to realistic mock data when API credentials aren't set, and the AI layer falls back to a deterministic data-grounded analyzer when no OpenAI key is present.

```
GitHub / Reddit / Jobs  ──►  raw_signals  ──►  Trend Score engine  ──►  trends + history
                                                                          │
                                              AI insight layer  ◄─────────┤
                                                                          ▼
                                                            FastAPI  ──►  React dashboard
```

**Stack:** FastAPI + SQLite (backend) · React + Vite + Recharts (frontend).

---

## Project structure

```
pulsemap/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app + routes
│   │   ├── db.py                   # SQLite schema, skill dictionary, seeding
│   │   ├── ingestion/sources.py    # GitHub / Reddit / Jobs fetchers (live + mock)
│   │   ├── processing/engine.py    # entity resolution + Trend Score
│   │   └── ai/insights.py          # OpenAI insight layer + mock fallback
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── App.jsx                  # dashboard: heatmap, movers, chart, insights
    │   ├── main.jsx
    │   └── index.css
    ├── vite.config.js               # proxies /api -> :8000
    └── package.json
```

---

## Setup

### 1. Backend (terminal 1)

```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

On first boot it creates `data/pulsemap.db`, seeds the skill dictionary, runs one ingestion+scoring pass, and generates insights — so the dashboard has data immediately. API is at `http://localhost:8000`.

### 2. Frontend (terminal 2)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to the backend, so no CORS config is needed in dev.

### 3. Environment variables (optional — for live data)

Copy `backend/.env.example` to `backend/.env` and fill any of:

| Variable | Effect if set |
|---|---|
| `GITHUB_TOKEN` | Higher GitHub rate limits (public search works without it) |
| `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` | Live Reddit data instead of mock |
| `OPENAI_API_KEY` | LLM-written insights instead of the deterministic analyzer |

Leave them blank and everything still runs on realistic mock data.

---

## API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/trends?limit=20&direction=rising` | Top skills by Trend Score |
| GET | `/skills/{name}` | One skill: current standing + time-series history |
| GET | `/insights` | AI insight (summary + recommendation) per skill |
| POST | `/refresh` | Re-run ingestion → scoring → insights |
| GET | `/health` | Liveness check |

Example:
```bash
curl localhost:8000/trends?limit=5
curl localhost:8000/skills/Python
curl -X POST localhost:8000/refresh
```

---

## Trend Score

```
TrendScore(s) = w_g · GrowthRate(s) + w_f · log(1 + Frequency(s)) + w_x · CrossPlatform(s)

GrowthRate    = (freq_now − freq_prev) / (freq_prev + k)     # k=5 smooths new entrants
Frequency     = Σ (1 + log(1 + weight))  over mentions       # weight = stars/upvotes/postings
CrossPlatform = (# distinct sources mentioning s) / 3
```

Default weights `w_g=0.5, w_f=0.3, w_x=0.2`. Growth is weighted highest because the product is about what's *rising*; cross-platform presence breaks ties. All raw components are stored in `trends`, so weights can be retuned without re-ingesting.

---

## Database

| Table | Purpose |
|---|---|
| `raw_signals` | Append-only normalized signals (source, weight, resolved entities) |
| `skills` | Canonical technologies + alias list for entity resolution |
| `trends` | Current standing per skill (overwritten each run) |
| `trend_history` | Time-series snapshots for charting |
| `insights` | Cached AI text per skill |

---

## The AI layer is not a chatbot

It receives a **structured fact sheet** (the numbers the engine already computed — score, growth, source breakdown) and returns a 2-sentence, data-grounded explanation plus a learning recommendation. With no OpenAI key it uses a deterministic analyzer that reads the same structured fields, so behavior is consistent and free to run.

---

## Deploy (free tier)

- **Frontend** → Vercel (point it at `frontend/`, set the API base URL).
- **Backend** → Render / Railway free web service; add a cron hitting `/refresh`.
- **DB** → SQLite file works for a single instance; swap to Render/Neon Postgres for multi-instance.
