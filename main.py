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
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import MovieEngine, make_img_url

load_dotenv()

TMDB_API_KEY = (os.getenv("TMDB_API_KEY") or "").strip()
TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_ORIGINAL = "https://image.tmdb.org/t/p/original"
TMDB_IMG_W185 = "https://image.tmdb.org/t/p/w185"
TMDB_IMG_W92 = "https://image.tmdb.org/t/p/w92"

TMDB_GENRE_ID_TO_NAME: dict[int, str] = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Science Fiction",
    10770: "TV Movie",
    53: "Thriller",
    10752: "War",
    37: "Western",
}
TMDB_GENRE_NAME_TO_ID: dict[str, int] = {v.lower(): k for k, v in TMDB_GENRE_ID_TO_NAME.items()}

MOOD_GENRE_HINTS: list[tuple[tuple[str, ...], int]] = [
    (("sci-fi", "scifi", "space", "alien", "future", "time travel", "simulation", "cyberpunk", "robot"), 878),
    (("thriller", "suspense", "twist", "espionage", "conspiracy", "mind bending", "psychological"), 53),
    (("heist", "robbery", "mafia", "crime", "detective", "noir", "gangster", "underworld"), 80),
    (("comedy", "funny", "hilarious", "feel good", "laugh", "parody", "satire"), 35),
    (("animation", "animated", "pixar", "anime", "cartoon"), 16),
    (("family", "kids", "childhood", "talking animals"), 10751),
    (("fantasy", "magic", "wizard", "dragon", "myth", "medieval"), 14),
    (("horror", "scary", "ghost", "haunted", "slasher", "zombie", "demon"), 27),
    (("romance", "romantic", "love story", "paris", "wedding", "passion"), 10749),
    (("mystery", "whodunit", "secret", "clues", "disappearance"), 9648),
    (("action", "fight", "battle", "martial arts", "superhero", "explosive"), 28),
    (("adventure", "quest", "journey", "expedition", "treasure"), 12),
    (("drama", "emotional", "grief", "redemption", "inspiring", "true story"), 18),
    (("war", "soldier", "ww2", "military", "battlefield"), 10752),
    (("history", "historical", "biography", "biopic", "period"), 36),
    (("music", "musical", "concert", "band", "jazz"), 10402),
    (("western", "cowboy", "frontier", "outlaw"), 37),
    (("documentary", "real life", "nature"), 99),
]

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
            timeout=httpx.Timeout(6.0, connect=3.0),
            limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
        )
        _http_client_loop = loop
    return _http_client


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Do not block cold start eagerly loading 45k TF-IDF artifacts;
    # routes load catalog/index lazily on demand so live TMDB routes respond immediately.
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
    path = request.url.path
    if path in {"/api/meta", "/api/stats"}:
        response.headers.setdefault("Cache-Control", "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800")
    elif path.startswith("/api/surprise"):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/api/poster/"):
        response.headers.setdefault("Cache-Control", "public, max-age=86400, s-maxage=604800, stale-while-revalidate=2592000")
    elif path.startswith(("/api/home", "/api/browse", "/api/movie/", "/api/recommend/", "/api/search", "/api/compare")):
        response.headers.setdefault("Cache-Control", "public, max-age=900, s-maxage=3600, stale-while-revalidate=86400")
    elif path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "public, max-age=300, s-maxage=1800, stale-while-revalidate=86400")
    return response


# ============================================================
# MODELS
# ============================================================
class BlendRequest(BaseModel):
    tmdb_ids: list[int] = Field(..., min_length=1, max_length=25)
    top_n: int = Field(16, ge=1, le=40)
    quality_weight: float = Field(0.18, ge=0.0, le=0.6)
    include_new: bool = True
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
    last_exc: Optional[Exception] = None
    resp: Optional[httpx.Response] = None
    for attempt in range(2):
        try:
            client = get_http_client()
            resp = await client.get(f"{TMDB_BASE}{path}", params=q)
            break
        except httpx.RequestError as exc:
            last_exc = exc
            if attempt == 1:
                if required:
                    raise HTTPException(status_code=502, detail=f"TMDB request error: {type(exc).__name__}")
                return None

    if resp is None:
        if required:
            raise HTTPException(status_code=502, detail=f"TMDB request error: {type(last_exc).__name__}")
        return None

    if resp.status_code != 200:
        if required:
            raise HTTPException(status_code=502, detail=f"TMDB error {resp.status_code}")
        return None

    data = resp.json()
    tmdb_cache.set(cache_key, data)
    return data


