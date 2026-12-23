"""MovieFlix API & Web App — FastAPI backend powered by a pure-NumPy hybrid recommender + TMDB."""

from __future__ import annotations

import asyncio
import os
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import MovieEngine, make_img_url

load_dotenv()

TMDB_API_KEY = (os.getenv("TMDB_API_KEY") or "").strip()
TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_ORIGINAL = "https://image.tmdb.org/t/p/original"
TMDB_IMG_W185 = "https://image.tmdb.org/t/p/w185"
TMDB_IMG_W92 = "https://image.tmdb.org/t/p/w92"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ARTIFACTS_DIR = os.path.join(BASE_DIR, "artifacts")
PUBLIC_DIR = os.path.join(BASE_DIR, "public")

MOOD_PRESETS = [
    {
        "id": "mind-bending",
        "label": "Mind-Bending Sci-Fi",
        "query": "mind bending time travel reality dream simulation space paradox",
    },
    {
        "id": "feel-good",
        "label": "Feel-Good Comfort",
        "query": "heartwarming friendship comedy hopeful joyful family feel good adventure",
    },
    {
        "id": "heist-thriller",
        "label": "Smart Heist & Mystery",
        "query": "clever heist robbery detective twist conspiracy espionage thriller",
    },
    {
        "id": "epic-fantasy",
        "label": "Epic Fantasy Quest",
        "query": "epic magic kingdom dragon quest wizard battle medieval prophecy",
    },
    {
        "id": "dark-crime",
        "label": "Dark Crime Noir",
        "query": "gritty crime mafia corruption noir detective underworld vengeance",
    },
    {
        "id": "emotional-drama",
        "label": "Deep Emotional Drama",
        "query": "emotional sacrifice redemption grief love inspiring true story drama",
    },
    {
        "id": "cozy-animation",
        "label": "Family Animation",
        "query": "animated talking animals magical journey childhood wonder heartwarming",
    },
    {
        "id": "romantic-escape",
        "label": "Classic Romance",
        "query": "romantic destiny love story paris wedding bittersweet passion",
    },
]


# ============================================================
# BOUNDED TTL CACHE
# ============================================================
class TTLCache:
    def __init__(self, maxsize: int = 512, ttl_seconds: int = 900) -> None:
        self.maxsize = maxsize
        self.ttl = ttl_seconds
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Any:
        entry = self._data.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at < time.monotonic():
            self._data.pop(key, None)
            return None
        self._data.move_to_end(key)
        return value

    def set(self, key: str, value: Any) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = (time.monotonic() + self.ttl, value)
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)


# ============================================================
# GLOBALS & LIFESPAN
# ============================================================
engine = MovieEngine(ARTIFACTS_DIR)
tmdb_cache = TTLCache(maxsize=512, ttl_seconds=900)
_http_client: Optional[httpx.AsyncClient] = None
_http_client_loop: Optional[asyncio.AbstractEventLoop] = None


def get_http_client() -> httpx.AsyncClient:
    """Return an AsyncClient pooled per active event loop (safe across loop rotation)."""
    global _http_client, _http_client_loop
    loop = asyncio.get_running_loop()
    if _http_client is None or _http_client.is_closed or _http_client_loop is not loop:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=5.0),
            limits=httpx.Limits(max_connections=30, max_keepalive_connections=10),
        )
        _http_client_loop = loop
    return _http_client


@asynccontextmanager
async def lifespan(_: FastAPI):
    engine.ensure_loaded()
    client = get_http_client()
    yield
    if not client.is_closed:
        await client.aclose()


