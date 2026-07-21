"""
AI insight layer.

This is NOT a chatbot. It receives a STRUCTURED fact sheet (the numbers the
processing engine already computed) and returns a short data-grounded summary
plus a learning recommendation.

Uses the OpenAI API when OPENAI_API_KEY is set; otherwise falls back to a
deterministic template that reads the same structured fields, so insights work
fully offline.
"""
import os
import json
import httpx
from ..db import get_conn, now_iso

TIMEOUT = 20.0


def _fact_sheet(conn, skill_id):
    row = conn.execute(
        """SELECT s.canonical, s.category, t.trend_score, t.growth_rate,
                  t.frequency, t.cross_platform, t.direction, t.breakdown
           FROM trends t JOIN skills s ON s.id = t.skill_id
           WHERE t.skill_id = ?""",
        (skill_id,),
    ).fetchone()
    if not row:
        return None
    facts = dict(row)
    breakdown = json.loads(facts.pop("breakdown") or "{}")
    facts["source_breakdown"] = breakdown
    # Identify the dominant driver — this is what turns a summary into analysis.
    if breakdown:
        top_source = max(breakdown, key=breakdown.get)
        total = sum(breakdown.values()) or 1
        facts["dominant_source"] = top_source
        facts["dominant_share"] = round(breakdown[top_source] / total, 2)
    else:
        facts["dominant_source"] = None
        facts["dominant_share"] = 0
    return facts


def _llm_summary(facts: dict) -> dict:
    """Call OpenAI with the structured facts. Returns {summary, recommend}."""
    key = os.getenv("OPENAI_API_KEY")
    prompt = (
        "You are a tech-trend analyst. Using ONLY the structured data below, "
        "explain the CAUSE of this skill's movement in 2 sentences: name which "
        "source is driving it (GitHub repo activity, Reddit discussion, or job "
        "demand) based on source_breakdown and dominant_source, and what that "
        "implies. Then give a 1-sentence learning recommendation. Do not invent facts.\n\n"
        f"DATA: {json.dumps(facts)}\n\n"
        'Respond as JSON: {"summary": "...", "recommend": "..."}'
    )
    r = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "response_format": {"type": "json_object"},
        },
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    parsed = json.loads(content)
    return {"summary": parsed["summary"], "recommend": parsed["recommend"]}


def _mock_summary(facts: dict) -> dict:
    """Deterministic, data-grounded CAUSAL analysis. Reads the structured
    breakdown to name what's actually driving the movement — not just a summary."""
    name = facts["canonical"]
    direction = facts["direction"]
    cross = int(round(facts["cross_platform"] * 3))
    growth_pct = round(facts["growth_rate"] * 100)
    dom = facts.get("dominant_source")
    share = int(round(facts.get("dominant_share", 0) * 100))

    driver_phrase = {
        "github": "GitHub repository activity",
        "reddit": "Reddit community discussion",
        "jobs": "hiring demand in job postings",
    }.get(dom, "cross-platform signals")

    move = {"rising": "gaining momentum", "falling": "cooling off", "flat": "holding steady"}[direction]

    # First sentence: the cause. Second: the cross-platform context.
    summary = (
        f"{name} is {move} ({growth_pct:+d}% vs the previous window), driven mainly by "
        f"{driver_phrase} ({share}% of its signal). "
    )
    if cross >= 2:
        summary += f"The movement shows up across {cross} of 3 sources, so it reflects broad interest rather than a single-platform spike."
    else:
        summary += f"It currently appears on only {cross} source, so treat this as an early or narrow signal."

    if direction == "rising":
        if dom == "jobs":
            recommend = f"High priority — {name} is rising on real hiring demand, the signal that matters most for getting hired."
        else:
            recommend = f"Worth learning now — {name} is trending up, led by {driver_phrase}."
    elif direction == "falling":
        recommend = f"Lower priority — {name} momentum is fading; learn it only if your target roles still list it."
    else:
        recommend = f"{name} is stable and well-established; a safe, non-urgent skill to pick up."
    return {"summary": summary, "recommend": recommend}


def generate_insight(skill_id: int, force: bool = False) -> dict:
    conn = get_conn()
    if not force:
        cached = conn.execute("SELECT summary, recommend FROM insights WHERE skill_id=?", (skill_id,)).fetchone()
        if cached:
            conn.close()
            return {"summary": cached["summary"], "recommend": cached["recommend"], "cached": True}

    facts = _fact_sheet(conn, skill_id)
    if not facts:
        conn.close()
        return {"error": "no trend data for skill"}

    try:
        result = _llm_summary(facts) if os.getenv("OPENAI_API_KEY") else _mock_summary(facts)
        source = "openai" if os.getenv("OPENAI_API_KEY") else "mock"
    except Exception as e:
        print(f"[ai] LLM call failed ({e}); using mock")
        result = _mock_summary(facts)
        source = "mock-fallback"

    conn.execute(
        """INSERT INTO insights (skill_id, summary, recommend, generated_at) VALUES (?,?,?,?)
           ON CONFLICT(skill_id) DO UPDATE SET
             summary=excluded.summary, recommend=excluded.recommend, generated_at=excluded.generated_at""",
        (skill_id, result["summary"], result["recommend"], now_iso()),
    )
    conn.commit()
    conn.close()
    return {**result, "source": source, "cached": False}


def generate_all_insights():
    conn = get_conn()
    ids = [r["skill_id"] for r in conn.execute("SELECT skill_id FROM trends")]
    conn.close()
    for sid in ids:
        generate_insight(sid, force=True)
    return len(ids)