def _tmdb_result_to_card(m: dict[str, Any]) -> dict[str, Any]:
    mid = int(m["id"])
    rel = m.get("release_date") or None
    year = int(rel[:4]) if rel and len(rel) >= 4 and rel[:4].isdigit() else None
    local_idx = engine.tmdb_to_idx.get(mid) if engine._catalog_loaded else None
    genres: list[str] = []
    genre_ids = m.get("genre_ids") or []
    if genre_ids:
        genres = [TMDB_GENRE_ID_TO_NAME[int(gid)] for gid in genre_ids if int(gid) in TMDB_GENRE_ID_TO_NAME]
    elif isinstance(m.get("genres"), list):
        genres = [str(g.get("name")) for g in m["genres"] if isinstance(g, dict) and g.get("name")]
    if not genres and local_idx is not None:
        genres = [engine.genres[gid] for gid in engine.movies[local_idx]["g"]]
    return {
        "tmdb_id": mid,
        "title": m.get("title") or m.get("name") or "Untitled",
        "poster_url": make_img_url(m.get("poster_path"), size="w342"),
        "backdrop_url": _make_backdrop_url(m.get("backdrop_path")),
        "overview": m.get("overview") or None,
        "release_date": rel,
        "year": year,
        "vote_average": round(float(m.get("vote_average") or 0.0), 1),
        "vote_count": int(m.get("vote_count") or 0),
        "popularity": round(float(m.get("popularity") or 0.0), 2),
        "original_language": m.get("original_language") or None,
        "genres": genres,
        "in_local_dataset": local_idx is not None,
        "source_type": "tmdb_live" if (local_idx is None or (year is not None and year >= 2018)) else "catalog",
    }


def _passes_candidate_filters(
    card: dict[str, Any],
    *,
    genres: Optional[list[str]] = None,
    min_rating: float = 0.0,
    year_min: Optional[int] = None,
    year_max: Optional[int] = None,
    language: Optional[str] = None,
) -> bool:
    if genres:
        wanted = {g.strip().lower() for g in genres if g.strip()}
        have = {str(g).lower() for g in (card.get("genres") or [])}
        if not (wanted & have):
            return False
    if min_rating > 0 and float(card.get("vote_average") or 0.0) < min_rating:
        return False
    yr = card.get("year")
    if year_min is not None and (yr is None or int(yr) < int(year_min)):
        return False
    if year_max is not None and (yr is None or int(yr) > int(year_max)):
        return False
    if language and language.strip().lower() not in {"all", "any", ""}:
        if (card.get("original_language") or "").lower() != language.strip().lower():
            return False
    return True


def _infer_mood_genre_ids(query: str) -> list[int]:
    q = query.lower()
    matched: list[int] = []
    for keywords, gid in MOOD_GENRE_HINTS:
        if any(kw in q for kw in keywords) and gid not in matched:
            matched.append(gid)
    return matched[:3]


def _extract_tmdb_keywords(payload: Optional[dict[str, Any]]) -> list[str]:
    if not payload:
        return []
    kw_list = payload.get("keywords") or payload.get("results") or []
    return [str(k["name"]) for k in kw_list if isinstance(k, dict) and k.get("name")][:18]


def _extract_tmdb_studios(tmdb_data: dict[str, Any]) -> list[str]:
    companies = tmdb_data.get("production_companies") or []
    return [str(c["name"]) for c in companies[:3] if isinstance(c, dict) and c.get("name")]