app = FastAPI(
    title="MovieFlix API",
    version="4.0.0",
    description="Hybrid TF-IDF + Bayesian quality movie recommendation API with TMDB enrichment.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "public, max-age=60")
    return response


# ============================================================
# MODELS
# ============================================================
class BlendRequest(BaseModel):
    tmdb_ids: list[int] = Field(..., min_length=1, max_length=25)
    top_n: int = Field(16, ge=1, le=40)
    quality_weight: float = Field(0.18, ge=0.0, le=0.6)
    genres: Optional[list[str]] = None
    min_rating: float = Field(0.0, ge=0.0, le=10.0)
    year_min: Optional[int] = Field(None, ge=1880, le=2030)
    year_max: Optional[int] = Field(None, ge=1880, le=2030)
    language: Optional[str] = None
    max_runtime: Optional[int] = Field(None, ge=1, le=600)


class TMDBMovieCard(BaseModel):
    tmdb_id: int
    title: str
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    overview: Optional[str] = None
    release_date: Optional[str] = None
    year: Optional[int] = None
    vote_average: Optional[float] = None
    vote_count: Optional[int] = None
    genres: list[str] = []
    in_local_dataset: bool = False


class TMDBMovieDetails(BaseModel):
    tmdb_id: int
    title: str
    overview: Optional[str] = None
    release_date: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    genres: list[dict] = []


class TFIDFRecItem(BaseModel):
    title: str
    score: float
    tmdb: Optional[TMDBMovieCard] = None


class SearchBundleResponse(BaseModel):
    query: str
    movie_details: TMDBMovieDetails
    tfidf_recommendations: list[TFIDFRecItem]
    genre_recommendations: list[TMDBMovieCard]


# ============================================================
# TMDB HELPERS (POOLED + CACHED + GRACEFUL)
# ============================================================
def _parse_genres_param(genres: Optional[str]) -> Optional[list[str]]:
    if not genres:
        return None
    parts = [g.strip() for g in genres.split(",") if g.strip()]
    return parts or None


def _make_backdrop_url(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    return f"https://image.tmdb.org/t/p/w1280{path}"


async def tmdb_get(path: str, params: dict[str, Any], *, required: bool = False) -> Optional[dict[str, Any]]:
    if not TMDB_API_KEY:
        if required:
            raise HTTPException(
                status_code=503,
                detail="TMDB_API_KEY is not configured. Local recommendations and catalog search remain available.",
            )
        return None

    cache_key = f"{path}|{sorted(params.items())}"
    cached = tmdb_cache.get(cache_key)
    if cached is not None:
        return cached

    q = dict(params)
    q["api_key"] = TMDB_API_KEY
    try:
        client = get_http_client()
        resp = await client.get(f"{TMDB_BASE}{path}", params=q)
    except httpx.RequestError as exc:
        if required:
            raise HTTPException(status_code=502, detail=f"TMDB request error: {type(exc).__name__}")
        return None

    if resp.status_code != 200:
        if required:
            raise HTTPException(status_code=502, detail=f"TMDB error {resp.status_code}")
        return None

    data = resp.json()
    tmdb_cache.set(cache_key, data)
    return data


def _tmdb_result_to_card(m: dict[str, Any]) -> dict[str, Any]:
    engine.ensure_loaded()
    mid = int(m["id"])
    rel = m.get("release_date") or None
    year = int(rel[:4]) if rel and len(rel) >= 4 and rel[:4].isdigit() else None
    local_idx = engine.tmdb_to_idx.get(mid)
    genres: list[str] = []
    if local_idx is not None:
        genres = [engine.genres[gid] for gid in engine.movies[local_idx]["g"]]
    return {
        "tmdb_id": mid,
        "title": m.get("title") or m.get("name") or "Untitled",
        "poster_url": make_img_url(m.get("poster_path")),
        "backdrop_url": _make_backdrop_url(m.get("backdrop_path")),
        "overview": m.get("overview") or None,
        "release_date": rel,
        "year": year,
        "vote_average": round(float(m.get("vote_average") or 0.0), 1),
        "vote_count": int(m.get("vote_count") or 0),
        "genres": genres,
        "in_local_dataset": local_idx is not None,
    }


def _extract_trailer(videos_payload: Optional[dict[str, Any]]) -> Optional[dict[str, str]]:
    if not videos_payload:
        return None
    items = videos_payload.get("results") or []
    youtube = [v for v in items if v.get("site") == "YouTube" and v.get("key")]
    if not youtube:
        return None
    youtube.sort(
        key=lambda v: (
            0 if v.get("type") == "Trailer" else 1 if v.get("type") == "Teaser" else 2,
            0 if v.get("official") else 1,
        )
    )
    top = youtube[0]
    return {
        "key": top["key"],
        "name": top.get("name") or "Trailer",
        "type": top.get("type") or "Trailer",
    }


def _extract_credits(credits_payload: Optional[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    if not credits_payload:
        return [], []
    cast = [
        {
            "id": p.get("id"),
            "name": p.get("name"),
            "character": p.get("character") or "",
            "profile_url": f"{TMDB_IMG_W185}{p['profile_path']}" if p.get("profile_path") else None,
        }
        for p in (credits_payload.get("cast") or [])[:12]
        if p.get("name")
    ]
    directors = [
        p.get("name")
        for p in (credits_payload.get("crew") or [])
        if p.get("job") == "Director" and p.get("name")
    ][:3]
    return cast, directors


def _extract_providers(providers_payload: Optional[dict[str, Any]], region: str = "US") -> dict[str, Any]:
    if not providers_payload:
        return {"region": region, "flatrate": [], "rent": [], "buy": [], "link": None}
    results = providers_payload.get("results") or {}
    bucket = results.get(region) or results.get("US") or results.get("IN") or {}
    actual_region = region if region in results else ("US" if "US" in results else ("IN" if "IN" in results else region))

    def fmt(items: list[dict[str, Any]]) -> list[dict[str, str]]:
        return [
            {
                "name": item.get("provider_name", ""),
                "logo_url": f"{TMDB_IMG_W92}{item['logo_path']}" if item.get("logo_path") else "",
            }
            for item in items[:6]
            if item.get("provider_name")
        ]

    return {
        "region": actual_region,
        "link": bucket.get("link"),
        "flatrate": fmt(bucket.get("flatrate") or []),
        "rent": fmt(bucket.get("rent") or []),
        "buy": fmt(bucket.get("buy") or []),
    }


async def fetch_enriched_movie(tmdb_id: int, region: str = "US") -> dict[str, Any]:
    engine.ensure_loaded()
    local_idx = engine.tmdb_to_idx.get(int(tmdb_id))
    local_details = engine.format_details(local_idx) if local_idx is not None else None

    tmdb_data = await tmdb_get(
        f"/movie/{tmdb_id}",
        {
            "language": "en-US",
            "append_to_response": "credits,videos,watch/providers",
        },
        required=(local_details is None),
    )

    if not tmdb_data and local_details:
        col_movies = (
            engine.get_collection_movies(local_details["collection"]["id"], exclude_tmdb_id=tmdb_id)
            if local_details.get("collection")
            else []
        )
        local_details.update({
            "cast": [],
            "directors": [],
            "trailer": None,
            "watch_providers": {"region": region, "flatrate": [], "rent": [], "buy": [], "link": None},
            "collection_movies": col_movies,
            "tmdb_enriched": False,
        })
        return local_details

    assert tmdb_data is not None
    cast, directors = _extract_credits(tmdb_data.get("credits"))
    trailer = _extract_trailer(tmdb_data.get("videos"))
    providers = _extract_providers(tmdb_data.get("watch/providers"), region=region)

    budget = int(tmdb_data.get("budget") or 0) or (local_details["budget"] if local_details else None) or 0
    revenue = int(tmdb_data.get("revenue") or 0) or (local_details["revenue"] if local_details else None) or 0
    roi = round((revenue - budget) / budget * 100, 1) if budget >= 10_000 and revenue > 0 else None
    rel = tmdb_data.get("release_date") or (local_details["release_date"] if local_details else None)
    year = int(rel[:4]) if rel and len(rel) >= 4 and rel[:4].isdigit() else None

    col_obj = tmdb_data.get("belongs_to_collection")
    if isinstance(col_obj, dict) and col_obj.get("id"):
        col_info = {"id": int(col_obj["id"]), "name": col_obj.get("name") or ""}
    elif local_details and local_details.get("collection"):
        col_info = local_details["collection"]
    else:
        col_info = None

    col_movies = (
        engine.get_collection_movies(col_info["id"], exclude_tmdb_id=tmdb_id)
        if col_info and col_info.get("id")
        else []
    )

    return {
        "tmdb_id": int(tmdb_data["id"]),
        "imdb_id": tmdb_data.get("imdb_id") or (local_details["imdb_id"] if local_details else None),
        "title": tmdb_data.get("title") or (local_details["title"] if local_details else "Untitled"),
        "tagline": tmdb_data.get("tagline") or (local_details["tagline"] if local_details else None),
        "overview": tmdb_data.get("overview") or (local_details["overview"] if local_details else None),
        "release_date": rel,
        "year": year,
        "runtime": int(tmdb_data.get("runtime") or 0) or (local_details["runtime"] if local_details else None),
        "original_language": tmdb_data.get("original_language") or (local_details["original_language"] if local_details else None),
        "vote_average": round(float(tmdb_data.get("vote_average") or 0.0), 1),
        "vote_count": int(tmdb_data.get("vote_count") or 0),
        "popularity": round(float(tmdb_data.get("popularity") or 0.0), 2),
        "budget": budget or None,
        "revenue": revenue or None,
        "roi_percent": roi,
        "poster_url": make_img_url(tmdb_data.get("poster_path")) or (local_details["poster_url"] if local_details else None),
        "backdrop_url": _make_backdrop_url(tmdb_data.get("backdrop_path")),
        "genres": tmdb_data.get("genres") or (local_details["genres"] if local_details else []),
        "collection": col_info,
        "collection_movies": col_movies,
        "cast": cast,
        "directors": directors,
        "trailer": trailer,
        "watch_providers": providers,
        "in_local_dataset": local_idx is not None,
        "tmdb_enriched": True,
    }


async def _attach_tmdb_card_async(title: str) -> Optional[dict[str, Any]]:
    data = await tmdb_get(
        "/search/movie",
        {"query": title, "include_adult": "false", "language": "en-US", "page": 1},
    )
    if not data:
        return None
    results = data.get("results") or []
    return _tmdb_result_to_card(results[0]) if results else None


# ============================================================
# NEW v4 API ROUTES (/api/*)
# ============================================================
@app.get("/api/health")
@app.get("/health")
def health():
    engine.ensure_loaded()
    return {
        "status": "ok",
        "version": app.version,
        "movies_indexed": engine.n_movies,
        "tfidf_terms": engine.n_terms,
        "load_time_ms": engine.load_time_ms,
        "tmdb_configured": bool(TMDB_API_KEY),
    }


@app.get("/api/meta")
def meta():
    engine.ensure_loaded()
    return {
        "genres": engine.genres,
        "languages": engine.stats.get("top_languages", []),
        "year_min": engine.stats.get("year_min", 1900),
        "year_max": engine.stats.get("year_max", 2020),
        "mood_presets": MOOD_PRESETS,
        "total_movies": engine.n_movies,
        "tmdb_configured": bool(TMDB_API_KEY),
    }


@app.get("/api/stats")
def stats():
    engine.ensure_loaded()
    return {
        **engine.stats,
        "engine_load_ms": engine.load_time_ms,
        "tmdb_configured": bool(TMDB_API_KEY),
    }


@app.get("/api/home")
@app.get("/home")
async def home(
    category: str = Query("trending"),
    limit: int = Query(24, ge=1, le=50),
):
    engine.ensure_loaded()
    local_map = {
        "trending": "popular",
        "popular": "popular",
        "top_rated": "top_rated",
        "upcoming": "newest",
        "now_playing": "newest",
        "hidden_gems": "hidden_gems",
        "classics": "classics",
        "blockbusters": "blockbusters",
    }
    if category not in local_map:
        raise HTTPException(status_code=400, detail="Invalid category")

    tmdb_categories = {"trending", "popular", "top_rated", "upcoming", "now_playing"}
    if category in tmdb_categories and TMDB_API_KEY:
        path = "/trending/movie/day" if category == "trending" else f"/movie/{category}"
        data = await tmdb_get(path, {"language": "en-US", "page": 1})
        if data and data.get("results"):
            cards = [_tmdb_result_to_card(m) for m in data["results"][:limit]]
            return cards

    _, fallback = engine.browse_local(preset=local_map[category], limit=limit)
    return fallback


@app.get("/api/browse")
def browse(
    preset: str = Query("popular"),
    genres: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
    language: Optional[str] = Query(None),
    max_runtime: Optional[int] = Query(None, ge=1, le=600),
    sort_by: Optional[str] = Query(None),
    offset: int = Query(0, ge=0, le=5000),
    limit: int = Query(24, ge=1, le=60),
):
    total, items = engine.browse_local(
        preset=preset,
        genres=_parse_genres_param(genres),
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
        max_runtime=max_runtime,
        sort_by=sort_by,
        offset=offset,
        limit=limit,
    )
    return {"total": total, "offset": offset, "limit": limit, "results": items}


@app.get("/api/search")
async def search_movies(
    query: str = Query(..., min_length=1),
    limit: int = Query(24, ge=1, le=50),
    include_tmdb: bool = Query(True),
    genres: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
    language: Optional[str] = Query(None),
):
    t0 = time.perf_counter()
    parsed_genres = _parse_genres_param(genres)
    local_results = engine.search_local(
        query=query,
        limit=limit,
        genres=parsed_genres,
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
    )

    merged = list(local_results)
    seen_ids = {int(m["tmdb_id"]) for m in merged}
    has_filters = any([parsed_genres, min_rating > 0, year_min, year_max, language])

    if include_tmdb and TMDB_API_KEY and not has_filters:
        tmdb_data = await tmdb_get(
            "/search/movie",
            {"query": query, "include_adult": "false", "language": "en-US", "page": 1},
        )
        if tmdb_data and tmdb_data.get("results"):
            for m in tmdb_data["results"][:limit]:
                mid = int(m["id"])
                if mid not in seen_ids:
                    merged.append(_tmdb_result_to_card(m))
                    seen_ids.add(mid)
                if len(merged) >= limit:
                    break

    return {
        "query": query,
        "count": len(merged),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": merged[:limit],
    }


@app.get("/api/movie/{tmdb_id}")
@app.get("/movie/id/{tmdb_id}")
async def movie_details_route(tmdb_id: int, region: str = Query("US", min_length=2, max_length=2)):
    return await fetch_enriched_movie(tmdb_id, region=region.upper())


@app.get("/api/recommend/similar")
async def recommend_similar(
    tmdb_id: Optional[int] = Query(None),
    title: Optional[str] = Query(None),
    top_n: int = Query(12, ge=1, le=40),
    quality_weight: float = Query(0.20, ge=0.0, le=0.6),
    genres: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
    language: Optional[str] = Query(None),
    max_runtime: Optional[int] = Query(None, ge=1, le=600),
):
    if tmdb_id is None and not title:
        raise HTTPException(status_code=400, detail="Provide tmdb_id or title")

    t0 = time.perf_counter()
    seed, recs = engine.recommend_similar(
        tmdb_id=tmdb_id,
        title=title,
        top_n=top_n,
        quality_weight=quality_weight,
        genres=_parse_genres_param(genres),
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
        max_runtime=max_runtime,
    )
    if seed is not None:
        return {
            "source": "hybrid_tfidf",
            "seed": seed,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "results": recs,
        }

    # Graceful fallback for post-2017 movies not in local dataset: use TMDB recommendations
    if tmdb_id is not None and TMDB_API_KEY:
        tmdb_recs = await tmdb_get(f"/movie/{tmdb_id}/recommendations", {"language": "en-US", "page": 1})
        if tmdb_recs and tmdb_recs.get("results"):
            cards = []
            for m in tmdb_recs["results"][:top_n]:
                c = _tmdb_result_to_card(m)
                c["match_percent"] = None
                c["shared_genres"] = []
                c["shared_keywords"] = []
                c["shared_studios"] = []
                c["same_franchise"] = False
                cards.append(c)
            return {
                "source": "tmdb_fallback",
                "seed": None,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "results": cards,
            }

    return {
        "source": "unavailable",
        "seed": None,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": [],
    }


@app.get("/api/recommend/mood")
def recommend_mood(
    query: str = Query(..., min_length=2),
    top_n: int = Query(18, ge=1, le=40),
    quality_weight: float = Query(0.24, ge=0.0, le=0.6),
    genres: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
    language: Optional[str] = Query(None),
    max_runtime: Optional[int] = Query(None, ge=1, le=600),
    min_votes: int = Query(20, ge=0, le=5000),
):
    t0 = time.perf_counter()
    matched_tokens, recs = engine.recommend_mood(
        query=query,
        top_n=top_n,
        quality_weight=quality_weight,
        genres=_parse_genres_param(genres),
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
        max_runtime=max_runtime,
        min_votes=min_votes,
    )
    return {
        "query": query,
        "matched_terms": matched_tokens,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": recs,
    }


@app.post("/api/recommend/blend")
def recommend_blend(payload: BlendRequest):
    t0 = time.perf_counter()
    seeds, recs = engine.recommend_blend(
        tmdb_ids=payload.tmdb_ids,
        top_n=payload.top_n,
        quality_weight=payload.quality_weight,
        genres=payload.genres,
        min_rating=payload.min_rating,
        year_min=payload.year_min,
        year_max=payload.year_max,
        language=payload.language,
        max_runtime=payload.max_runtime,
    )
    return {
        "seeds": seeds,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": recs,
    }


@app.get("/api/surprise")
def surprise(
    genre: Optional[str] = Query(None),
    min_rating: float = Query(7.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
):
    pick = engine.surprise_me(
        genre=genre,
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
    )
    if not pick:
        raise HTTPException(status_code=404, detail="No movies matched those filters")
    return pick


@app.get("/api/compare")
async def compare_movies(ids: str = Query(..., min_length=1)):
    engine.ensure_loaded()
    try:
        tmdb_ids = [int(x.strip()) for x in ids.split(",") if x.strip()][:3]
    except ValueError:
        raise HTTPException(status_code=400, detail="ids must be comma-separated integers")
    if len(tmdb_ids) < 2:
        raise HTTPException(status_code=400, detail="Provide at least 2 movie IDs to compare")

    movies = await asyncio.gather(*(fetch_enriched_movie(mid) for mid in tmdb_ids))
    # Compute pairwise TF-IDF cosine similarity for movies present in local dataset
    pairs = []
    for i in range(len(tmdb_ids)):
        for j in range(i + 1, len(tmdb_ids)):
            idx_a = engine.tmdb_to_idx.get(tmdb_ids[i])
            idx_b = engine.tmdb_to_idx.get(tmdb_ids[j])
            sim = None
            shared: list[str] = []
            if idx_a is not None and idx_b is not None:
                ta, wa = engine._get_movie_sparse(idx_a)
                tb, wb = engine._get_movie_sparse(idx_b)
                map_b = {int(t): float(w) for t, w in zip(tb, wb)}
                dot = 0.0
                map_a = {}
                for t, w in zip(ta, wa):
                    ti = int(t)
                    fw = float(w)
                    map_a[ti] = fw
                    if ti in map_b:
                        dot += fw * map_b[ti]
                sim = round(dot * 100, 1)
                shared, _ = engine._shared_signals(map_a, idx_b, limit=6)
            pairs.append({
                "id_a": tmdb_ids[i],
                "id_b": tmdb_ids[j],
                "similarity_percent": sim,
                "shared_keywords": shared,
            })
    return {"movies": movies, "pairs": pairs}


# ============================================================
# LEGACY ROUTES (COMPATIBILITY WITH app.py STREAMLIT UI)
# ============================================================
@app.get("/tmdb/search")
async def tmdb_search_legacy(
    query: str = Query(..., min_length=1),
    page: int = Query(1, ge=1, le=10),
):
    data = await tmdb_get(
        "/search/movie",
        {"query": query, "include_adult": "false", "language": "en-US", "page": page},
    )
    if data:
        return data
    # Fallback to local catalog shaped like TMDB
    local = engine.search_local(query, limit=20)
    return {
        "page": page,
        "results": [
            {
                "id": m["tmdb_id"],
                "title": m["title"],
                "poster_path": m["poster_url"].replace("https://image.tmdb.org/t/p/w500", "") if m.get("poster_url") else None,
                "release_date": m.get("release_date") or "",
                "vote_average": m.get("vote_average") or 0.0,
            }
            for m in local
        ],
    }


@app.get("/recommend/genre")
@app.get("/api/recommend/genre")
async def recommend_genre(
    tmdb_id: int = Query(...),
    limit: int = Query(18, ge=1, le=50),
):
    details = await fetch_enriched_movie(tmdb_id)
    genres = details.get("genres") or []
    if not genres:
        return []

    first_genre = genres[0]
    if TMDB_API_KEY and first_genre.get("id"):
        discover = await tmdb_get(
            "/discover/movie",
            {
                "with_genres": first_genre["id"],
                "language": "en-US",
                "sort_by": "popularity.desc",
                "page": 1,
            },
        )
        if discover and discover.get("results"):
            cards = [_tmdb_result_to_card(m) for m in discover["results"][:limit + 1]]
            return [c for c in cards if c["tmdb_id"] != tmdb_id][:limit]

    genre_name = first_genre.get("name")
    _, local = engine.browse_local(
        preset="popular",
        genres=[genre_name] if genre_name else None,
        limit=limit + 1,
    )
    return [c for c in local if c["tmdb_id"] != tmdb_id][:limit]


@app.get("/recommend/tfidf")
def recommend_tfidf_legacy(
    title: Optional[str] = Query(None),
    tmdb_id: Optional[int] = Query(None),
    top_n: int = Query(10, ge=1, le=50),
):
    if tmdb_id is None and not title:
        raise HTTPException(status_code=400, detail="Provide title or tmdb_id")
    seed, recs = engine.recommend_similar(tmdb_id=tmdb_id, title=title, top_n=top_n, quality_weight=0.0)
    if seed is None:
        raise HTTPException(status_code=404, detail=f"Title not found in local dataset: '{title or tmdb_id}'")
    return [
        {
            "title": r["title"],
            "score": r["score"],
            "tmdb_id": r["tmdb_id"],
            "poster_url": r["poster_url"],
            "release_date": r["release_date"],
            "vote_average": r["vote_average"],
        }
        for r in recs
    ]


@app.get("/movie/search", response_model=SearchBundleResponse)
async def search_bundle_legacy(
    query: str = Query(..., min_length=1),
    tmdb_id: Optional[int] = Query(None),
    tfidf_top_n: int = Query(12, ge=1, le=30),
    genre_limit: int = Query(12, ge=1, le=30),
):
    resolved_id = tmdb_id
    if resolved_id is None:
        data = await tmdb_get(
            "/search/movie",
            {"query": query, "include_adult": "false", "language": "en-US", "page": 1},
        )
        if data and data.get("results"):
            resolved_id = int(data["results"][0]["id"])
        else:
            local = engine.search_local(query, limit=1)
            if not local:
                raise HTTPException(status_code=404, detail=f"No movie found for query: {query}")
            resolved_id = int(local[0]["tmdb_id"])

    details_full = await fetch_enriched_movie(resolved_id)
    details = TMDBMovieDetails(
        tmdb_id=details_full["tmdb_id"],
        title=details_full["title"],
        overview=details_full.get("overview"),
        release_date=details_full.get("release_date"),
        poster_url=details_full.get("poster_url"),
        backdrop_url=details_full.get("backdrop_url"),
        genres=details_full.get("genres") or [],
    )

    _, recs = engine.recommend_similar(
        tmdb_id=resolved_id,
        title=details.title,
        top_n=tfidf_top_n,
        quality_weight=0.20,
    )
    if not recs and query != details.title:
        _, recs = engine.recommend_similar(title=query, top_n=tfidf_top_n, quality_weight=0.20)

    # Fetch missing posters concurrently (instead of 12 sequential TMDB calls!)
    missing_indices = [i for i, r in enumerate(recs) if not r.get("poster_url")]
    if missing_indices and TMDB_API_KEY:
        fetched = await asyncio.gather(*(_attach_tmdb_card_async(recs[i]["title"]) for i in missing_indices))
        for i, card in zip(missing_indices, fetched):
            if card and card.get("poster_url"):
                recs[i]["poster_url"] = card["poster_url"]

    tfidf_items = [
        TFIDFRecItem(
            title=r["title"],
            score=r["score"],
            tmdb=TMDBMovieCard(
                tmdb_id=r["tmdb_id"],
                title=r["title"],
                poster_url=r.get("poster_url"),
                release_date=r.get("release_date"),
                year=r.get("year"),
                vote_average=r.get("vote_average"),
                vote_count=r.get("vote_count"),
                genres=r.get("genres") or [],
                in_local_dataset=True,
            ),
        )
        for r in recs
    ]

    genre_cards_raw = await recommend_genre(tmdb_id=resolved_id, limit=genre_limit)
    genre_recs = [TMDBMovieCard(**c) for c in genre_cards_raw]

    return SearchBundleResponse(
        query=query,
        movie_details=details,
        tfidf_recommendations=tfidf_items,
        genre_recommendations=genre_recs,
    )


# ============================================================
# STATIC FRONTEND (PROMOTED TO CDN ON VERCEL)
# ============================================================
if os.path.isdir(PUBLIC_DIR):
    app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="static")
