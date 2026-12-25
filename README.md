# MovieFlix

A fast, full-stack movie discovery and recommendation platform combining **FastAPI**, a **pure-NumPy multi-field TF-IDF + Bayesian quality engine**, and **live TMDB API enrichment**, deployed on **Vercel** (Mumbai `bom1`, Fluid Compute + Edge CDN).

**Live App:** https://movieflix-mu-fawn.vercel.app

---

## System Architecture

```mermaid
flowchart TB
    User["Browser (Desktop / Mobile)"]
    CDN["Vercel Edge CDN (bom1)\nStatic Assets (1 yr immutable)\nAPI Cache (s-maxage + SWR)"]
    SPA["Zero-Build Web SPA (public/)\nindex.html · styles.css · app.js\nlocalStorage Instant Paint · Hover Prefetch"]
    API["FastAPI Backend (main.py)\nFluid Compute · Python 3.12\nPooled httpx + TTL LRU Cache"]
    Engine["Pure-NumPy Engine (engine.py)\nLazy float16 Loading · CSC Dot Product\nOn-the-Fly Live Vectorization"]
    Artifacts["Compact Artifacts (21.33 MB)\ncatalog.json.gz (9.78 MB)\ntfidf_index.npz (11.07 MB)\nvocab.json.gz (0.48 MB)"]
    TMDB["TMDB API v3\nTrending · Search · Discover\nCredits · Videos · Keywords\nCollections · Watch Providers"]
    IMG["TMDB Image CDN\nimage.tmdb.org (w342 / w500 / w1280)"]

    User --> CDN
    CDN --> SPA
    SPA -->|"REST /api/* (5-min client cache)"| CDN
    CDN -->|"Cache MISS"| API
    API --> Engine
    Engine --> Artifacts
    API -->|"Parallel pooled requests + retry"| TMDB
    SPA -->|"Lazy posters + auto-heal /api/poster/{id}"| IMG
```

### Layer Breakdown

| Layer | File(s) | Responsibility |
| --- | --- | --- |
| **Presentation** | `public/index.html`, `public/styles.css`, `public/app.js`, `public/favicon.svg` | Responsive movie browser with keyboard search, a featured carousel, on-demand categories, and a local watchlist. Press `/` to search, use the arrow keys to highlight a movie, and press Enter to open it. Enter without a selection shows all matches. |
| **Edge & Hosting** | `vercel.json`, `pyproject.toml`, `.vercelignore` | Routes static files from `public/` straight to Vercel CDN (`immutable` 1 yr with `?v=5.0`). Runs `main:app` in `bom1` (Mumbai) with `maxDuration: 30s` and excludes raw CSV/notebooks/tests from the function bundle. |
| **API Gateway** | `main.py` | FastAPI v4.0 service with security headers, Edge `Cache-Control` policies, loop-safe pooled `httpx.AsyncClient` (`timeout=6s/3s`, `max_keepalive=20`, 1 retry on transient resets), bounded `TTLCache(512, 900s)`, parallel TMDB fan-out, and legacy compatibility routes. |
| **ML Engine** | `engine.py` | Zero `pandas`/`scipy`/`sklearn`/`pickle` runtime engine. Lazy-loads catalog metadata independently of the sparse TF-IDF index, keeps `float16` arrays in RAM, computes pure-NumPy CSC cosine similarity in **~1–11 ms**, and vectorizes live post-2017 TMDB releases on the fly. |
| **Offline Build** | `scripts/build_artifacts.py`, `movies_metadata.csv` | Cleans, deduplicates by `tmdb_id` (`vote_count DESC, popularity DESC`), builds weighted multi-field TF-IDF blocks, computes Bayesian weighted ratings, and exports version-independent `.json.gz` / `.npz` artifacts. |

---

## Recommendation Pipeline (Old + New Movies)