def _merge_catalog_and_live(
    catalog_recs: list[dict[str, Any]],
    live_recs: list[dict[str, Any]],
    top_n: int,
    exclude_ids: set[int],
) -> list[dict[str, Any]]:
    """Deduplicate and merge catalog + live TMDB scored candidates, preserving strong fresh picks."""
    by_id: dict[int, dict[str, Any]] = {}
    for rec in live_recs:
        mid = int(rec["tmdb_id"])
        if mid in exclude_ids:
            continue
        by_id[mid] = rec
    for rec in catalog_recs:
        mid = int(rec["tmdb_id"])
        if mid in exclude_ids:
            continue
        if mid not in by_id:
            by_id[mid] = rec
        else:
            # Keep the higher-information scoring (prefer exact catalog keyword overlap if raw cosine beats live)
            existing = by_id[mid]
            if float(rec.get("score") or 0) > float(existing.get("score") or 0):
                rec["source_type"] = existing.get("source_type", rec.get("source_type", "catalog"))
                by_id[mid] = rec

    all_items = sorted(by_id.values(), key=lambda x: -float(x.get("hybrid_score") or 0.0))
    # Guarantee fresh post-2017 TMDB hits aren't starved out if they have solid match scores
    new_pool = [m for m in all_items if (m.get("year") or 0) >= 2018 or not m.get("in_local_dataset", True)]
    if not new_pool:
        return all_items[:top_n]

    max_live_slots = min(len(new_pool), max(3, top_n // 2))
    chosen: list[dict[str, Any]] = []
    chosen_ids: set[int] = set()
    # Interleave best live releases cleanly into top_n while preserving score ordering
    for item in all_items:
        if len(chosen) >= top_n:
            break
        mid = int(item["tmdb_id"])
        if mid in chosen_ids:
            continue
        chosen.append(item)
        chosen_ids.add(mid)

    present_new = sum(1 for m in chosen if (m.get("year") or 0) >= 2018 or not m.get("in_local_dataset", True))
    if present_new < max_live_slots:
        needed = max_live_slots - present_new
        extras = [m for m in new_pool if int(m["tmdb_id"]) not in chosen_ids][:needed]
        if extras:
            # Replace lowest-ranked older catalog items at the tail
            replaceable = [i for i in range(len(chosen) - 1, -1, -1) if not ((chosen[i].get("year") or 0) >= 2018 or not chosen[i].get("in_local_dataset", True))]
            for ex, idx in zip(extras, replaceable):
                chosen[idx] = ex
            chosen.sort(key=lambda x: -float(x.get("hybrid_score") or 0.0))

    return chosen[:top_n]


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
    local_idx = engine.tmdb_to_idx.get(int(tmdb_id)) if engine._catalog_loaded else None
    local_details = engine.format_details(local_idx) if local_idx is not None else None

    tmdb_data = await tmdb_get(
        f"/movie/{tmdb_id}",
        {
            "language": "en-US",
            "append_to_response": "credits,videos,watch/providers,keywords",
        },
        required=False,
    )

    if not tmdb_data:
        if local_details is None:
            engine.ensure_catalog_loaded()
            local_idx = engine.tmdb_to_idx.get(int(tmdb_id))
            local_details = engine.format_details(local_idx) if local_idx is not None else None
        if local_details is None:
            raise HTTPException(
                status_code=503 if not TMDB_API_KEY else 404,
                detail="Movie not found" if TMDB_API_KEY else "TMDB_API_KEY is not configured.",
            )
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

    # Fetch LIVE collection parts from TMDB so posters never 404 and new sequels appear!
    col_movies: list[dict[str, Any]] = []
    if col_info and col_info.get("id"):
        live_col = await tmdb_get(f"/collection/{col_info['id']}", {"language": "en-US"})
        if live_col and live_col.get("parts"):
            col_movies = [
                _tmdb_result_to_card(part)
                for part in live_col["parts"]
                if part.get("id") and int(part["id"]) != int(tmdb_id)
            ]
            col_movies.sort(key=lambda m: m.get("release_date") or "9999")
        elif engine._catalog_loaded:
            col_movies = engine.get_collection_movies(col_info["id"], exclude_tmdb_id=tmdb_id)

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
        "poster_url": make_img_url(tmdb_data.get("poster_path"), size="w500") or (local_details["poster_url"] if local_details else None),
        "backdrop_url": _make_backdrop_url(tmdb_data.get("backdrop_path")),
        "genres": tmdb_data.get("genres") or (local_details["genres"] if local_details else []),
        "keywords": _extract_tmdb_keywords(tmdb_data.get("keywords")),
        "studios": _extract_tmdb_studios(tmdb_data),
        "collection": col_info,
        "collection_movies": col_movies,
        "cast": cast,
        "directors": directors,
        "trailer": trailer,
        "watch_providers": providers,
        "in_local_dataset": local_idx is not None,
        "source_type": "tmdb_live" if (local_idx is None or (year is not None and year >= 2018)) else "catalog",
        "tmdb_enriched": True,
    }


async def get_movie_vector_and_meta(
    tmdb_id: Optional[int] = None,
    title: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], Any, Any, set[str], int]:
    """Return (seed_card, q_terms, q_weights, seed_genres_set, collection_id) for ANY old or brand-new TMDB movie."""
    engine.ensure_loaded()
    local_idx = engine.resolve_idx(tmdb_id=tmdb_id, title=title)
    if local_idx is not None:
        card = engine.format_card(local_idx)
        q_t, q_w = engine._get_movie_sparse(local_idx)
        return card, q_t, q_w, set(card.get("genres") or []), int(card.get("collection_id") or 0)

    if tmdb_id is None or not TMDB_API_KEY:
        return None, None, None, set(), 0

    try:
        details = await fetch_enriched_movie(int(tmdb_id))
    except HTTPException:
        return None, None, None, set(), 0

    g_names = [g.get("name", "") for g in (details.get("genres") or []) if g.get("name")]
    col_obj = details.get("collection") or {}
    col_id = int(col_obj.get("id") or 0)
    col_name = col_obj.get("name") or ""
    q_t, q_w = engine.vectorize_movie_metadata(
        title=details.get("title") or "",
        overview=details.get("overview") or "",
        tagline=details.get("tagline") or "",
        genres=g_names,
        collection_name=col_name,
        studios=details.get("studios") or [],
        keywords=details.get("keywords") or [],
    )
    seed_card = {
        "tmdb_id": int(details["tmdb_id"]),
        "title": details["title"],
        "poster_url": details.get("poster_url"),
        "release_date": details.get("release_date"),
        "year": details.get("year"),
        "vote_average": details.get("vote_average"),
        "vote_count": details.get("vote_count"),
        "popularity": details.get("popularity"),
        "runtime": details.get("runtime"),
        "original_language": details.get("original_language"),
        "genres": g_names,
        "collection_id": col_id or None,
        "collection_name": col_name or None,
        "overview": details.get("overview"),
        "source_type": "tmdb_live",
        "in_local_dataset": False,
    }
    return seed_card, q_t, q_w, set(g_names), col_id


