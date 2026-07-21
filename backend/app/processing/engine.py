"""
Signal processing engine.

Pipeline:
  1. resolve_entities  : map free text -> canonical skills via the alias table
  2. write_signals     : persist normalized rows into raw_signals
  3. compute_trends    : aggregate, score, and write trends + trend_history

Trend Score
-----------
  TrendScore(s) = w_g * GrowthRate(s)
                + w_f * log(1 + Frequency(s))
                + w_x * CrossPlatform(s)

  GrowthRate    = (freq_now - freq_prev) / (freq_prev + k)
  Frequency     = weighted mention count this run
  CrossPlatform = (# distinct sources mentioning s) / 3

Weights favor growth (the product is about what's *rising*); cross-platform
breaks ties. Raw components are stored so weights can change without re-ingest.
"""
import json
import math
from ..db import get_conn, alias_lookup, now_iso

W_GROWTH, W_FREQ, W_CROSS = 0.5, 0.3, 0.2
K_SMOOTH = 5.0


def resolve_entities(text: str, table: dict) -> list[str]:
    """Return canonical skills found in text. Word-boundary-ish tokenization."""
    found = set()
    lowered = f" {text.lower()} "
    for alias, canonical in table.items():
        # surround alias with non-alnum guards to avoid 'go' matching 'google'
        needle = alias.lower()
        idx = lowered.find(needle)
        while idx != -1:
            before = lowered[idx - 1]
            after = lowered[idx + len(needle)]
            if not before.isalnum() and not after.isalnum():
                found.add(canonical)
                break
            idx = lowered.find(needle, idx + 1)
    return sorted(found)


def write_signals(rows: list[dict]):
    table = alias_lookup()
    conn = get_conn()
    ts = now_iso()
    inserted = 0
    for row in rows:
        entities = resolve_entities(row["text"], table)
        if not entities:
            continue
        conn.execute(
            "INSERT INTO raw_signals (source, external_id, weight, entities, captured_at) VALUES (?,?,?,?,?)",
            (row["source"], row["external_id"], row["weight"], json.dumps(entities), ts),
        )
        inserted += 1
    conn.commit()
    conn.close()
    return inserted


def _previous_frequency(conn, skill_id):
    row = conn.execute(
        "SELECT frequency FROM trend_history WHERE skill_id=? ORDER BY snapshot_at DESC LIMIT 1",
        (skill_id,),
    ).fetchone()
    return row["frequency"] if row else 0.0


def compute_trends():
    """Aggregate the latest raw_signals into scored trends."""
    conn = get_conn()
    skills = {r["canonical"]: r["id"] for r in conn.execute("SELECT id, canonical FROM skills")}

    # Aggregate weighted frequency + which sources mentioned each skill,
    # using only the most recent capture batch.
    latest = conn.execute("SELECT MAX(captured_at) AS t FROM raw_signals").fetchone()["t"]
    if latest is None:
        conn.close()
        return 0
    rows = conn.execute(
        "SELECT source, weight, entities FROM raw_signals WHERE captured_at = ?", (latest,)
    ).fetchall()

    freq = {}        # canonical -> weighted count
    sources = {}     # canonical -> set of sources
    breakdown = {}   # canonical -> {source: weighted count} — drives the "why" analyzer
    for r in rows:
        contribution = 1.0 + math.log1p(r["weight"])
        for ent in json.loads(r["entities"]):
            freq[ent] = freq.get(ent, 0.0) + contribution
            sources.setdefault(ent, set()).add(r["source"])
            breakdown.setdefault(ent, {})
            breakdown[ent][r["source"]] = round(breakdown[ent].get(r["source"], 0.0) + contribution, 2)

    ts = now_iso()
    written = 0
    for canonical, frequency in freq.items():
        skill_id = skills.get(canonical)
        if skill_id is None:
            continue
        prev = _previous_frequency(conn, skill_id)
        growth = (frequency - prev) / (prev + K_SMOOTH)
        cross = len(sources.get(canonical, set())) / 3.0
        score = (W_GROWTH * growth) + (W_FREQ * math.log1p(frequency)) + (W_CROSS * cross)
        score = round(score * 10, 2)  # scale to a friendlier 0-100ish range
        direction = "rising" if growth > 0.05 else ("falling" if growth < -0.05 else "flat")

        conn.execute(
            """INSERT INTO trends (skill_id, trend_score, growth_rate, frequency, cross_platform, direction, breakdown, updated_at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(skill_id) DO UPDATE SET
                 trend_score=excluded.trend_score, growth_rate=excluded.growth_rate,
                 frequency=excluded.frequency, cross_platform=excluded.cross_platform,
                 direction=excluded.direction, breakdown=excluded.breakdown, updated_at=excluded.updated_at""",
            (skill_id, score, round(growth, 4), round(frequency, 2), round(cross, 2), direction,
             json.dumps(breakdown.get(canonical, {})), ts),
        )
        conn.execute(
            "INSERT INTO trend_history (skill_id, trend_score, frequency, snapshot_at) VALUES (?,?,?,?)",
            (skill_id, score, round(frequency, 2), ts),
        )
        written += 1

    conn.commit()
    conn.close()
    return written


def run_pipeline(rows):
    inserted = write_signals(rows)
    scored = compute_trends()
    return {"signals_ingested": inserted, "skills_scored": scored}
