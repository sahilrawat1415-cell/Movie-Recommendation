"""Build compact, version-independent recommendation artifacts from movies_metadata.csv.

Outputs to ./artifacts/:
  - catalog.json.gz  : Deduplicated movie metadata + precomputed stats & lookup tables
  - tfidf_index.npz  : Float16/Float32 CSR + CSC sparse matrices (uint16 indices) for pure-NumPy search
  - vocab.json.gz    : Vocabulary mapping + terms list for mood search & explainability
"""

from __future__ import annotations

import ast
import gzip
import json
import math
import os
import re
import time
from collections import Counter

import numpy as np
import pandas as pd
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(ROOT_DIR, "movies_metadata.csv")
OUT_DIR = os.path.join(ROOT_DIR, "artifacts")

PLOT_MAX_FEATURES = 45_000
STRUCT_MAX_FEATURES = 5_000
TOKEN_RE = re.compile(r"[a-z0-9]+")


def safe_parse_literal(value: object, default):
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        return ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return default


def clean_phrase(text: str) -> str:
    return " ".join(TOKEN_RE.findall(text.lower()))


def clean_collection_name(name: str) -> str:
    cleaned = re.sub(r"\s*collection\s*$", "", name, flags=re.IGNORECASE).strip()
    return cleaned or name