async def fetch_live_candidates_for_seed(
    tmdb_id: int,
    seed_genres: set[str],
    *,
    include_recent_discover: bool = True,
) -> list[tuple[dict[str, Any], float]]:
    """Fetch (candidate_card, tmdb_prior) concurrently from TMDB for blending & real TF-IDF match scoring."""
    if not TMDB_API_KEY:
        return []

    tasks = [
        tmdb_get(f"/movie/{tmdb_id}/recommendations", {"language": "en-US", "page": 1}),
        tmdb_get(f"/movie/{tmdb_id}/similar", {"language": "en-US", "page": 1}),
    ]
    g_ids = [str(TMDB_GENRE_NAME_TO_ID[g.lower()]) for g in seed_genres if g.lower() in TMDB_GENRE_NAME_TO_ID][:2]
    if include_recent_discover and g_ids:
        tasks.append(
            tmdb_get(
                "/discover/movie",
                {
                    "with_genres": "|".join(g_ids),
                    "primary_release_date.gte": "2018-01-01",
                    "sort_by": "popularity.desc",
                    "vote_count.gte": 100,
                    "language": "en-US",
                    "page": 1,
                },
            )
        )

    responses = await asyncio.gather(*tasks, return_exceptions=True)
    priors = [0.09, 0.05, 0.02]
    seen: dict[int, tuple[dict[str, Any], float]] = {}
    for resp, prior in zip(responses, priors):
        if isinstance(resp, Exception) or not isinstance(resp, dict):
            continue
        for raw in (resp.get("results") or [])[:20]:
            if not raw.get("id") or not raw.get("title"):
                continue
            mid = int(raw["id"])
            if mid == int(tmdb_id):
                continue
            if mid not in seen or prior > seen[mid][1]:
                card = _tmdb_result_to_card(raw)
                seen[mid] = (card, prior)
    return list(seen.values())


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
        "live_tmdb_scoring": bool(TMDB_API_KEY),
    }


@app.get("/api/poster/{tmdb_id}")
async def resolve_live_poster(tmdb_id: int, size: str = Query("w342")):
    """Resolve a fresh TMDB poster URL whenever a legacy 2017 catalog poster_path returns 404."""
    allowed_sizes = {"w185", "w342", "w500"}
    safe_size = size if size in allowed_sizes else "w342"
    data = await tmdb_get(f"/movie/{tmdb_id}", {"language": "en-US"})
    if data and data.get("poster_path"):
        return RedirectResponse(
            url=f"https://image.tmdb.org/t/p/{safe_size}{data['poster_path']}",
            status_code=302,
            headers={"Cache-Control": "public, max-age=86400, s-maxage=604800, stale-while-revalidate=2592000"},
        )
    return Response(status_code=404)


@app.get("/api/meta")
def meta():
    if engine._catalog_loaded:
        return {
            "genres": engine.genres,
            "languages": engine.stats.get("top_languages", []),
            "year_min": engine.stats.get("year_min", 1900),
            "year_max": max(int(engine.stats.get("year_max", 2020)), 2026),
            "mood_presets": MOOD_PRESETS,
            "total_movies": engine.n_movies,
            "tmdb_configured": bool(TMDB_API_KEY),
            "live_tmdb_scoring": bool(TMDB_API_KEY),
        }
    return {
        "genres": sorted(TMDB_GENRE_ID_TO_NAME.values()),
        "languages": [
            {"code": "en", "count": 32269}, {"code": "fr", "count": 2438},
            {"code": "it", "count": 1529}, {"code": "ja", "count": 1350},
            {"code": "de", "count": 1080}, {"code": "es", "count": 994},
            {"code": "ru", "count": 826}, {"code": "hi", "count": 508},
            {"code": "ko", "count": 444}, {"code": "zh", "count": 409},
        ],
        "year_min": 1888,
        "year_max": 2026,
        "mood_presets": MOOD_PRESETS,
        "total_movies": 45421,
        "tmdb_configured": bool(TMDB_API_KEY),
        "live_tmdb_scoring": bool(TMDB_API_KEY),
    }


