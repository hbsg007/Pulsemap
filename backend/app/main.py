"""
PulseMap API.

Routes
------
GET  /trends            top trending skills (filter by direction)
GET  /skills/{name}     one skill: current standing + history
GET  /insights          AI insight for all scored skills
POST /refresh           run ingestion + processing + insight generation
GET  /health            liveness
"""
import json
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .db import init_db, get_conn
from .ingestion.sources import fetch_all
from .processing.engine import run_pipeline
from .ai.insights import generate_insight, generate_all_insights

app = FastAPI(title="PulseMap API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    init_db(seed=True)
    # Auto-run one pipeline pass on boot so the dashboard is never empty.
    conn = get_conn()
    has_trends = conn.execute("SELECT COUNT(*) AS c FROM trends").fetchone()["c"]
    conn.close()
    if not has_trends:
        run_pipeline(fetch_all())
        generate_all_insights()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/trends")
def get_trends(
    limit: int = Query(20, ge=1, le=100),
    direction: str | None = Query(None, regex="^(rising|falling|flat)$"),
):
    conn = get_conn()
    sql = """SELECT s.canonical AS skill, s.category, t.trend_score, t.growth_rate,
                    t.frequency, t.cross_platform, t.direction
             FROM trends t JOIN skills s ON s.id = t.skill_id"""
    params = []
    if direction:
        sql += " WHERE t.direction = ?"
        params.append(direction)
    sql += " ORDER BY t.trend_score DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return {"count": len(rows), "trends": rows}


@app.get("/skills/{name}")
def get_skill(name: str):
    conn = get_conn()
    skill = conn.execute(
        "SELECT id, canonical, category FROM skills WHERE LOWER(canonical)=LOWER(?)", (name,)
    ).fetchone()
    if not skill:
        conn.close()
        raise HTTPException(status_code=404, detail="skill not found")
    trend = conn.execute(
        """SELECT trend_score, growth_rate, frequency, cross_platform, direction, updated_at
           FROM trends WHERE skill_id=?""", (skill["id"],)
    ).fetchone()
    history = [
        dict(r) for r in conn.execute(
            "SELECT trend_score, frequency, snapshot_at FROM trend_history WHERE skill_id=? ORDER BY snapshot_at ASC",
            (skill["id"],),
        ).fetchall()
    ]
    conn.close()
    return {
        "skill": skill["canonical"],
        "category": skill["category"],
        "current": dict(trend) if trend else None,
        "history": history,
    }


@app.get("/insights")
def get_insights():
    conn = get_conn()
    rows = conn.execute(
        """SELECT s.canonical AS skill, i.summary, i.recommend, i.generated_at
           FROM insights i JOIN skills s ON s.id = i.skill_id
           JOIN trends t ON t.skill_id = i.skill_id
           ORDER BY t.trend_score DESC"""
    ).fetchall()
    conn.close()
    return {"insights": [dict(r) for r in rows]}


@app.get("/stats")
def get_stats():
    """Summary KPIs for the dashboard header."""
    conn = get_conn()
    total_signals = conn.execute("SELECT COUNT(*) AS c FROM raw_signals").fetchone()["c"]
    tracked = conn.execute("SELECT COUNT(*) AS c FROM trends").fetchone()["c"]
    rising = conn.execute("SELECT COUNT(*) AS c FROM trends WHERE direction='rising'").fetchone()["c"]
    falling = conn.execute("SELECT COUNT(*) AS c FROM trends WHERE direction='falling'").fetchone()["c"]
    top = conn.execute(
        "SELECT s.canonical AS skill, t.trend_score FROM trends t JOIN skills s ON s.id=t.skill_id ORDER BY t.trend_score DESC LIMIT 1"
    ).fetchone()
    last = conn.execute("SELECT MAX(updated_at) AS t FROM trends").fetchone()["t"]
    conn.close()
    return {
        "total_signals": total_signals,
        "tracked_skills": tracked,
        "rising": rising,
        "falling": falling,
        "top_skill": dict(top) if top else None,
        "last_updated": last,
    }


@app.get("/sources")
def get_sources():
    """How many signals came from each source in the latest run — proves the
    cross-platform claim and powers a breakdown chart."""
    conn = get_conn()
    latest = conn.execute("SELECT MAX(captured_at) AS t FROM raw_signals").fetchone()["t"]
    rows = conn.execute(
        "SELECT source, COUNT(*) AS count, SUM(weight) AS total_weight FROM raw_signals WHERE captured_at=? GROUP BY source",
        (latest,),
    ).fetchall()
    conn.close()
    return {"sources": [dict(r) for r in rows]}


@app.get("/skills/{name}/card")
def get_skill_card(name: str):
    """Rich detail card: standing, source breakdown, history, AI insight, and
    related skills (co-occurrence — skills seen in the same signals)."""
    conn = get_conn()
    skill = conn.execute(
        "SELECT id, canonical, category FROM skills WHERE LOWER(canonical)=LOWER(?)", (name,)
    ).fetchone()
    if not skill:
        conn.close()
        raise HTTPException(status_code=404, detail="skill not found")
    sid = skill["id"]

    trend = conn.execute(
        "SELECT trend_score, growth_rate, frequency, cross_platform, direction, breakdown, updated_at FROM trends WHERE skill_id=?",
        (sid,),
    ).fetchone()
    history = [
        dict(r) for r in conn.execute(
            "SELECT trend_score, snapshot_at FROM trend_history WHERE skill_id=? ORDER BY snapshot_at ASC", (sid,)
        ).fetchall()
    ]

    # Related skills: find raw_signals mentioning this skill, count co-mentions.
    import json as _json
    latest = conn.execute("SELECT MAX(captured_at) AS t FROM raw_signals").fetchone()["t"]
    rows = conn.execute("SELECT entities FROM raw_signals WHERE captured_at=?", (latest,)).fetchall()
    co = {}
    for r in rows:
        ents = _json.loads(r["entities"])
        if skill["canonical"] in ents:
            for e in ents:
                if e != skill["canonical"]:
                    co[e] = co.get(e, 0) + 1
    related = sorted(co.items(), key=lambda kv: kv[1], reverse=True)[:5]

    insight = conn.execute("SELECT summary, recommend FROM insights WHERE skill_id=?", (sid,)).fetchone()
    conn.close()

    trend_d = dict(trend) if trend else None
    if trend_d and trend_d.get("breakdown"):
        trend_d["breakdown"] = _json.loads(trend_d["breakdown"])

    return {
        "skill": skill["canonical"],
        "category": skill["category"],
        "current": trend_d,
        "history": history,
        "related": [{"skill": s, "co_mentions": c} for s, c in related],
        "insight": dict(insight) if insight else None,
    }


@app.post("/refresh")
def refresh():
    result = run_pipeline(fetch_all())
    count = generate_all_insights()
    return {"status": "refreshed", **result, "insights_generated": count}