```mermaid
flowchart LR
    Seed["Seed Input\n(Movie ID, Mood Text,\nor 2–4 Movie Blend)"]
    Check{"In 45,421-movie\ncatalog?"}
    LocalVec["Load precomputed\nCSR sparse vector"]
    LiveVec["Fetch TMDB metadata\n(keywords, genres, studios,\ncollection) & vectorize live"]
    PoolA["Score 45,421 catalog movies\nPure-NumPy CSC dot product (~2 ms)"]
    PoolB["Fetch live TMDB candidates\n/recommendations · /similar · /discover\n(parallel asyncio.gather)"]
    ScoreB["Vectorize & score each\nlive candidate on the fly"]
    Merge["Merge, deduplicate, apply\nfilters + Bayesian quality +\nfranchise boost + explainability"]
    Out["Ranked Results\nmatch % · shared keywords\nshared studios · Same Series"]

    Seed --> Check
    Check -->|Yes| LocalVec
    Check -->|No (2018–2026+)| LiveVec
    LocalVec --> PoolA
    LiveVec --> PoolA
    LocalVec --> PoolB
    LiveVec --> PoolB
    PoolB --> ScoreB
    PoolA --> Merge
    ScoreB --> Merge
    Merge --> Out
```

### Feature Representation & Scoring Formula

Each movie is represented as an L2-normalized sparse vector across **3 separate blocks** (50,020 total terms, preventing noisy cross-field bigrams):

| Block | Fields | Weight | Details |
| --- | --- | ---: | --- |
| **Plot** | Title + cleaned Collection name + Tagline + Overview (+ TMDB keywords for live movies) | `0.88` | 45,000 unigrams & bigrams, `sublinear_tf=True`, `min_df=2`, English stop words + field separator `zzzsep` |
| **Genres** | Atomic `genre_<name>` tokens | `0.36` | Exact genre tags (no cross-boundary bigrams) |
| **Metadata** | Atomic `studio_<name>` (top 3 production companies) | `0.30` | Captures studio tone (e.g., Pixar, Syncopy, Legendary) |

**Hybrid ranking score**:

```text
WR         = (v / (v + m)) * R + (m / (v + m)) * C     (C = 6.00, m = 178.0)
hybrid     = (1 - w_q) * cosine_sim + w_q * WR_norm + franchise_boost
```

- `w_q`: user-tunable slider (`0.00` = closer story match ↔ `0.50` = higher-rated picks).
- `franchise_boost`: `+0.20` when candidate shares the same collection/series.
- **Explainability**: returns `match_percent`, `same_franchise`, `shared_genres`, `shared_keywords`, and `shared_studios`.
- **Blend / Personalization**: averages L2-normalized seed vectors (top 140 terms) for both **Movie Mixer** (2–4 films) and **Because You Liked** (liked library in `localStorage`).

---

## Complete API Reference

| Method | Endpoint | Purpose | Edge Cache (`s-maxage`) |
| --- | --- | --- | --- |
| `GET` | `/api/health` (alias `/health`) | Service status, index size, load time, TMDB status | `1800s` |
| `GET` | `/api/meta` | Genres, top languages, year bounds, mood presets (no index unpack) | `86400s` |
| `GET` | `/api/stats` | Dataset summary: genre, decade, language, and franchise counts | `86400s` |
| `GET` | `/api/home` (alias `/home`) | Live TMDB feeds (`trending`, `popular`, `top_rated`, `now_playing`, `upcoming`) + local presets (`hidden_gems`, `classics`, `blockbusters`) | `3600s` |
| `GET` | `/api/browse` | Filtered discovery via TMDB `/discover/movie` (or catalog fallback) with `preset`, `genres`, `min_rating`, `year_min`, `year_max`, `language`, `max_runtime`, `sort_by`, `offset`, `limit` | `3600s` |
| `GET` | `/api/search` | Live TMDB-first search (skips 45k catalog unpack when TMDB fills `limit`), falls back/merges local catalog | `3600s` |
| `GET` | `/api/movie/{tmdb_id}` (alias `/movie/id/{tmdb_id}`) | Enriched details (`?region=IN` auto-detected): cast, director, YouTube trailer, keywords, studios, live `/collection/{id}` parts, watch providers | `3600s` |
| `GET` | `/api/poster/{tmdb_id}` | `302` redirect to live TMDB poster (`w185`/`w342`/`w500`) to auto-heal dead legacy 2017 paths | `604800s` |
| `GET` | `/api/recommend/similar` | Parallel catalog + live TMDB similarity scoring with `tmdb_id`/`title`, `top_n`, `quality_weight`, `include_new`, and filters | `3600s` |
| `GET` | `/api/recommend/mood` | Natural-language plot/vibe search + TMDB genre inference blending new and catalog titles | `3600s` |
| `POST` | `/api/recommend/blend` | Centroid blending of 1–25 `tmdb_ids` (supports both old and post-2017 movies) | — |
| `GET` | `/api/recommend/genre` (alias `/recommend/genre`) | Popular picks in the movie's primary genre | `3600s` |
| `GET` | `/api/compare` | Side-by-side comparison of 2–3 movies with live pairwise TF-IDF similarity % and shared keywords | `3600s` |
| `GET` | `/api/surprise` | Random high-rated gem picker with optional `genre`, `min_rating`, `year_min`, `year_max` | `no-store` |
| `GET` | `/tmdb/search`, `/recommend/tfidf`, `/movie/search` | Legacy compatibility routes | `3600s` |

