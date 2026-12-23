"""Pure-NumPy movie recommendation engine backed by compact version-independent artifacts."""

from __future__ import annotations

import gzip
import json
import math
import os
import random
import re
import threading
import time
from collections import Counter
from typing import Any, Optional

import numpy as np

TMDB_IMG_500 = "https://image.tmdb.org/t/p/w500"
TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")
CLEAN_RE = re.compile(r"[a-z0-9]+")


def _norm_title(text: str) -> str:
    return " ".join(CLEAN_RE.findall(str(text).lower()))


def make_img_url(path: Optional[str], size: str = "w342") -> Optional[str]:
    if not path:
        return None
    if path.startswith("http"):
        return path
    return f"https://image.tmdb.org/t/p/{size}{path}"


def _humanize_term(term: str) -> str:
    if term.startswith("studio_"):
        return term[7:].title()
    return term


class MovieEngine:
    """Fast in-memory content & hybrid recommendation engine (zero pandas/scipy/sklearn)."""

    def __init__(self, artifacts_dir: str) -> None:
        self.artifacts_dir = artifacts_dir
        self._lock = threading.Lock()
        self._catalog_loaded = False
        self._index_loaded = False
        self._loaded = False

        self.movies: list[dict[str, Any]] = []
        self.genres: list[str] = []
        self.genre_to_id: dict[str, int] = {}
        self.collections: dict[int, str] = {}
        self.collection_to_indices: dict[int, list[int]] = {}
        self.stats: dict[str, Any] = {}

        self.tmdb_to_idx: dict[int, int] = {}
        self.title_to_indices: dict[str, list[int]] = {}
        self.raw_title_lower: list[str] = []
        self.norm_titles: list[str] = []
        self.genre_masks: list[np.ndarray] = []

        self.n_movies = 0
        self.n_terms = 0
        self.csr_data: np.ndarray = np.empty(0, dtype=np.float32)
        self.csr_indices: np.ndarray = np.empty(0, dtype=np.uint16)
        self.csr_indptr: np.ndarray = np.empty(0, dtype=np.int32)
        self.csc_data: np.ndarray = np.empty(0, dtype=np.float32)
        self.csc_indices: np.ndarray = np.empty(0, dtype=np.uint16)
        self.csc_indptr: np.ndarray = np.empty(0, dtype=np.int32)
        self.idf: np.ndarray = np.empty(0, dtype=np.float32)

        self.vocab: dict[str, int] = {}
        self.terms: list[str] = []
        self.stop_words: set[str] = set()

        # Vectorized filter/sort arrays
        self.years: np.ndarray = np.empty(0, dtype=np.int32)
        self.ratings: np.ndarray = np.empty(0, dtype=np.float32)
        self.vote_counts: np.ndarray = np.empty(0, dtype=np.int32)
        self.popularities: np.ndarray = np.empty(0, dtype=np.float32)
        self.runtimes: np.ndarray = np.empty(0, dtype=np.int32)
        self.revenues: np.ndarray = np.empty(0, dtype=np.int64)
        self.wr_norms: np.ndarray = np.empty(0, dtype=np.float32)
        self.collection_ids: np.ndarray = np.empty(0, dtype=np.int32)
        self.languages: list[str] = []
        self.has_poster: np.ndarray = np.empty(0, dtype=bool)
        self.load_time_ms: float = 0.0

    def ensure_catalog_loaded(self) -> None:
        if self._catalog_loaded:
            return
        with self._lock:
            if self._catalog_loaded:
                return
            t0 = time.perf_counter()

            catalog_path = os.path.join(self.artifacts_dir, "catalog.json.gz")
            with gzip.open(catalog_path, "rt", encoding="utf-8") as f:
                catalog = json.load(f)

            self.genres = catalog["genres"]
            self.genre_to_id = {g: i for i, g in enumerate(self.genres)}
            self.collections = {int(k): v for k, v in catalog["collections"].items()}
            self.stats = catalog["stats"]
            self.movies = catalog["movies"]
            self.n_movies = len(self.movies)

            n = self.n_movies
            years = np.zeros(n, dtype=np.int32)
            ratings = np.zeros(n, dtype=np.float32)
            vote_counts = np.zeros(n, dtype=np.int32)
            popularities = np.zeros(n, dtype=np.float32)
            runtimes = np.zeros(n, dtype=np.int32)
            revenues = np.zeros(n, dtype=np.int64)
            wr_norms = np.zeros(n, dtype=np.float32)
            collection_ids = np.zeros(n, dtype=np.int32)
            has_poster = np.zeros(n, dtype=bool)
            languages: list[str] = []
            raw_title_lower: list[str] = []
            norm_titles: list[str] = []
            genre_masks = [np.zeros(n, dtype=bool) for _ in range(len(self.genres))]

            tmdb_to_idx: dict[int, int] = {}
            title_to_indices: dict[str, list[int]] = {}
            collection_to_indices: dict[int, list[int]] = {}

            for i, m in enumerate(self.movies):
                mid = int(m["id"])
                tmdb_to_idx[mid] = i
                raw_t = m["t"].lower()
                raw_title_lower.append(raw_t)
                norm_t = _norm_title(m["t"])
                norm_titles.append(norm_t)
                if norm_t:
                    title_to_indices.setdefault(norm_t, []).append(i)

                years[i] = m["y"]
                ratings[i] = m["r"]
                vote_counts[i] = m["vc"]
                popularities[i] = m["p"]
                runtimes[i] = m["rt"]
                revenues[i] = m["rv"]
                wr_norms[i] = m["wr"]
                cid = int(m["ci"])
                collection_ids[i] = cid
                if cid:
                    collection_to_indices.setdefault(cid, []).append(i)
                has_poster[i] = bool(m["pp"])
                languages.append(m["l"])
                for gid in m["g"]:
                    genre_masks[gid][i] = True

            self.years = years
            self.ratings = ratings
            self.vote_counts = vote_counts
            self.popularities = popularities
            self.runtimes = runtimes
            self.revenues = revenues
            self.wr_norms = wr_norms
            self.collection_ids = collection_ids
            self.has_poster = has_poster
            self.languages = languages
            self.raw_title_lower = raw_title_lower
            self.norm_titles = norm_titles
            self.genre_masks = genre_masks
            self.tmdb_to_idx = tmdb_to_idx
            self.title_to_indices = title_to_indices
            self.collection_to_indices = collection_to_indices

            self.load_time_ms = round((time.perf_counter() - t0) * 1000, 1)
            self._catalog_loaded = True

    def ensure_loaded(self) -> None:
        self.ensure_catalog_loaded()
        if self._index_loaded:
            return
        with self._lock:
            if self._index_loaded:
                return
            t0 = time.perf_counter()

            index_path = os.path.join(self.artifacts_dir, "tfidf_index.npz")
            vocab_path = os.path.join(self.artifacts_dir, "vocab.json.gz")

            # Keep compact float16 arrays in RAM to slash load time and memory footprint
            with np.load(index_path, allow_pickle=False) as npz:
                self.csr_data = npz["csr_data"]
                self.csr_indices = npz["csr_indices"]
                self.csr_indptr = npz["csr_indptr"]
                self.csc_data = npz["csc_data"]
                self.csc_indices = npz["csc_indices"]
                self.csc_indptr = npz["csc_indptr"]
                self.idf = npz["idf"].astype(np.float32)
                self.n_terms = int(npz["n_terms"])

            with gzip.open(vocab_path, "rt", encoding="utf-8") as f:
                vocab_data = json.load(f)
            self.vocab = vocab_data["vocab"]
            self.terms = vocab_data["terms"]
            self.stop_words = set(vocab_data["stop_words"])

            self.load_time_ms = round(self.load_time_ms + (time.perf_counter() - t0) * 1000, 1)
            self._index_loaded = True
            self._loaded = True

    def format_card(self, idx: int) -> dict[str, Any]:
        m = self.movies[idx]
        cid = int(m["ci"])
        return {
            "tmdb_id": int(m["id"]),
            "title": m["t"],
            "poster_url": make_img_url(m["pp"], size="w500"),
            "release_date": m["d"] or None,
            "year": m["y"] or None,
            "vote_average": m["r"],
            "vote_count": m["vc"],
            "popularity": m["p"],
            "runtime": m["rt"] or None,
            "original_language": m["l"] or None,
            "genres": [self.genres[gid] for gid in m["g"]],
            "collection_id": cid or None,
            "collection_name": self.collections.get(cid) if cid else None,
            "overview": m["o"] or None,
            "source_type": "catalog",
        }

    def format_details(self, idx: int) -> dict[str, Any]:
        m = self.movies[idx]
        cid = int(m["ci"])
        budget = int(m["b"])
        revenue = int(m["rv"])
        roi = round((revenue - budget) / budget * 100, 1) if budget >= 10_000 and revenue > 0 else None
        return {
            "tmdb_id": int(m["id"]),
            "imdb_id": m["im"] or None,
            "title": m["t"],
            "tagline": m["tg"] or None,
            "overview": m["o"] or None,
            "release_date": m["d"] or None,
            "year": m["y"] or None,
            "runtime": m["rt"] or None,
            "original_language": m["l"] or None,
            "vote_average": m["r"],
            "vote_count": m["vc"],
            "popularity": m["p"],
            "budget": budget or None,
            "revenue": revenue or None,
            "roi_percent": roi,
            "poster_url": make_img_url(m["pp"], size="w500"),
            "backdrop_url": None,
            "genres": [{"id": gid, "name": self.genres[gid]} for gid in m["g"]],
            "collection": (
                {"id": cid, "name": self.collections.get(cid, "")} if cid else None
            ),
            "in_local_dataset": True,
        }

    def resolve_idx(
        self,
        tmdb_id: Optional[int] = None,
        title: Optional[str] = None,
    ) -> Optional[int]:
        self.ensure_loaded()
        if tmdb_id is not None and int(tmdb_id) in self.tmdb_to_idx:
            return self.tmdb_to_idx[int(tmdb_id)]
        if title:
            norm = _norm_title(title)
            if norm in self.title_to_indices:
                # Sorted by vote_count DESC at load time, so [0] is the canonical release.
                return self.title_to_indices[norm][0]
            # Strip trailing "(YYYY)" if present
            stripped = re.sub(r"\s*\(\d{4}\)\s*$", "", title).strip()
            norm_s = _norm_title(stripped)
            if norm_s in self.title_to_indices:
                return self.title_to_indices[norm_s][0]
        return None

    def _get_movie_sparse(self, idx: int) -> tuple[np.ndarray, np.ndarray]:
        start = int(self.csr_indptr[idx])
        end = int(self.csr_indptr[idx + 1])
        return self.csr_indices[start:end], self.csr_data[start:end]

    def _cosine_scores(self, q_terms: np.ndarray, q_weights: np.ndarray) -> np.ndarray:
        scores = np.zeros(self.n_movies, dtype=np.float32)
        indptr = self.csc_indptr
        indices = self.csc_indices
        data = self.csc_data
        for t, w in zip(q_terms, q_weights):
            if w == 0.0:
                continue
            ti = int(t)
            s = int(indptr[ti])
            e = int(indptr[ti + 1])
            if s < e:
                scores[indices[s:e]] += data[s:e].astype(np.float32) * float(w)
        return scores

    def _build_filter_mask(
        self,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
        min_votes: int = 0,
    ) -> Optional[np.ndarray]:
        mask: Optional[np.ndarray] = None

        def apply(cond: np.ndarray) -> None:
            nonlocal mask
            mask = cond if mask is None else (mask & cond)

        if genres:
            g_mask = np.zeros(self.n_movies, dtype=bool)
            for g in genres:
                gname = g.strip()
                # Case-insensitive match
                gid = self.genre_to_id.get(gname)
                if gid is None:
                    for name, idx in self.genre_to_id.items():
                        if name.lower() == gname.lower():
                            gid = idx
                            break
                if gid is not None:
                    g_mask |= self.genre_masks[gid]
            if g_mask.any():
                apply(g_mask)
            else:
                return np.zeros(self.n_movies, dtype=bool)

        if min_rating > 0:
            apply(self.ratings >= min_rating)
        if min_votes > 0:
            apply(self.vote_counts >= min_votes)
        if year_min is not None:
            apply(self.years >= int(year_min))
        if year_max is not None:
            apply((self.years > 0) & (self.years <= int(year_max)))
        if max_runtime is not None and max_runtime > 0:
            apply((self.runtimes > 0) & (self.runtimes <= int(max_runtime)))
        if language and language.strip().lower() not in {"all", "any", ""}:
            lang = language.strip().lower()
            lang_mask = np.fromiter((l == lang for l in self.languages), dtype=bool, count=self.n_movies)
            apply(lang_mask)

        return mask

    def _shared_signals(
        self,
        q_map: dict[int, float],
        candidate_idx: int,
        limit: int = 4,
    ) -> tuple[list[str], list[str]]:
        c_terms, c_weights = self._get_movie_sparse(candidate_idx)
        kw_contribs: list[tuple[float, str]] = []
        studio_contribs: list[tuple[float, str]] = []
        for t, w in zip(c_terms, c_weights):
            ti = int(t)
            qw = q_map.get(ti)
            if qw is None:
                continue
            term = self.terms[ti]
            if term.startswith("genre_") or term.startswith("col_"):
                continue
            if term.startswith("studio_"):
                studio_contribs.append((float(w) * qw, term[7:]))
                continue
            kw_contribs.append((float(w) * qw, term))
        kw_contribs.sort(key=lambda x: -x[0])
        studio_contribs.sort(key=lambda x: -x[0])
        out: list[str] = []
        seen: set[str] = set()
        for _, term in kw_contribs:
            if term in seen:
                continue
            # Avoid showing redundant unigram when its bigram already explains it
            if any(term in prev for prev in seen if " " in prev):
                continue
            seen.add(term)
            out.append(_humanize_term(term))
            if len(out) >= limit:
                break
        studios = [s.title() for _, s in studio_contribs[:2]]
        return out, studios

    def vectorize_movie_metadata(
        self,
        *,
        title: str = "",
        overview: str = "",
        tagline: str = "",
        genres: Optional[list[str]] = None,
        collection_name: str = "",
        studios: Optional[list[str]] = None,
        keywords: Optional[list[str]] = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Vectorize any movie (including brand-new TMDB releases) into the exact TF-IDF space."""
        self.ensure_loaded()

        # 1. Plot text block (weight 0.88, matching build_artifacts.py)
        col_clean = re.sub(r"\s*collection\s*$", "", collection_name or "", flags=re.IGNORECASE).strip()
        kw_text = " ".join(k for k in (keywords or []) if k)
        plot_parts = [p for p in (title, col_clean, tagline, overview, kw_text) if p]
        plot_counts: Counter[int] = Counter()
        for part in plot_parts:
            cleaned = " ".join(CLEAN_RE.findall(part.lower()))
            toks = [tok for tok in TOKEN_RE.findall(cleaned) if tok not in self.stop_words]
            for tok in toks:
                tid = self.vocab.get(tok)
                if tid is not None:
                    plot_counts[tid] += 1
            for i in range(len(toks) - 1):
                tid = self.vocab.get(f"{toks[i]} {toks[i + 1]}")
                if tid is not None:
                    plot_counts[tid] += 1

        plot_vec: dict[int, float] = {
            tid: (1.0 + math.log(tf)) * float(self.idf[tid])
            for tid, tf in plot_counts.items()
        }
        plot_norm = math.sqrt(sum(v * v for v in plot_vec.values()))
        combined: dict[int, float] = {}
        if plot_norm > 0:
            scale = 0.88 / plot_norm
            for tid, v in plot_vec.items():
                combined[tid] = combined.get(tid, 0.0) + v * scale

        # 2. Genre block (weight 0.36)
        genre_vec: dict[int, float] = {}
        for g in genres or []:
            gtok = f"genre_{re.sub(r'[^a-z0-9]', '', str(g).lower())}"
            tid = self.vocab.get(gtok)
            if tid is not None:
                genre_vec[tid] = float(self.idf[tid])
        g_norm = math.sqrt(sum(v * v for v in genre_vec.values()))
        if g_norm > 0:
            scale = 0.36 / g_norm
            for tid, v in genre_vec.items():
                combined[tid] = combined.get(tid, 0.0) + v * scale

        # 3. Franchise + Studio metadata block (weight 0.30)
        meta_vec: dict[int, float] = {}
        for s in (studios or [])[:3]:
            stok = re.sub(r"[^a-z0-9]", "", str(s).lower())
            if len(stok) >= 3:
                tid = self.vocab.get(f"studio_{stok}")
                if tid is not None:
                    meta_vec[tid] = float(self.idf[tid])
        m_norm = math.sqrt(sum(v * v for v in meta_vec.values()))
        if m_norm > 0:
            scale = 0.30 / m_norm
            for tid, v in meta_vec.items():
                combined[tid] = combined.get(tid, 0.0) + v * scale

        if not combined:
            return np.empty(0, dtype=np.uint16), np.empty(0, dtype=np.float32)

        items = sorted(combined.items())
        q_terms = np.array([t for t, _ in items], dtype=np.uint16)
        q_weights = np.array([w for _, w in items], dtype=np.float32)
        norm = float(np.linalg.norm(q_weights))
        if norm > 0:
            q_weights /= norm
        return q_terms, q_weights

    def _shared_signals_from_sparse(
        self,
        q_map: dict[int, float],
        c_terms: np.ndarray,
        c_weights: np.ndarray,
        limit: int = 4,
    ) -> tuple[float, list[str], list[str]]:
        dot = 0.0
        kw_contribs: list[tuple[float, str]] = []
        studio_contribs: list[tuple[float, str]] = []
        for t, w in zip(c_terms, c_weights):
            ti = int(t)
            qw = q_map.get(ti)
            if qw is None:
                continue
            fw = float(w)
            dot += fw * qw
            term = self.terms[ti]
            if term.startswith("genre_") or term.startswith("col_"):
                continue
            if term.startswith("studio_"):
                studio_contribs.append((fw * qw, term[7:]))
                continue
            kw_contribs.append((fw * qw, term))
        kw_contribs.sort(key=lambda x: -x[0])
        studio_contribs.sort(key=lambda x: -x[0])
        out: list[str] = []
        seen: set[str] = set()
        for _, term in kw_contribs:
            if term in seen:
                continue
            if any(term in prev for prev in seen if " " in prev):
                continue
            seen.add(term)
            out.append(_humanize_term(term))
            if len(out) >= limit:
                break
        studios = [s.title() for _, s in studio_contribs[:2]]
        return dot, out, studios

    def score_sparse_pair(
        self,
        terms_a: np.ndarray,
        weights_a: np.ndarray,
        terms_b: np.ndarray,
        weights_b: np.ndarray,
        limit: int = 6,
    ) -> tuple[float, list[str], list[str]]:
        map_a = {int(t): float(w) for t, w in zip(terms_a, weights_a)}
        return self._shared_signals_from_sparse(map_a, terms_b, weights_b, limit=limit)

    def get_weighted_rating_norm(self, vote_average: float, vote_count: int) -> float:
        """Compute the same normalized Bayesian weighted rating for live TMDB movies."""
        c = float(self.stats.get("avg_rating", 6.0))
        m = float(self.stats.get("bayesian_m", 178.0))
        v = max(0.0, float(vote_count or 0))
        r = max(0.0, min(10.0, float(vote_average or 0.0)))
        wr = (v / (v + m)) * r + (m / (v + m)) * c
        # Dataset normalized range roughly [2.5, 8.5]
        return float(max(0.0, min(1.0, (wr - 2.5) / 6.0)))

    def score_live_candidate(
        self,
        q_map: dict[int, float],
        seed_genres: set[str],
        seed_collection_id: int,
        candidate: dict[str, Any],
        quality_weight: float = 0.20,
        same_franchise_boost: float = 0.20,
        tmdb_prior: float = 0.0,
    ) -> dict[str, Any]:
        """Score a live TMDB movie candidate against ANY seed TF-IDF vector with full explainability."""
        c_genres = [str(g) for g in (candidate.get("genres") or []) if g]
        c_terms, c_weights = self.vectorize_movie_metadata(
            title=candidate.get("title") or "",
            overview=candidate.get("overview") or "",
            tagline=candidate.get("tagline") or "",
            genres=c_genres,
            collection_name=candidate.get("collection_name") or "",
            studios=candidate.get("studios") or [],
            keywords=candidate.get("keywords") or [],
        )
        cos_val, shared_kw, shared_studios = self._shared_signals_from_sparse(
            q_map, c_terms, c_weights, limit=4
        )
        # Blend in a gentle TMDB recommendation-graph prior when candidate comes from TMDB /recommendations
        # so brand-new releases with terse overviews still rank accurately without fabricating 100% scores.
        shared_g = [g for g in c_genres if g in seed_genres] if seed_genres else []
        genre_overlap = (len(shared_g) / max(len(seed_genres | set(c_genres)), 1)) if seed_genres and c_genres else 0.0
        effective_cos = min(0.95, cos_val + tmdb_prior + (0.04 * genre_overlap if tmdb_prior > 0 else 0.0))

        cid = int(candidate.get("collection_id") or 0)
        same_col = bool(seed_collection_id and cid and cid == seed_collection_id)
        wr_norm = self.get_weighted_rating_norm(
            float(candidate.get("vote_average") or 0.0),
            int(candidate.get("vote_count") or 0),
        )
        qw = max(0.0, min(0.6, float(quality_weight)))
        hybrid = (1.0 - qw) * effective_cos + qw * wr_norm + (same_franchise_boost if same_col else 0.0)
        match_pct = min(99, max(5, int(round((effective_cos * 100) + (18 if same_col else 0)))))

        out = dict(candidate)
        out.update({
            "score": round(float(effective_cos), 4),
            "raw_cosine": round(float(cos_val), 4),
            "hybrid_score": round(float(hybrid), 4),
            "match_percent": match_pct,
            "same_franchise": same_col,
            "shared_genres": shared_g,
            "shared_keywords": shared_kw,
            "shared_studios": shared_studios,
            "source_type": "tmdb_live",
        })
        return out

    def recommend_from_vector(
        self,
        q_terms: np.ndarray,
        q_weights: np.ndarray,
        top_n: int = 12,
        quality_weight: float = 0.20,
        same_franchise_boost: float = 0.0,
        seed_collection_id: int = 0,
        seed_genres: Optional[set[str]] = None,
        exclude_ids: Optional[set[int]] = None,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
        min_votes: int = 10,
    ) -> list[dict[str, Any]]:
        """Public helper to rank all 45k local movies against any arbitrary TF-IDF vector (including live TMDB movies)."""
        self.ensure_loaded()
        ex_indices: set[int] = set()
        for eid in exclude_ids or set():
            idx = self.tmdb_to_idx.get(int(eid))
            if idx is not None:
                ex_indices.add(idx)
        seed_gids = {
            gid for g in (seed_genres or set())
            for gid in [self.genre_to_id.get(g)]
            if gid is not None
        }
        return self._rank_from_vector(
            q_terms=q_terms,
            q_weights=q_weights,
            top_n=top_n,
            quality_weight=quality_weight,
            same_franchise_boost=same_franchise_boost,
            seed_collection_id=seed_collection_id,
            seed_genres=seed_gids,
            exclude_indices=ex_indices,
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
            max_runtime=max_runtime,
            min_votes=min_votes,
        )

    def blend_vectors(
        self,
        vectors: list[tuple[np.ndarray, np.ndarray]],
        max_terms: int = 140,
    ) -> tuple[np.ndarray, np.ndarray]:
        acc: dict[int, float] = {}
        for q_t, q_w in vectors:
            for t, w in zip(q_t, q_w):
                ti = int(t)
                acc[ti] = acc.get(ti, 0.0) + float(w)
        if not acc:
            return np.empty(0, dtype=np.uint16), np.empty(0, dtype=np.float32)
        top_items = sorted(acc.items(), key=lambda x: -x[1])[:max_terms]
        q_terms = np.array([t for t, _ in top_items], dtype=np.uint16)
        q_weights = np.array([w for _, w in top_items], dtype=np.float32)
        norm = float(np.linalg.norm(q_weights))
        if norm > 0:
            q_weights /= norm
        return q_terms, q_weights

    def vectorize_text(self, query: str) -> tuple[np.ndarray, np.ndarray, list[str]]:
        """Vectorize free-form text matching sklearn's TfidfVectorizer(ngram=(1,2), sublinear_tf=True)."""
        self.ensure_loaded()
        cleaned = " ".join(CLEAN_RE.findall(query.lower()))
        raw_tokens = [tok for tok in TOKEN_RE.findall(cleaned) if tok not in self.stop_words]
        if not raw_tokens:
            return np.empty(0, dtype=np.uint16), np.empty(0, dtype=np.float32), []

        counts: Counter[int] = Counter()
        matched_tokens: list[str] = []
        # Unigrams
        for tok in raw_tokens:
            tid = self.vocab.get(tok)
            if tid is not None:
                counts[tid] += 1
                if tok not in matched_tokens:
                    matched_tokens.append(tok)
        # Bigrams
        for i in range(len(raw_tokens) - 1):
            bg = f"{raw_tokens[i]} {raw_tokens[i + 1]}"
            tid = self.vocab.get(bg)
            if tid is not None:
                counts[tid] += 1
                if bg not in matched_tokens:
                    matched_tokens.append(bg)

        if not counts:
            return np.empty(0, dtype=np.uint16), np.empty(0, dtype=np.float32), []

        q_terms = np.fromiter(counts.keys(), dtype=np.uint16, count=len(counts))
        q_weights = np.array(
            [(1.0 + math.log(tf)) * float(self.idf[tid]) for tid, tf in counts.items()],
            dtype=np.float32,
        )
        norm = float(np.linalg.norm(q_weights))
        if norm > 0:
            q_weights /= norm
        return q_terms, q_weights, matched_tokens

    def _rank_from_vector(
        self,
        q_terms: np.ndarray,
        q_weights: np.ndarray,
        top_n: int = 12,
        quality_weight: float = 0.20,
        same_franchise_boost: float = 0.0,
        seed_collection_id: int = 0,
        seed_genres: Optional[set[int]] = None,
        exclude_indices: Optional[set[int]] = None,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
        min_votes: int = 0,
    ) -> list[dict[str, Any]]:
        if len(q_terms) == 0:
            return []

        cosine = self._cosine_scores(q_terms, q_weights)
        qw = max(0.0, min(0.6, float(quality_weight)))

        # Require a meaningful minimum similarity before applying quality/franchise boosts
        hybrid = (1.0 - qw) * cosine + qw * self.wr_norms
        if same_franchise_boost > 0 and seed_collection_id:
            hybrid[self.collection_ids == seed_collection_id] += same_franchise_boost

        # When looking up similar movies, gently skip zero-overview/unvoted stub entries
        # unless the user already filtered down by specific constraints.
        if same_franchise_boost > 0 and min_votes == 0:
            real_entry = (self.vote_counts >= 10) | (self.collection_ids == seed_collection_id if seed_collection_id else False)
            hybrid[~real_entry] = -1.0

        # Zero out items with near-zero semantic overlap so pure popularity doesn't hijack results
        hybrid[cosine < 0.04] = -1.0

        mask = self._build_filter_mask(
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
            max_runtime=max_runtime,
            min_votes=min_votes,
        )
        if mask is not None:
            hybrid[~mask] = -1.0

        if exclude_indices:
            for ex in exclude_indices:
                if 0 <= ex < self.n_movies:
                    hybrid[ex] = -1.0

        k = min(max(1, top_n), self.n_movies)
        top_part = np.argpartition(-hybrid, k)[:k]
        top_sorted = top_part[np.argsort(-hybrid[top_part])]

        q_map = {int(t): float(w) for t, w in zip(q_terms, q_weights)}
        results: list[dict[str, Any]] = []
        for idx in top_sorted:
            ii = int(idx)
            h_score = float(hybrid[ii])
            if h_score < 0:
                continue
            cos_val = float(cosine[ii])
            m = self.movies[ii]
            same_col = bool(seed_collection_id and int(m["ci"]) == seed_collection_id)
            shared_g = (
                [self.genres[gid] for gid in m["g"] if gid in seed_genres]
                if seed_genres
                else []
            )
            card = self.format_card(ii)
            # Human-friendly match percentage anchored on cosine + franchise signal
            match_pct = min(99, max(1, int(round((cos_val * 100) + (18 if same_col else 0)))))
            shared_kw, shared_studios = self._shared_signals(q_map, ii, limit=4)
            card.update({
                "score": round(cos_val, 4),
                "hybrid_score": round(h_score, 4),
                "match_percent": match_pct,
                "same_franchise": same_col,
                "shared_genres": shared_g,
                "shared_keywords": shared_kw,
                "shared_studios": shared_studios,
                "source_type": "catalog",
            })
            results.append(card)
        return results

    def recommend_similar(
        self,
        tmdb_id: Optional[int] = None,
        title: Optional[str] = None,
        top_n: int = 12,
        quality_weight: float = 0.15,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
        exclude_ids: Optional[list[int]] = None,
    ) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
        idx = self.resolve_idx(tmdb_id=tmdb_id, title=title)
        if idx is None:
            return None, []
        q_terms, q_weights = self._get_movie_sparse(idx)
        seed = self.movies[idx]
        ex = {idx}
        for eid in exclude_ids or []:
            eidx = self.tmdb_to_idx.get(int(eid))
            if eidx is not None:
                ex.add(eidx)

        recs = self._rank_from_vector(
            q_terms=q_terms,
            q_weights=q_weights,
            top_n=top_n,
            quality_weight=quality_weight,
            same_franchise_boost=0.20,
            seed_collection_id=int(seed["ci"]),
            seed_genres=set(seed["g"]),
            exclude_indices=ex,
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
            max_runtime=max_runtime,
        )
        return self.format_card(idx), recs

    def recommend_mood(
        self,
        query: str,
        top_n: int = 18,
        quality_weight: float = 0.22,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
        min_votes: int = 20,
    ) -> tuple[list[str], list[dict[str, Any]]]:
        q_terms, q_weights, matched_tokens = self.vectorize_text(query)
        if len(q_terms) == 0:
            return [], []
        recs = self._rank_from_vector(
            q_terms=q_terms,
            q_weights=q_weights,
            top_n=top_n,
            quality_weight=quality_weight,
            exclude_indices=None,
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
            max_runtime=max_runtime,
            min_votes=min_votes,
        )
        return matched_tokens, recs

    def recommend_blend(
        self,
        tmdb_ids: list[int],
        top_n: int = 16,
        quality_weight: float = 0.15,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Compute an L2-normalized TF-IDF centroid of 1+ movies for blending or personalization."""
        self.ensure_loaded()
        seed_indices: list[int] = []
        seen: set[int] = set()
        for tid in tmdb_ids:
            idx = self.tmdb_to_idx.get(int(tid))
            if idx is not None and idx not in seen:
                seed_indices.append(idx)
                seen.add(idx)
        if not seed_indices:
            return [], []

        acc: dict[int, float] = {}
        seed_genres: set[int] = set()
        for idx in seed_indices:
            q_t, q_w = self._get_movie_sparse(idx)
            for t, w in zip(q_t, q_w):
                ti = int(t)
                acc[ti] = acc.get(ti, 0.0) + float(w)
            seed_genres.update(self.movies[idx]["g"])

        # Keep top 120 centroid terms for crisp & fast scoring
        top_items = sorted(acc.items(), key=lambda x: -x[1])[:120]
        q_terms = np.array([t for t, _ in top_items], dtype=np.uint16)
        q_weights = np.array([w for _, w in top_items], dtype=np.float32)
        norm = float(np.linalg.norm(q_weights))
        if norm > 0:
            q_weights /= norm

        seeds = [self.format_card(i) for i in seed_indices]
        recs = self._rank_from_vector(
            q_terms=q_terms,
            q_weights=q_weights,
            top_n=top_n,
            quality_weight=quality_weight,
            seed_genres=seed_genres,
            exclude_indices=seen,
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
            max_runtime=max_runtime,
            min_votes=15,
        )
        return seeds, recs

    def get_collection_movies(self, collection_id: int, exclude_tmdb_id: Optional[int] = None) -> list[dict[str, Any]]:
        self.ensure_catalog_loaded()
        indices = self.collection_to_indices.get(int(collection_id), [])
        items = [
            self.format_card(i)
            for i in indices
            if exclude_tmdb_id is None or int(self.movies[i]["id"]) != int(exclude_tmdb_id)
        ]
        items.sort(key=lambda m: m.get("release_date") or "9999")
        return items

    def search_local(
        self,
        query: str,
        limit: int = 24,
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        self.ensure_catalog_loaded()
        q_raw = query.strip().lower()
        q_norm = _norm_title(query)
        if not q_norm:
            return []

        mask = self._build_filter_mask(
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
        )

        q_tokens = q_norm.split()
        scored: list[tuple[float, int]] = []
        for i in range(self.n_movies):
            if mask is not None and not mask[i]:
                continue
            nt = self.norm_titles[i]
            rt = self.raw_title_lower[i]
            if q_norm == nt or q_raw == rt:
                base = 100.0
            elif nt.startswith(q_norm) or rt.startswith(q_raw):
                base = 65.0
            elif q_norm in nt or q_raw in rt:
                base = 40.0
            elif len(q_tokens) > 1 and all(tok in nt for tok in q_tokens):
                base = 28.0
            else:
                continue
            pop_boost = math.log1p(max(0, int(self.vote_counts[i]))) * 2.2
            poster_boost = 1.5 if self.has_poster[i] else 0.0
            scored.append((base + pop_boost + poster_boost, i))

        scored.sort(key=lambda x: -x[0])
        return [self.format_card(i) for _, i in scored[:limit]]

    def browse_local(
        self,
        preset: str = "popular",
        genres: Optional[list[str]] = None,
        min_rating: float = 0.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        language: Optional[str] = None,
        max_runtime: Optional[int] = None,
        sort_by: Optional[str] = None,
        offset: int = 0,
        limit: int = 24,
    ) -> tuple[int, list[dict[str, Any]]]:
        self.ensure_catalog_loaded()
        min_votes = 0
        if preset == "hidden_gems":
            min_rating = max(min_rating, 7.3)
            min_votes = 40
            sort_by = sort_by or "rating"
        elif preset == "classics":
            year_max = year_max or 1995
            min_votes = 150
            sort_by = sort_by or "weighted"
        elif preset == "blockbusters":
            sort_by = sort_by or "revenue"
        elif preset == "top_rated":
            min_votes = 100
            sort_by = sort_by or "weighted"
        elif preset == "newest":
            min_votes = 15
            sort_by = sort_by or "newest"
        else:
            sort_by = sort_by or "popularity"

        mask = self._build_filter_mask(
            genres=genres,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            language=language,
            max_runtime=max_runtime,
            min_votes=min_votes,
        )
        if preset == "hidden_gems":
            gem_mask = self.vote_counts <= 1200
            mask = gem_mask if mask is None else (mask & gem_mask)
        if preset == "blockbusters":
            rev_mask = self.revenues > 0
            mask = rev_mask if mask is None else (mask & rev_mask)

        # Prefer movies with posters for visual browsing when unconstrained
        if mask is None:
            candidate_idx = np.flatnonzero(self.has_poster)
        else:
            with_posters = mask & self.has_poster
            candidate_idx = np.flatnonzero(with_posters if with_posters.sum() >= 10 else mask)

        total = int(len(candidate_idx))
        if total == 0:
            return 0, []

        if sort_by == "rating":
            keys = self.ratings[candidate_idx]
        elif sort_by == "weighted":
            keys = self.wr_norms[candidate_idx]
        elif sort_by == "newest":
            keys = self.years[candidate_idx]
        elif sort_by == "revenue":
            keys = self.revenues[candidate_idx]
        elif sort_by == "votes":
            keys = self.vote_counts[candidate_idx]
        else:
            keys = self.popularities[candidate_idx]

        order = np.argsort(-keys, kind="stable")
        sliced = candidate_idx[order[offset:offset + limit]]
        return total, [self.format_card(int(i)) for i in sliced]

    def surprise_me(
        self,
        genre: Optional[str] = None,
        min_rating: float = 7.0,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
    ) -> Optional[dict[str, Any]]:
        self.ensure_catalog_loaded()
        mask = self._build_filter_mask(
            genres=[genre] if genre else None,
            min_rating=min_rating,
            year_min=year_min,
            year_max=year_max,
            min_votes=80,
        )
        if mask is not None:
            mask &= self.has_poster
        else:
            mask = self.has_poster & (self.vote_counts >= 80)

        candidates = np.flatnonzero(mask)
        if len(candidates) == 0:
            candidates = np.flatnonzero(self.has_poster & (self.vote_counts >= 20))
        if len(candidates) == 0:
            return None
        # Sample from the top 400 by weighted rating for high-quality surprises
        k = min(400, len(candidates))
        top_pool = candidates[np.argpartition(-self.wr_norms[candidates], k - 1)[:k]]
        pick = int(random.choice(top_pool.tolist()))
        return self.format_card(pick)