@app.get("/api/stats")
def stats():
    engine.ensure_catalog_loaded()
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

    engine.ensure_catalog_loaded()
    _, fallback = engine.browse_local(preset=local_map[category], limit=limit)
    return fallback


@app.get("/api/browse")
async def browse(
    preset: str = Query("popular"),
    genres: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
    language: Optional[str] = Query(None),
    max_runtime: Optional[int] = Query(None, ge=1, le=600),
    sort_by: Optional[str] = Query(None),
    include_new: bool = Query(True),
    offset: int = Query(0, ge=0, le=5000),
    limit: int = Query(24, ge=1, le=60),
):
    parsed_genres = _parse_genres_param(genres)

    # Query live TMDB Discover so filtering/browsing includes brand-new 2018-2026+ releases!
    use_tmdb = (
        include_new
        and bool(TMDB_API_KEY)
        and preset not in {"classics"}
        and (year_max is None or year_max >= 2018)
    )
    if use_tmdb:
        tmdb_sort_map = {
            "popularity": "popularity.desc",
            "rating": "vote_average.desc",
            "weighted": "vote_average.desc",
            "votes": "vote_count.desc",
            "newest": "primary_release_date.desc",
            "revenue": "revenue.desc",
        }
        chosen_sort = sort_by or (
            "vote_average.desc" if preset in {"top_rated", "hidden_gems"}
            else "revenue.desc" if preset == "blockbusters"
            else "primary_release_date.desc" if preset in {"newest", "upcoming", "now_playing"}
            else "popularity.desc"
        )
        page = (offset // 20) + 1
        params: dict[str, Any] = {
            "language": "en-US",
            "include_adult": "false",
            "sort_by": tmdb_sort_map.get(chosen_sort, "popularity.desc"),
            "page": page,
        }
        if preset == "hidden_gems":
            params["vote_average.gte"] = max(min_rating, 7.2)
            params["vote_count.gte"] = 50
            params["vote_count.lte"] = 1800
        elif preset in {"top_rated"} or chosen_sort in {"rating", "weighted"}:
            params["vote_count.gte"] = 250
        elif preset in {"newest"}:
            params["primary_release_date.lte"] = "2026-12-31"
            params["vote_count.gte"] = 25
        else:
            params["vote_count.gte"] = 50

        if parsed_genres:
            g_ids = [str(TMDB_GENRE_NAME_TO_ID[g.lower()]) for g in parsed_genres if g.lower() in TMDB_GENRE_NAME_TO_ID]
            if g_ids:
                params["with_genres"] = ",".join(g_ids)
        if min_rating > 0:
            params["vote_average.gte"] = max(params.get("vote_average.gte", 0.0), min_rating)
        if year_min is not None:
            params["primary_release_date.gte"] = f"{year_min}-01-01"
        if year_max is not None:
            params["primary_release_date.lte"] = f"{year_max}-12-31"
        if language and language.strip().lower() not in {"all", "any", ""}:
            params["with_original_language"] = language.strip().lower()
        if max_runtime is not None and max_runtime > 0:
            params["with_runtime.lte"] = max_runtime

        data = await tmdb_get("/discover/movie", params)
        if data and data.get("results"):
            cards = [_tmdb_result_to_card(m) for m in data["results"][:limit]]
            if limit > 20 and int(data.get("total_pages") or 1) > page:
                params_p2 = dict(params, page=page + 1)
                data2 = await tmdb_get("/discover/movie", params_p2)
                if data2 and data2.get("results"):
                    seen = {c["tmdb_id"] for c in cards}
                    for m in data2["results"]:
                        c = _tmdb_result_to_card(m)
                        if c["tmdb_id"] not in seen:
                            cards.append(c)
                        if len(cards) >= limit:
                            break
            return {
                "total": int(data.get("total_results") or len(cards)),
                "offset": offset,
                "limit": limit,
                "source": "tmdb_live",
                "results": cards[:limit],
            }

    total, items = engine.browse_local(
        preset=preset,
        genres=parsed_genres,
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
        max_runtime=max_runtime,
        sort_by=sort_by,
        offset=offset,
        limit=limit,
    )
    return {"total": total, "offset": offset, "limit": limit, "source": "catalog", "results": items}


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
    merged: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    has_filters = any([parsed_genres, min_rating > 0, year_min, year_max, language])

    # Lead with LIVE TMDB results first, and SKIP the 45k catalog unpack/scan
    # when TMDB already filled the requested limit (cuts cold search by ~600ms!).
    if include_tmdb and TMDB_API_KEY and not has_filters:
        tmdb_data = await tmdb_get(
            "/search/movie",
            {"query": query, "include_adult": "false", "language": "en-US", "page": 1},
        )
        if tmdb_data and tmdb_data.get("results"):
            for m in tmdb_data["results"]:
                mid = int(m["id"])
                if mid not in seen_ids:
                    merged.append(_tmdb_result_to_card(m))
                    seen_ids.add(mid)
                if len(merged) >= limit:
                    break

    if len(merged) < limit:
        local_results = engine.search_local(
            query=query,
            limit=limit,
            genres=parsed_genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
        )
        for m in local_results:
            if len(merged) >= limit:
                break
            mid = int(m["tmdb_id"])
            if mid not in seen_ids:
                merged.append(m)
                seen_ids.add(mid)

    return {
        "query": query,
        "count": len(merged),
        "tmdb_included": bool(include_tmdb and TMDB_API_KEY and not has_filters),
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
    include_new: bool = Query(True),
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
    parsed_genres = _parse_genres_param(genres)

    # Fire live TMDB /recommendations + /similar IN PARALLEL with seed metadata lookup
    # when tmdb_id is known (eliminates an entire sequential TMDB round-trip!).
    want_live = bool(include_new and TMDB_API_KEY and (year_max is None or year_max >= 2018))
    if want_live and tmdb_id is not None:
        seed_res, rec_resp, sim_resp = await asyncio.gather(
            get_movie_vector_and_meta(tmdb_id=tmdb_id, title=title),
            tmdb_get(f"/movie/{int(tmdb_id)}/recommendations", {"language": "en-US", "page": 1}),
            tmdb_get(f"/movie/{int(tmdb_id)}/similar", {"language": "en-US", "page": 1}),
        )
        seed, q_terms, q_weights, seed_genres, seed_col_id = seed_res
        prefetched_raw = (rec_resp, sim_resp)
    else:
        seed, q_terms, q_weights, seed_genres, seed_col_id = await get_movie_vector_and_meta(
            tmdb_id=tmdb_id,
            title=title,
        )
        prefetched_raw = None

    if seed is None or q_terms is None or len(q_terms) == 0:
        return {
            "source": "unavailable",
            "seed": seed,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "results": [],
        }

    seed_id = int(seed["tmdb_id"])
    catalog_recs = engine.recommend_from_vector(
        q_terms=q_terms,
        q_weights=q_weights,
        top_n=max(top_n * 2, 24),
        quality_weight=quality_weight,
        same_franchise_boost=0.20,
        seed_collection_id=seed_col_id,
        seed_genres=seed_genres,
        exclude_ids={seed_id},
        genres=parsed_genres,
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
        max_runtime=max_runtime,
    )

    live_recs: list[dict[str, Any]] = []
    if want_live:
        if prefetched_raw is not None:
            seen_cand: dict[int, tuple[dict[str, Any], float]] = {}
            for resp, prior in zip(prefetched_raw, (0.09, 0.05)):
                if not isinstance(resp, dict):
                    continue
                for raw in (resp.get("results") or [])[:20]:
                    if not raw.get("id") or not raw.get("title"):
                        continue
                    mid = int(raw["id"])
                    if mid == seed_id:
                        continue
                    if mid not in seen_cand or prior > seen_cand[mid][1]:
                        seen_cand[mid] = (_tmdb_result_to_card(raw), prior)
            raw_candidates = list(seen_cand.values())
        else:
            raw_candidates = await fetch_live_candidates_for_seed(seed_id, seed_genres)
        q_map = {int(t): float(w) for t, w in zip(q_terms, q_weights)}
        for card, prior in raw_candidates:
            if not _passes_candidate_filters(
                card,
                genres=parsed_genres,
                min_rating=min_rating,
                year_min=year_min,
                year_max=year_max,
                language=language,
            ):
                continue
            scored = engine.score_live_candidate(
                q_map=q_map,
                seed_genres=seed_genres,
                seed_collection_id=seed_col_id,
                candidate=card,
                quality_weight=quality_weight,
                same_franchise_boost=0.20,
                tmdb_prior=prior,
            )
            live_recs.append(scored)

    merged = _merge_catalog_and_live(catalog_recs, live_recs, top_n=top_n, exclude_ids={seed_id})
    has_live = any(r.get("source_type") == "tmdb_live" for r in merged)
    source = "hybrid_live" if has_live else ("tmdb_live" if not seed.get("in_local_dataset", True) else "hybrid_tfidf")

    return {
        "source": source,
        "seed": seed,
        "live_candidates_scored": len(live_recs),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": merged,
    }


@app.get("/api/recommend/mood")
async def recommend_mood(
    query: str = Query(..., min_length=2),
    top_n: int = Query(18, ge=1, le=40),
    quality_weight: float = Query(0.24, ge=0.0, le=0.6),
    include_new: bool = Query(True),
    genres: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=10.0),
    year_min: Optional[int] = Query(None, ge=1880, le=2030),
    year_max: Optional[int] = Query(None, ge=1880, le=2030),
    language: Optional[str] = Query(None),
    max_runtime: Optional[int] = Query(None, ge=1, le=600),
    min_votes: int = Query(20, ge=0, le=5000),
):
    t0 = time.perf_counter()
    parsed_genres = _parse_genres_param(genres)
    q_terms, q_weights, matched_tokens = engine.vectorize_text(query)
    catalog_recs = engine.recommend_from_vector(
        q_terms=q_terms,
        q_weights=q_weights,
        top_n=max(top_n * 2, 24),
        quality_weight=quality_weight,
        genres=parsed_genres,
        min_rating=min_rating,
        year_min=year_min,
        year_max=year_max,
        language=language,
        max_runtime=max_runtime,
        min_votes=min_votes,
    ) if len(q_terms) else []

    live_recs: list[dict[str, Any]] = []
    if include_new and TMDB_API_KEY and len(q_terms) and (year_max is None or year_max >= 2018):
        inferred_gids = _infer_mood_genre_ids(query)
        inferred_names = {TMDB_GENRE_ID_TO_NAME[g] for g in inferred_gids if g in TMDB_GENRE_ID_TO_NAME}
        tasks = [
            tmdb_get(
                "/discover/movie",
                {
                    "primary_release_date.gte": f"{max(2018, year_min or 2018)}-01-01",
                    "sort_by": "popularity.desc",
                    "vote_count.gte": max(min_votes, 80),
                    "language": "en-US",
                    **({"with_genres": "|".join(str(g) for g in inferred_gids[:2])} if inferred_gids else {}),
                    "page": 1,
                },
            ),
        ]
        # Only query TMDB title search for short phrases (long mood descriptions won't match titles)
        if len(query.split()) <= 3:
            tasks.append(tmdb_get("/search/movie", {"query": query, "include_adult": "false", "language": "en-US", "page": 1}))
        elif inferred_gids:
            tasks.append(
                tmdb_get(
                    "/discover/movie",
                    {
                        "primary_release_date.gte": "2019-01-01",
                        "sort_by": "vote_average.desc",
                        "vote_count.gte": 300,
                        "with_genres": str(inferred_gids[0]),
                        "language": "en-US",
                        "page": 1,
                    },
                )
            )
        responses = await asyncio.gather(*tasks, return_exceptions=True)
        q_map = {int(t): float(w) for t, w in zip(q_terms, q_weights)}
        seen_live: set[int] = set()
        for resp in responses:
            if isinstance(resp, Exception) or not isinstance(resp, dict):
                continue
            for raw in (resp.get("results") or [])[:20]:
                mid = raw.get("id")
                if not mid or int(mid) in seen_live:
                    continue
                seen_live.add(int(mid))
                card = _tmdb_result_to_card(raw)
                if not _passes_candidate_filters(
                    card,
                    genres=parsed_genres,
                    min_rating=min_rating,
                    year_min=year_min,
                    year_max=year_max,
                    language=language,
                ):
                    continue
                scored = engine.score_live_candidate(
                    q_map=q_map,
                    seed_genres=inferred_names,
                    seed_collection_id=0,
                    candidate=card,
                    quality_weight=quality_weight,
                    same_franchise_boost=0.0,
                    tmdb_prior=0.015,
                )
                # Keep only live candidates with genuine term or mood overlap
                if scored["raw_cosine"] >= 0.05 or (scored["shared_genres"] and scored["raw_cosine"] >= 0.02):
                    live_recs.append(scored)

    merged = _merge_catalog_and_live(catalog_recs, live_recs, top_n=top_n, exclude_ids=set())
    return {
        "query": query,
        "matched_terms": matched_tokens,
        "live_candidates_scored": len(live_recs),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": merged,
    }


@app.post("/api/recommend/blend")
async def recommend_blend(payload: BlendRequest):
    t0 = time.perf_counter()
    # Resolve every seed (supporting BOTH historical catalog AND brand-new 2018-2026 TMDB movies!)
    resolved = await asyncio.gather(*(get_movie_vector_and_meta(tmdb_id=tid) for tid in payload.tmdb_ids))
    seeds: list[dict[str, Any]] = []
    vectors = []
    seed_genres: set[str] = set()
    seed_ids: set[int] = set()

    for card, q_t, q_w, g_set, _ in resolved:
        if card is None or q_t is None or len(q_t) == 0:
            continue
        mid = int(card["tmdb_id"])
        if mid in seed_ids:
            continue
        seed_ids.add(mid)
        seeds.append(card)
        vectors.append((q_t, q_w))
        seed_genres.update(g_set)

    if not vectors:
        return {"seeds": [], "live_candidates_scored": 0, "latency_ms": 0.0, "results": []}

    c_terms, c_weights = engine.blend_vectors(vectors, max_terms=140)
    catalog_recs = engine.recommend_from_vector(
        q_terms=c_terms,
        q_weights=c_weights,
        top_n=max(payload.top_n * 2, 24),
        quality_weight=payload.quality_weight,
        seed_genres=seed_genres,
        exclude_ids=seed_ids,
        genres=payload.genres,
        min_rating=payload.min_rating,
        year_min=payload.year_min,
        year_max=payload.year_max,
        language=payload.language,
        max_runtime=payload.max_runtime,
        min_votes=15,
    )

    live_recs: list[dict[str, Any]] = []
    if payload.include_new and TMDB_API_KEY and (payload.year_max is None or payload.year_max >= 2018):
        cand_lists = await asyncio.gather(
            *(fetch_live_candidates_for_seed(int(s["tmdb_id"]), seed_genres, include_recent_discover=(i == 0)) for i, s in enumerate(seeds[:3]))
        )
        q_map = {int(t): float(w) for t, w in zip(c_terms, c_weights)}
        seen_live: dict[int, tuple[dict[str, Any], float]] = {}
        for clist in cand_lists:
            for card, prior in clist:
                mid = int(card["tmdb_id"])
                if mid in seed_ids:
                    continue
                if mid not in seen_live or prior > seen_live[mid][1]:
                    seen_live[mid] = (card, prior)
        for card, prior in seen_live.values():
            if not _passes_candidate_filters(
                card,
                genres=payload.genres,
                min_rating=payload.min_rating,
                year_min=payload.year_min,
                year_max=payload.year_max,
                language=payload.language,
            ):
                continue
            live_recs.append(
                engine.score_live_candidate(
                    q_map=q_map,
                    seed_genres=seed_genres,
                    seed_collection_id=0,
                    candidate=card,
                    quality_weight=payload.quality_weight,
                    same_franchise_boost=0.0,
                    tmdb_prior=prior * 0.7,
                )
            )

    merged = _merge_catalog_and_live(catalog_recs, live_recs, top_n=payload.top_n, exclude_ids=seed_ids)
    return {
        "seeds": seeds,
        "live_candidates_scored": len(live_recs),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "results": merged,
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
    # Build TF-IDF vectors for BOTH catalog AND live post-2017 TMDB movies!
    vectors: dict[int, tuple[Any, Any]] = {}
    for m in movies:
        mid = int(m["tmdb_id"])
        local_idx = engine.tmdb_to_idx.get(mid)
        if local_idx is not None:
            vectors[mid] = engine._get_movie_sparse(local_idx)
        else:
            vectors[mid] = engine.vectorize_movie_metadata(
                title=m.get("title") or "",
                overview=m.get("overview") or "",
                tagline=m.get("tagline") or "",
                genres=[g.get("name", "") for g in (m.get("genres") or []) if g.get("name")],
                collection_name=(m.get("collection") or {}).get("name") or "",
                studios=m.get("studios") or [],
                keywords=m.get("keywords") or [],
            )

    pairs = []
    for i in range(len(tmdb_ids)):
        for j in range(i + 1, len(tmdb_ids)):
            ta, wa = vectors[tmdb_ids[i]]
            tb, wb = vectors[tmdb_ids[j]]
            dot, shared, shared_studios = engine.score_sparse_pair(ta, wa, tb, wb, limit=6)
            pairs.append({
                "id_a": tmdb_ids[i],
                "id_b": tmdb_ids[j],
                "similarity_percent": round(dot * 100, 1) if len(ta) and len(tb) else None,
                "shared_keywords": shared,
                "shared_studios": shared_studios,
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

    sim_resp = await recommend_similar(
        tmdb_id=resolved_id,
        title=details.title,
        top_n=tfidf_top_n,
        quality_weight=0.20,
        include_new=True,
        genres=None,
        min_rating=0.0,
        year_min=None,
        year_max=None,
        language=None,
        max_runtime=None,
    )
    recs = sim_resp.get("results") or []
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
