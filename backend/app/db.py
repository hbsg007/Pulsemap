"""
SQLite database layer for PulseMap.

Tables
------
raw_signals    : append-only source of truth. One row per (source, external_id)
                 capture. Stores the canonical skills found and a weight.
skills         : canonical technologies + alias list for entity resolution.
trends         : current standing per skill (overwritten each processing run).
trend_history  : time-series snapshots for charting trajectories.
insights       : cached AI-generated text per skill.
"""
import sqlite3
import json
import os
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = os.getenv("PULSEMAP_DB", str(Path(__file__).resolve().parent.parent / "data" / "pulsemap.db"))


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_signals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT NOT NULL,           -- 'github' | 'reddit' | 'jobs'
    external_id  TEXT NOT NULL,
    weight       REAL DEFAULT 0,          -- stars / upvotes / posting count
    entities     TEXT NOT NULL,           -- JSON array of canonical skill names
    captured_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skills (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical  TEXT UNIQUE NOT NULL,
    category   TEXT,                       -- 'language' | 'framework' | 'tool'
    aliases    TEXT                        -- JSON array
);

CREATE TABLE IF NOT EXISTS trends (
    skill_id       INTEGER PRIMARY KEY REFERENCES skills(id),
    trend_score    REAL NOT NULL,
    growth_rate    REAL,
    frequency      REAL,
    cross_platform REAL,
    direction      TEXT,                    -- 'rising' | 'falling' | 'flat'
    breakdown      TEXT,                    -- JSON {source: weighted_count} — what's driving it
    updated_at     TEXT
);

CREATE TABLE IF NOT EXISTS trend_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id    INTEGER REFERENCES skills(id),
    trend_score REAL,
    frequency   REAL,
    snapshot_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS insights (
    skill_id     INTEGER PRIMARY KEY REFERENCES skills(id),
    summary      TEXT,
    recommend    TEXT,
    generated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_history_skill_time ON trend_history (skill_id, snapshot_at DESC);
CREATE INDEX IF NOT EXISTS idx_trends_score ON trends (trend_score DESC);
"""

# Curated dictionary: canonical name -> (category, aliases). This is the entity
# resolution table. Dictionary-based on purpose — it is the biggest quality lever
# and you control it completely.
SKILL_DICTIONARY = {
    "JavaScript": ("language", ["js", "javascript", "node", "node.js", "nodejs"]),
    "TypeScript": ("language", ["ts", "typescript"]),
    "Python":     ("language", ["python", "py", "python3"]),
    "Rust":       ("language", ["rust", "rustlang"]),
    "Go":         ("language", ["go", "golang"]),
    "Java":       ("language", ["java"]),
    "C++":        ("language", ["c++", "cpp", "cplusplus"]),
    "React":      ("framework", ["react", "reactjs", "react.js"]),
    "Vue":        ("framework", ["vue", "vuejs", "vue.js"]),
    "Svelte":     ("framework", ["svelte", "sveltekit"]),
    "FastAPI":    ("framework", ["fastapi"]),
    "Django":     ("framework", ["django"]),
    "Next.js":    ("framework", ["next", "nextjs", "next.js"]),
    "Docker":     ("tool", ["docker", "containers"]),
    "Kubernetes": ("tool", ["kubernetes", "k8s"]),
    "PostgreSQL": ("tool", ["postgres", "postgresql", "psql"]),
    "Redis":      ("tool", ["redis"]),
    "GraphQL":    ("tool", ["graphql"]),
    "TensorFlow": ("tool", ["tensorflow", "tf"]),
    "PyTorch":    ("tool", ["pytorch", "torch"]),
    "Linux":      ("tool", ["linux", "kernel"]),
    "AWS":        ("tool", ["aws", "amazon web services"]),
    "Swift":      ("language", ["swift", "swiftui"]),
    "Ruby":       ("language", ["ruby", "rails"]),
    "C":          ("language", ["c language", "c programming"]),
    "WebAssembly":("tool", ["webassembly", "wasm"]),
    "Zig":        ("language", ["zig", "ziglang"]),
}


def init_db(seed: bool = True):
    """Create tables and (optionally) load the skill dictionary + sample signals."""
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    conn.executescript(SCHEMA)

    # Seed the skills dictionary (idempotent).
    for canonical, (category, aliases) in SKILL_DICTIONARY.items():
        conn.execute(
            "INSERT OR IGNORE INTO skills (canonical, category, aliases) VALUES (?,?,?)",
            (canonical, category, json.dumps(aliases)),
        )
    conn.commit()
    conn.close()


def alias_lookup():
    """Return {alias_lowercase: canonical} for entity resolution."""
    conn = get_conn()
    rows = conn.execute("SELECT canonical, aliases FROM skills").fetchall()
    conn.close()
    table = {}
    for r in rows:
        table[r["canonical"].lower()] = r["canonical"]
        for a in json.loads(r["aliases"] or "[]"):
            table[a.lower()] = r["canonical"]
    return table


def now_iso():
    return datetime.now(timezone.utc).isoformat()
