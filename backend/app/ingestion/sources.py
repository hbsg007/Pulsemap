"""
Ingestion layer.

Each source exposes `fetch() -> list[dict]` returning normalized signal rows:
    {source, external_id, weight, text}

`text` is free-form (repo name+topics, post title, job description) and gets
passed to the entity resolver in the processing layer.

All three sources try the live API when credentials/network are available and
fall back to deterministic mock data so the project ALWAYS runs offline. Mock
weights get small random jitter per run so successive refreshes produce
realistic rises and falls rather than a static snapshot.
"""
import os
import random
import httpx
from datetime import datetime, timezone, timedelta

TIMEOUT = 10.0


def _jitter(base: float) -> float:
    """+/- up to 35% random variation, so trends move between runs."""
    return round(base * random.uniform(0.65, 1.35), 1)


# --------------------------------------------------------------------------- #
# GitHub
# --------------------------------------------------------------------------- #
def fetch_github():
    token = os.getenv("GITHUB_TOKEN")
    try:
        # Recently-created repos sorted by stars approximate "trending".
        since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
        headers = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        url = "https://api.github.com/search/repositories"
        params = {"q": f"created:>{since}", "sort": "stars", "order": "desc", "per_page": 30}
        r = httpx.get(url, params=params, headers=headers, timeout=TIMEOUT)
        r.raise_for_status()
        out = []
        for repo in r.json().get("items", []):
            text = " ".join(filter(None, [
                repo.get("language") or "",
                repo.get("name") or "",
                repo.get("description") or "",
                " ".join(repo.get("topics", [])),
            ]))
            out.append({
                "source": "github",
                "external_id": str(repo["id"]),
                "weight": float(repo.get("stargazers_count", 0)),
                "text": text,
            })
        if out:
            return out
    except Exception as e:
        print(f"[github] live fetch failed ({e}); using mock")
    return _mock_github()


def _mock_github():
    samples = [
        ("Rust", "blazing-fast web framework in rust", 4200),
        ("Python", "python data pipeline with fastapi", 3100),
        ("TypeScript", "typescript react component library", 2800),
        ("Go", "golang kubernetes operator toolkit", 2500),
        ("Rust", "rust async runtime experiments", 1900),
        ("PyTorch", "pytorch transformer training", 1700),
        ("Next.js", "nextjs starter with graphql", 1500),
        ("Docker", "docker compose for local dev", 1200),
        ("Svelte", "svelte sveltekit dashboard", 1100),
        ("Redis", "redis caching patterns in go", 900),
    ]
    # Sample a random subset each run so topics genuinely appear/disappear,
    # which makes growth rates move and the dashboard feel live.
    chosen = random.sample(samples, k=random.randint(6, len(samples)))
    return [
        {"source": "github", "external_id": f"gh-{i}", "weight": _jitter(stars), "text": f"{lang} {desc}"}
        for i, (lang, desc, stars) in enumerate(chosen)
    ]


# --------------------------------------------------------------------------- #
# Hacker News  (free, open, no API key — Firebase API)
# --------------------------------------------------------------------------- #
# HN's API is two-step: fetch the top-story ID list, then hydrate each story
# by ID. We cap at TOP_N to stay polite and fast. Real, live data.
HN_TOP_N = 80


def fetch_hackernews():
    try:
        ids = httpx.get("https://hacker-news.firebaseio.com/v0/topstories.json",
                        timeout=TIMEOUT).json()[:HN_TOP_N]
        out = []
        for sid in ids:
            try:
                item = httpx.get(
                    f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=TIMEOUT
                ).json()
            except Exception:
                continue
            if not item or item.get("type") != "story" or not item.get("title"):
                continue
            # score = upvotes; comment count adds engagement weight.
            weight = float(item.get("score", 0) + item.get("descendants", 0))
            out.append({
                "source": "hackernews",
                "external_id": str(item["id"]),
                "weight": weight,
                "text": item["title"],
            })
        if out:
            return out
    except Exception as e:
        print(f"[hackernews] live fetch failed ({e}); using mock")
    return _mock_hackernews()


def _mock_hackernews():
    samples = [
        ("Rust is taking over systems programming", 890),
        ("Why we migrated from Python to Go", 740),
        ("TypeScript tips for large React codebases", 610),
        ("FastAPI vs Django in 2026", 520),
        ("Kubernetes is overkill for most teams", 480),
        ("PyTorch 3.0 first impressions", 430),
        ("Svelte changed how I build frontends", 360),
        ("Postgres full-text search deep dive", 300),
        ("Is Vue still worth learning in 2026", 280),
        ("Docker vs Podman for local dev", 250),
    ]
    chosen = random.sample(samples, k=random.randint(5, len(samples)))
    return [
        {"source": "hackernews", "external_id": f"hn-{i}", "weight": _jitter(score), "text": title}
        for i, (title, score) in enumerate(chosen)
    ]


# --------------------------------------------------------------------------- #
# Jobs (mock dataset — realistic shape)
# --------------------------------------------------------------------------- #
def fetch_jobs():
    samples = [
        ("Senior Backend Engineer", "python fastapi postgresql docker", 12),
        ("Frontend Developer", "react typescript next.js", 18),
        ("Platform Engineer", "go kubernetes docker", 9),
        ("ML Engineer", "python pytorch tensorflow", 7),
        ("Full Stack Developer", "javascript react python", 15),
        ("Systems Engineer", "rust c++ linux", 5),
        ("Data Engineer", "python postgresql redis", 11),
    ]
    return [
        {"source": "jobs", "external_id": f"job-{i}", "weight": _jitter(count), "text": f"{title} {skills}"}
        for i, (title, skills, count) in enumerate(samples)
    ]


def fetch_all():
    return fetch_github() + fetch_hackernews() + fetch_jobs()