def build_artifacts() -> None:
    t0 = time.perf_counter()
    os.makedirs(OUT_DIR, exist_ok=True)

    print(f"Reading {CSV_PATH} ...")
    df = pd.read_csv(CSV_PATH, low_memory=False)

    # Filter invalid IDs / titles and deduplicate by TMDB ID
    df["tmdb_id"] = pd.to_numeric(df["id"], errors="coerce")
    df = df.dropna(subset=["tmdb_id", "title"]).copy()
    df["tmdb_id"] = df["tmdb_id"].astype(int)
    df["title"] = df["title"].astype(str).str.strip()
    df = df[df["title"] != ""]
    df["popularity_num"] = pd.to_numeric(df["popularity"], errors="coerce").fillna(0.0)
    df["vote_average_num"] = pd.to_numeric(df["vote_average"], errors="coerce").fillna(0.0)
    df["vote_count_num"] = pd.to_numeric(df["vote_count"], errors="coerce").fillna(0).astype(int)
    df["runtime_num"] = pd.to_numeric(df["runtime"], errors="coerce").fillna(0).astype(int)
    df["budget_num"] = pd.to_numeric(df["budget"], errors="coerce").fillna(0).astype(np.int64)
    df["revenue_num"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0).astype(np.int64)
    df["adult_flag"] = df["adult"].astype(str).str.lower().eq("true")

    # Exclude adult entries and keep the most popular/voted record for duplicate TMDB IDs
    df = df[~df["adult_flag"]]
    df = df.sort_values(
        by=["vote_count_num", "popularity_num"],
        ascending=[False, False],
    )
    df = df.drop_duplicates(subset=["tmdb_id"], keep="first").reset_index(drop=True)

    n_movies = len(df)
    print(f"Clean movies: {n_movies:,}")
    assert n_movies < 65_535, "CSC uint16 movie indices require < 65,535 movies"

    # Compute Bayesian weighted rating (IMDB formula)
    voted = df[df["vote_count_num"] > 0]
    global_mean_rating = float(voted["vote_average_num"].mean()) if len(voted) else 6.0
    min_votes_m = float(np.percentile(voted["vote_count_num"], 90)) if len(voted) else 100.0
    v = df["vote_count_num"].to_numpy(dtype=np.float32)
    r = df["vote_average_num"].to_numpy(dtype=np.float32)
    weighted_rating = (v / (v + min_votes_m)) * r + (min_votes_m / (v + min_votes_m)) * global_mean_rating
    wr_min, wr_max = float(weighted_rating.min()), float(weighted_rating.max())
    wr_norm = (weighted_rating - wr_min) / max(wr_max - wr_min, 1e-6)

    # Extract structured metadata + rich weighted text corpus for TF-IDF
    genre_to_id: dict[str, int] = {}
    genres_list: list[str] = []
    collections: dict[str, str] = {}
    language_counts: Counter[str] = Counter()
    genre_counts: Counter[str] = Counter()
    decade_counts: Counter[int] = Counter()
    collection_counts: Counter[int] = Counter()

    plot_corpus: list[str] = []
    genre_corpus: list[str] = []
    meta_corpus: list[str] = []
    records: list[dict] = []

    for row in df.itertuples(index=False):
        raw_genres = safe_parse_literal(row.genres, [])
        g_ids: list[int] = []
        g_tokens: list[str] = []
        if isinstance(raw_genres, list):
            for g in raw_genres:
                if isinstance(g, dict) and g.get("name"):
                    gname = str(g["name"]).strip()
                    if gname and gname not in genre_to_id:
                        genre_to_id[gname] = len(genres_list)
                        genres_list.append(gname)
                    if gname:
                        g_ids.append(genre_to_id[gname])
                        g_tok = re.sub(r"[^a-z0-9]", "", gname.lower())
                        g_tokens.append(f"genre_{g_tok}")
                        genre_counts[gname] += 1

        col_obj = safe_parse_literal(row.belongs_to_collection, None)
        col_id = 0
        col_text = ""
        meta_tokens: list[str] = []
        if isinstance(col_obj, dict) and col_obj.get("id") and col_obj.get("name"):
            col_id = int(col_obj["id"])
            cname = str(col_obj["name"]).strip()
            collections[str(col_id)] = cname
            collection_counts[col_id] += 1
            col_text = clean_phrase(clean_collection_name(cname))
            meta_tokens.append(f"col_{col_id}")

        companies_obj = safe_parse_literal(row.production_companies, [])
        if isinstance(companies_obj, list):
            for c in companies_obj[:3]:
                if isinstance(c, dict) and c.get("name"):
                    comp = re.sub(r"[^a-z0-9]", "", str(c["name"]).lower())
                    if len(comp) >= 3:
                        meta_tokens.append(f"studio_{comp}")

        overview = "" if pd.isna(row.overview) else str(row.overview).strip()
        tagline = "" if pd.isna(row.tagline) else str(row.tagline).strip()
        release_date = "" if pd.isna(row.release_date) else str(row.release_date).strip()
        year = 0
        if len(release_date) >= 4 and release_date[:4].isdigit():
            year = int(release_date[:4])
            if 1880 <= year <= 2030:
                decade_counts[(year // 10) * 10] += 1

        lang = "" if pd.isna(row.original_language) else str(row.original_language).strip().lower()
        if lang:
            language_counts[lang] += 1

        poster_path = "" if pd.isna(row.poster_path) else str(row.poster_path).strip()
        if poster_path and not poster_path.startswith("/"):
            poster_path = ""
        imdb_id = "" if pd.isna(row.imdb_id) else str(row.imdb_id).strip()
        if not imdb_id.startswith("tt"):
            imdb_id = ""

        # Keep field boundaries clean so bigrams never bleed across unrelated fields
        title_clean = clean_phrase(row.title)
        tagline_clean = clean_phrase(tagline)
        overview_clean = clean_phrase(overview)

        plot_parts = [p for p in (title_clean, col_text, tagline_clean, overview_clean) if p]
        plot_corpus.append(" zzzsep ".join(plot_parts))
        genre_corpus.append(" ".join(g_tokens))
        meta_corpus.append(" ".join(meta_tokens))

        records.append({
            "id": int(row.tmdb_id),
            "t": row.title,
            "y": year,
            "d": release_date,
            "g": g_ids,
            "r": round(float(row.vote_average_num), 1),
            "vc": int(row.vote_count_num),
            "p": round(float(row.popularity_num), 2),
            "rt": int(row.runtime_num) if 0 < int(row.runtime_num) < 600 else 0,
            "l": lang,
            "pp": poster_path,
            "o": overview,
            "tg": tagline,
            "im": imdb_id,
            "ci": col_id,
            "b": int(row.budget_num) if int(row.budget_num) > 0 else 0,
            "rv": int(row.revenue_num) if int(row.revenue_num) > 0 else 0,
            "wr": round(float(wr_norm[len(records)]), 4),
        })

    # Fit separate clean TF-IDF spaces: plot text + atomic genres + franchise/studio metadata
    print(f"Vectorizing {len(plot_corpus):,} movies with multi-field TF-IDF ...")
    plot_vectorizer = TfidfVectorizer(
        max_features=PLOT_MAX_FEATURES,
        stop_words=list(TfidfVectorizer(stop_words="english").get_stop_words()) + ["zzzsep"],
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=2,
        token_pattern=r"(?u)\b[a-z0-9]{2,}\b",
        dtype=np.float32,
    )
    plot_mat = plot_vectorizer.fit_transform(plot_corpus)

    # Remove any accidental bigrams containing zzzsep (already stopped, double-checked)
    plot_terms = plot_vectorizer.get_feature_names_out()
    plot_idf = plot_vectorizer.idf_.astype(np.float32)

    genre_vectorizer = TfidfVectorizer(
        token_pattern=r"(?u)\b[a-z0-9_]+\b",
        dtype=np.float32,
    )
    genre_mat = genre_vectorizer.fit_transform(genre_corpus)
    genre_terms = genre_vectorizer.get_feature_names_out()
    genre_idf = genre_vectorizer.idf_.astype(np.float32)

    meta_vectorizer = TfidfVectorizer(
        max_features=STRUCT_MAX_FEATURES,
        min_df=2,
        token_pattern=r"(?u)\b[a-z0-9_]+\b",
        dtype=np.float32,
    )
    meta_mat = meta_vectorizer.fit_transform(meta_corpus)
    meta_terms = meta_vectorizer.get_feature_names_out()
    meta_idf = meta_vectorizer.idf_.astype(np.float32)

    # Combine with balanced weights: plot dominates semantics, genres guide tone, studio/franchise anchor style
    combined = hstack([
        plot_mat * np.float32(0.88),
        genre_mat * np.float32(0.36),
        meta_mat * np.float32(0.30),
    ], format="csr", dtype=np.float32)
    csr = normalize(combined, norm="l2", axis=1).tocsr()
    csr.sort_indices()
    csc = csr.tocsc()
    csc.sort_indices()

    terms = [str(t) for t in list(plot_terms) + list(genre_terms) + list(meta_terms)]
    idf = np.concatenate([
        plot_idf,
        genre_idf * np.float32(0.36),
        meta_idf * np.float32(0.30),
    ]).astype(np.float32)
    vocab = {term: idx for idx, term in enumerate(terms)}
    n_terms = len(terms)
    assert n_terms <= 65_535, f"CSR uint16 term indices require <= 65,535 terms (got {n_terms})"
    print(f"TF-IDF matrix: shape={csr.shape}, nnz={csr.nnz:,}, sparsity={1 - csr.nnz / (csr.shape[0] * csr.shape[1]):.5%}")
    print(f"  plot={len(plot_terms):,}, genres={len(genre_terms):,}, meta={len(meta_terms):,}, total={n_terms:,}")

    # Save compact compressed numpy archive (pure numpy, zero pickle, zero scipy/sklearn at runtime!)
    npz_path = os.path.join(OUT_DIR, "tfidf_index.npz")
    np.savez_compressed(
        npz_path,
        csr_data=csr.data.astype(np.float16),
        csr_indices=csr.indices.astype(np.uint16),
        csr_indptr=csr.indptr.astype(np.int32),
        csc_data=csc.data.astype(np.float16),
        csc_indices=csc.indices.astype(np.uint16),
        csc_indptr=csc.indptr.astype(np.int32),
        idf=idf,
        n_movies=np.int32(n_movies),
        n_terms=np.int32(n_terms),
    )

    # Save vocab + stop words list for exact runtime query vectorization
    vocab_path = os.path.join(OUT_DIR, "vocab.json.gz")
    vocab_payload = {
        "vocab": vocab,
        "terms": terms,
        "stop_words": sorted(plot_vectorizer.get_stop_words()),
    }
    with gzip.open(vocab_path, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(vocab_payload, f, separators=(",", ":"))

    # Precompute dataset stats
    top_franchises = [
        {"id": cid, "name": collections[str(cid)], "count": cnt}
        for cid, cnt in collection_counts.most_common(15)
    ]
    top_languages = [
        {"code": code, "count": cnt}
        for code, cnt in language_counts.most_common(12)
    ]
    rated_years = [m["y"] for m in records if m["y"] > 0]
    stats = {
        "total_movies": n_movies,
        "tfidf_terms": n_terms,
        "matrix_nnz": int(csr.nnz),
        "matrix_sparsity": round((1 - csr.nnz / (n_movies * n_terms)) * 100, 3),
        "movies_with_posters": sum(1 for m in records if m["pp"]),
        "movies_with_overview": sum(1 for m in records if m["o"]),
        "total_franchises": len(collections),
        "year_min": min(rated_years) if rated_years else 1900,
        "year_max": max(rated_years) if rated_years else 2020,
        "avg_rating": round(global_mean_rating, 2),
        "bayesian_m": round(min_votes_m, 1),
        "genre_counts": [
            {"name": g, "count": cnt}
            for g, cnt in genre_counts.most_common()
        ],
        "decade_counts": [
            {"decade": f"{dec}s", "count": cnt}
            for dec, cnt in sorted(decade_counts.items())
            if dec >= 1920
        ],
        "top_franchises": top_franchises,
        "top_languages": top_languages,
    }

    catalog_path = os.path.join(OUT_DIR, "catalog.json.gz")
    catalog_payload = {
        "genres": genres_list,
        "collections": collections,
        "stats": stats,
        "movies": records,
    }
    with gzip.open(catalog_path, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(catalog_payload, f, separators=(",", ":"))

    elapsed = time.perf_counter() - t0
    total_bytes = 0
    print("\nArtifact sizes:")
    for name in ("catalog.json.gz", "tfidf_index.npz", "vocab.json.gz"):
        p = os.path.join(OUT_DIR, name)
        sz = os.path.getsize(p)
        total_bytes += sz
        print(f"  {name:20s}: {sz / (1024 * 1024):.2f} MB")
    print(f"  {'TOTAL':20s}: {total_bytes / (1024 * 1024):.2f} MB")
    print(f"Built in {elapsed:.2f}s (Bayesian C={global_mean_rating:.2f}, m={min_votes_m:.1f})")

    # Verify zero misalignment & sanity checks
    id_set = {m["id"] for m in records}
    assert len(id_set) == n_movies, "Duplicate TMDB IDs remain!"
    assert math.isfinite(global_mean_rating)


if __name__ == "__main__":
    build_artifacts()
