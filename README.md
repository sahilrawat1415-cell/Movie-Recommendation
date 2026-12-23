# MovieFlix v4.0 — Hybrid AI Movie Recommendation System

A fast, full-stack movie discovery and recommendation app combining a **pure-NumPy multi-field TF-IDF + Bayesian quality recommendation engine**, **FastAPI**, **TMDB enrichment**, and a modern **responsive web frontend** ready for zero-config **Vercel** deployment (with the legacy Streamlit UI still supported locally).

## What Was Fixed & Optimized

1. **Fixed a critical 56.6% index misalignment bug** — Previously, `indices.pkl` stored pre-reset DataFrame indices (`0..45452`) while `tfidf_matrix.pkl` and `df.iloc` were positional (`0..45446`), causing **25,712 / 45,447 movies** (including *Interstellar* and *Avengers: Age of Ultron*) to recommend matches for the wrong film and 6 titles to raise `IndexError`.
2. **Eliminated duplicate-title overwrites** — Resolved 3,170 duplicate titles by sorting canonically by `(vote_count DESC, popularity DESC)` and indexing by exact `tmdb_id` (e.g., *The Dark Knight* always resolves to `tmdb_id=155`, never the 2-vote duplicate `72003`).
3. **Smarter multi-field TF-IDF representation** — Replaced naive repeated-text concatenation (which created noisy cross-boundary bigrams like `"drama science"` and `"avengers avengers"`) with separate normalized blocks for plot/title/tagline/collection, atomic genre tags, and franchise/studio signals, plus Bayesian IMDB weighted rating scoring.
4. **Compact, pickle-free runtime artifacts (54.3 MB → 21.3 MB, zero heavy ML deps)** — Rebuilt into version-independent compressed files (`artifacts/catalog.json.gz`, `artifacts/tfidf_index.npz`, `artifacts/vocab.json.gz`) using `float16` sparse data and `uint16` indices. Removed `pandas`, `scipy`, `scikit-learn`, `pyarrow`, and `streamlit` from the Vercel runtime bundle. Pure-NumPy CSC similarity queries run in **~1–4 ms** across 45,421 movies.
5. **Pooled & cached TMDB client + graceful fallback** — Replaced per-request `httpx.AsyncClient` creation and 12 sequential N+1 TMDB search calls with FastAPI lifespan connection pooling, a bounded TTL LRU cache, single-call `append_to_response=credits,videos,watch/providers`, and automatic local catalog fallback when `TMDB_API_KEY` is absent or rate-limited.
6. **Hardened frontend & config** — Eliminated raw HTML interpolation XSS risks in both the web app (strict `textContent`/`createElement` DOM builders) and `app.py` (`html.escape`), removed duplicate `app = FastAPI()`, and deduplicated `/home` calls in Streamlit.

## Features

- **Hybrid Content + Quality Recommendations** — Tune the *Closest Match ↔ Top Rated* slider live, with **Franchise Boost** and **Explainability badges** (`match %`, `Same Franchise`, shared plot keywords, shared studios).
- **Natural-Language Mood & Plot Search** — Describe any vibe (or click one of 8 curated mood presets) to search 45k+ plots via pure-NumPy TF-IDF inference.
- **Movie Mixer (Vector Centroid Blending)** — Combine 2–4 movies to discover films sitting at the intersection of their themes, genres, and tone.
- **Personalized “Because You Liked” Shelf** — Like movies to compute a live centroid taste profile across the full catalog.
- **Rich Movie Details Modal** — Backdrop, tagline, rating & votes, runtime, language, budget/revenue/ROI, embedded YouTube trailer (`youtube-nocookie.com`), Where to Watch providers, cast & director, franchise shelf, IMDb link, and shareable `?movie=<tmdb_id>` URLs.
- **Side-by-Side Comparison** — Compare 2–3 movies across stats and pairwise **TF-IDF content similarity %**.
- **Watchlist, Liked Library & Export/Import** — Persisted privately in `localStorage` with JSON backup.
- **Advanced Browse & Filters** — Trending, Popular, Top Rated, Now Playing, Upcoming, Hidden Gems, Classics, Blockbusters, plus filters by genre, language, decade, min rating, runtime, and sort order.
- **Surprise Me & Dataset Insights** — Random acclaimed gem picker plus live dataset/engine charts (genres, decades, franchises, languages, sparsity, latency).
- **Keyboard Shortcuts** — Press `/` to focus search and `Esc` to close modals.

## Project Structure

```text
├── main.py                    # FastAPI API + static frontend serving (Vercel entrypoint)
├── engine.py                  # Pure-NumPy hybrid TF-IDF recommendation engine
├── artifacts/                 # Compact runtime index (21.3 MB total, pickle-free)
│   ├── catalog.json.gz        # 45,421 movies metadata + precomputed stats
│   ├── tfidf_index.npz        # CSR + CSC float16/uint16 sparse matrices
│   └── vocab.json.gz          # 50,020-term vocab + stop words
├── public/                    # Responsive zero-build SPA (CDN-promoted on Vercel)
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── favicon.svg
├── scripts/build_artifacts.py # Rebuilds artifacts/ from movies_metadata.csv
├── tests/test_app.py          # Engine invariants + FastAPI route tests
├── pyproject.toml             # Vercel FastAPI entrypoint & static config
├── vercel.json                # Function excludeFiles, maxDuration, cache headers
├── .vercelignore              # Excludes raw CSV, old pickles, venv, .env from deploy
├── requirements.txt           # Lean Vercel runtime dependencies
├── requirements-local.txt     # Extra deps for Streamlit UI & rebuilding artifacts
└── app.py                     # Legacy Streamlit UI (fixed & kept for local use)
```

## Local Development

```bash
# Install lean runtime dependencies
pip install -r requirements.txt

# Configure TMDB_API_KEY (optional — local engine works without it)
cp .env.example .env

# Run FastAPI + web UI at http://127.0.0.1:8000
uvicorn main:app --reload
```

Run tests:

```bash
python -m unittest discover -s tests -v
```

Rebuild ML artifacts from `movies_metadata.csv` (requires `requirements-local.txt`):

```bash
pip install -r requirements-local.txt
python scripts/build_artifacts.py
```

Legacy Streamlit UI (with FastAPI running on port 8000):

```bash
streamlit run app.py
```

## Vercel Deployment

1. Push the repository to GitHub (never commit `.env`).
2. Import the project on Vercel — `pyproject.toml` automatically sets `main:app` as the FastAPI entrypoint, promotes `public/` to the CDN, and `vercel.json` / `.vercelignore` exclude raw CSVs, notebooks, old `.pkl` files, and local tools.
3. Add `TMDB_API_KEY` as a **Secret** environment variable in Vercel Project Settings (Production & Preview).

## Disclaimer

Movie metadata, posters, backdrops, cast, trailers, and watch-provider data are provided by [TMDB](https://www.themoviedb.org/). This product uses the TMDB API but is not endorsed or certified by TMDB.