---

## Caching & Performance Strategy

1. The **browser** shows the last Trending feed from `localStorage` while refreshing it. It reuses GET responses for five minutes and shares in-flight requests. Hovering for 300 ms preloads movie details unless data saving is enabled. Opening a movie loads recommendations in parallel with details. Loading more movies appends cards without rebuilding earlier results.
2. **Edge CDN Layer (`bom1` Mumbai)**: `Cache-Control` with `s-maxage` + `stale-while-revalidate` serves repeat API reads in **~104–153 ms** without invoking Python or TMDB.
3. **Function Layer**: Lazy catalog vs. index loading, `float16` sparse matrices in RAM, pooled loop-safe `httpx.AsyncClient`, bounded `TTLCache(512, 900s)`, parallel `asyncio.gather` calls, and skipping the 45k catalog scan when TMDB already fills search results.

### Verified Live Benchmarks (`movieflix-mu-fawn.vercel.app`, `bom1`)

| Endpoint | Cache `MISS` | Cache `HIT` (Edge) |
| --- | ---: | ---: |
| `GET /` · `styles.css` · `app.js` | `551–598 ms` | `108–142 ms` |
| `GET /api/home?category=popular&limit=20` | `124.7 ms` | `153.1 ms` |
| `GET /api/home?category=trending&limit=20` | `363.6 ms` | `117.0 ms` |
| `GET /api/recommend/mood` | `469.3 ms` | `131.0 ms` |
| `GET /api/movie/1003596` | `638.9 ms` | `104.2 ms` |
| `GET /api/recommend/similar` | `1612.1 ms` *(1st cold unpack)* | `115.6 ms` |

---

## Features

- **Discover** — Live Trending, Popular, Top Rated, In Theaters Now, Coming Soon, plus Hidden Gems, Classics, and Biggest Box Office Hits with Genre, Language, Era (`2020s` back to pre-1970), Min Rating, Max Runtime, and Sort filters.
- **Find By Mood** — Natural-language vibe/plot search with 8 curated presets and a *Closer Vibe ↔ Critics’ Picks* slider.
- **Movie Mixer** — Combine 2–4 classic or new movies to discover films bridging their themes and tone.
- **Because You Liked** — Personalized shelf driven by liked movies saved in `localStorage` (with Save Backup / Restore List JSON).
- **Movie Details Modal** — Backdrop, tagline, rating/votes, runtime, budget/box office, embedded `youtube-nocookie.com` trailer, cast & director, live franchise collection shelf, IMDb link, and shareable `?movie=<tmdb_id>` URLs.
- **Clickable Where to Watch** — Auto-detected region (`IN`, `US`, `GB`, etc.), deduplicated Stream / Rent / Buy links to Netflix, Prime Video, Disney+ / JioHotstar, Apple TV, Google Play Movies, YouTube, Hulu, Max, Paramount+, Peacock, Fandango At Home, SonyLIV, ZEE5, MUBI, and Crunchyroll, plus **All options ↗**.
- **Side-by-Side Compare** — Compare 2–3 movies across stats and exact pairwise similarity %.
- **Cinema at a Glance** — Visual charts for genres, decades, languages, and largest film series.
- **Surprise Me & Keyboard Shortcuts** — Random acclaimed gem picker; `/` focuses search, `Esc` closes modals.

---

## Key Engineering Fixes Completed

- **56.6% index misalignment fixed** — Legacy `indices.pkl` mapped titles to pre-reset DataFrame indices (`0..45452`) while `tfidf_matrix.pkl` was positional (`0..45446`), causing **25,712 / 45,447 movies** to match the wrong film and 6 titles to raise `IndexError`.
- **Duplicate-title overwrites fixed** — 3,170 duplicate titles resolved canonically by `(vote_count DESC, popularity DESC)` and exact `tmdb_id` lookup.
- **Artifact size cut (`54.3 MB → 21.3 MB`)** — Replaced legacy pickles (`df.pkl`, `indices.pkl`, `tfidf.pkl`, `tfidf_matrix.pkl`) with compressed, pickle-free `.json.gz`/`.npz` files; removed `pandas`, `scipy`, `scikit-learn`, `pyarrow`, and `streamlit` from production runtime.
- **Broken 2017 posters eliminated** — Switched franchise shelves to live TMDB `/collection/{id}` and added `/api/poster/{id}` `onerror` auto-healing.
- **Consumer-friendly UI** — Stripped all ML/engineering jargon, removed noisy corner badges, shifted to a restrained minimal obsidian palette (`#0c0c0f` / `#c92a2a` / `#d6b667` / `#8ab8a4`), and styled thin dark scrollbars.

---

## Project Structure

```text
├── main.py                    # FastAPI API, TMDB client, caching, static serving
├── engine.py                  # Pure-NumPy recommendation & live vector engine
├── artifacts/                 # Compact runtime index (21.33 MB, pickle-free)
│   ├── catalog.json.gz        # 45,421 movies metadata + precomputed stats
│   ├── tfidf_index.npz        # CSR + CSC float16/uint16 sparse matrices
│   └── vocab.json.gz          # 50,020-term vocabulary + stop words
├── public/                    # Zero-build responsive SPA (CDN-promoted on Vercel)
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── favicon.svg
├── scripts/build_artifacts.py # Rebuilds artifacts/ from movies_metadata.csv
├── tests/test_app.py          # 11 engine + local/live API tests
├── pyproject.toml             # Vercel FastAPI entrypoint & static config
├── vercel.json                # excludeFiles, maxDuration, immutable headers
├── .vercelignore              # Excludes raw CSV, notebooks, tests, .env
├── .env.example               # Environment variable template
├── requirements.txt           # Lean Vercel runtime dependencies
└── requirements-local.txt     # Extra deps for rebuilding artifacts from CSV
```

---

## Environment Variables

| Variable | Required | Where | Purpose |
| --- | --- | --- | --- |
| `TMDB_API_KEY` | Optional (recommended) | `.env` locally / Vercel Secret (`Production` & `Preview`) | Enables live new releases, trailers, cast, live collections, watch providers, and on-the-fly match scoring. Without it, the app gracefully runs on the 45k catalog. |

---

## Local Development & Testing

```bash
# 1. Install lean runtime dependencies
pip install -r requirements.txt

# 2. Configure optional TMDB key
cp .env.example .env

# 3. Start API + web UI at http://127.0.0.1:8000
uvicorn main:app --reload

# 4. Run verification test suite (11 tests)
python -m unittest discover -s tests -v
```

To rebuild `artifacts/` from `movies_metadata.csv`:

```bash
pip install -r requirements-local.txt
python scripts/build_artifacts.py
```

---

## Deployment (Vercel)

1. Connected directly to GitHub (`main` auto-deploys to Vercel `bom1`, Fluid Compute).
2. `pyproject.toml` sets `entrypoint = "main:app"` and excludes promoted static files from the Python bundle.
3. `vercel.json` excludes raw CSVs, notebooks, scripts, and tests, and marks `.css`/`.js`/`.svg` as `public, max-age=31536000, immutable`.
4. `TMDB_API_KEY` is stored as a Vercel **Secret** (`sensitive`) environment variable.

---

## Roadmap (v5 Ideas)

- **Sentence-Transformer Semantic Embeddings** — Augment or replace keyword TF-IDF with dense semantic embeddings and vector search for deeper plot/theme similarity.
- **Cloud-Synced Accounts & Watchlists** — Add authentication and persistent watchlists/ratings backed by **Neon Postgres** or **Supabase** (Vercel Marketplace).
- **Custom Domain & Expanded Watch Options** — Attach a custom domain, add TMDB’s legal `free` and `ads` streaming tiers, and expose a manual region switcher (`IN`, `US`, `GB`, etc.).
- **Optional Router Split** — If `main.py` grows further, split endpoints into focused FastAPI routers (`catalog.py`, `recommendations.py`, `tmdb.py`).

---

## Disclaimer

Movie metadata, posters, backdrops, cast, trailers, collections, and watch-provider data are provided by [TMDB](https://www.themoviedb.org/). This product uses the TMDB API but is not endorsed or certified by TMDB.
