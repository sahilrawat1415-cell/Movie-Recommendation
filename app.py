import os
from typing import Any

import requests
import streamlit as st


# ============================================================
# CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="MovieFlix",
    page_icon="🎬",
    layout="wide",
)

API_BASE = os.getenv(
    "API_BASE",
    "https://movie-rec-466x.onrender.com",
).rstrip("/")

TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"


# ============================================================
# STYLING
# ============================================================

st.markdown(
    """
    <style>
        /* ---------- Global ---------- */
        .stApp {
            background: #141414;
            color: #f5f5f5;
        }

        .main .block-container {
            max-width: 1500px;
            padding: 1.5rem 3rem 4rem;
        }

        [data-testid="stHeader"] {
            background: rgba(20, 20, 20, 0.88);
        }

        /* ---------- Sidebar ---------- */
        [data-testid="stSidebar"] {
            background: #0b0b0b;
            border-right: 1px solid #242424;
        }

        [data-testid="stSidebar"] .block-container {
            padding: 1.5rem 1rem;
        }

        [data-testid="stSidebar"] h2 {
            color: #e50914;
            font-weight: 900;
            letter-spacing: -0.5px;
        }

        /* ---------- Typography ---------- */
        .brand {
            color: #e50914;
            font-size: 2rem;
            font-weight: 900;
            letter-spacing: -1px;
            margin-bottom: 0;
        }

        .tagline {
            color: #a3a3a3;
            font-size: 0.9rem;
            margin-top: -0.25rem;
            margin-bottom: 1.25rem;
        }

        .section-title {
            color: #fff;
            font-size: 1.45rem;
            font-weight: 750;
            margin: 1.8rem 0 0.8rem;
        }

        .movie-title {
            color: #f5f5f5;
            font-size: 0.92rem;
            font-weight: 650;
            line-height: 1.2rem;
            min-height: 2.4rem;
            margin: 0.55rem 0 0.3rem;
            overflow: hidden;
        }

        .movie-meta {
            color: #a3a3a3;
            font-size: 0.78rem;
        }

        /* ---------- Search ---------- */
        [data-testid="stTextInput"] input {
            background: #222;
            color: #fff;
            border: 1px solid #444;
            border-radius: 4px;
        }

        [data-testid="stTextInput"] input:focus {
            border-color: #e50914;
            box-shadow: 0 0 0 1px #e50914;
        }

        /* ---------- Buttons ---------- */
        .stButton > button {
            background: #2a2a2a;
            color: #fff;
            border: 1px solid #444;
            border-radius: 4px;
            font-weight: 600;
            transition: all 0.15s ease;
        }

        .stButton > button:hover {
            background: #e50914;
            color: #fff;
            border-color: #e50914;
        }

        /* ---------- Select / Slider ---------- */
        [data-baseweb="select"] > div {
            background: #222;
            border-color: #444;
            color: #fff;
        }

        /* ---------- Movie Cards ---------- */
        .movie-card {
            background: #181818;
            border-radius: 5px;
            overflow: hidden;
            padding-bottom: 0.45rem;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }

        .movie-card:hover {
            transform: translateY(-5px);
            box-shadow: 0 10px 30px rgba(0,0,0,0.45);
        }

        /* ---------- Hero ---------- */
        .hero {
            min-height: 430px;
            display: flex;
            align-items: flex-end;
            padding: 2.5rem;
            border-radius: 8px;
            margin: 0.5rem 0 2rem;
            background:
                linear-gradient(90deg, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.7) 38%, rgba(0,0,0,0.1) 100%),
                linear-gradient(0deg, rgba(20,20,20,0.95) 0%, rgba(20,20,20,0) 45%);
        }

        .hero-content {
            max-width: 620px;
        }

        .hero-kicker {
            color: #e50914;
            font-size: 0.85rem;
            font-weight: 800;
            letter-spacing: 1.4px;
            text-transform: uppercase;
        }

        .hero-title {
            color: #fff;
            font-size: 3rem;
            line-height: 1.05;
            font-weight: 900;
            margin: 0.35rem 0 0.7rem;
        }

        .hero-meta {
            color: #ddd;
            font-size: 0.9rem;
            margin-bottom: 0.8rem;
        }

        .hero-description {
            color: #d0d0d0;
            font-size: 0.98rem;
            line-height: 1.55;
            max-width: 580px;
        }

        /* ---------- Details ---------- */
        .details-panel {
            background: linear-gradient(135deg, #1c1c1c, #111);
            border: 1px solid #2b2b2b;
            border-radius: 8px;
            padding: 1.5rem;
        }

        .details-title {
            color: #fff;
            font-size: 2.5rem;
            font-weight: 850;
            margin-bottom: 0.5rem;
        }

        .details-meta {
            color: #b3b3b3;
            margin-bottom: 1rem;
        }

        .details-overview {
            color: #ddd;
            line-height: 1.65;
        }

        /* ---------- Dividers / alerts ---------- */
        hr {
            border-color: #2b2b2b;
        }

        [data-testid="stAlert"] {
            background: #1f1f1f;
            border-color: #333;
            color: #fff;
        }

        /* ---------- Hide Streamlit chrome ---------- */
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)

# ============================================================
# SESSION STATE
# ============================================================

if "view" not in st.session_state:
    st.session_state.view = "home"

if "selected_tmdb_id" not in st.session_state:
    st.session_state.selected_tmdb_id = None


# ============================================================
# NAVIGATION
# ============================================================

def go_home() -> None:
    """Navigate to the home page."""
    st.session_state.view = "home"
    st.session_state.selected_tmdb_id = None

    st.query_params.clear()
    st.query_params["view"] = "home"

    st.rerun()


def go_to_details(tmdb_id: int) -> None:
    """Navigate to a movie details page."""
    st.session_state.view = "details"
    st.session_state.selected_tmdb_id = int(tmdb_id)

    st.query_params["view"] = "details"
    st.query_params["id"] = str(tmdb_id)

    st.rerun()


def load_url_state() -> None:
    """Restore page state from URL query parameters."""
    view = st.query_params.get("view")
    movie_id = st.query_params.get("id")

    if view in {"home", "details"}:
        st.session_state.view = view

    if movie_id:
        try:
            st.session_state.selected_tmdb_id = int(movie_id)
            st.session_state.view = "details"
        except (TypeError, ValueError):
            pass


load_url_state()


# ============================================================
# API
# ============================================================

@st.cache_data(ttl=30)
def api_get(
    endpoint: str,
    params: dict[str, Any] | None = None,
):
    """Send a GET request to the FastAPI backend."""
    try:
        response = requests.get(
            f"{API_BASE}{endpoint}",
            params=params,
            timeout=20,
        )

        response.raise_for_status()

        return response.json(), None

    except requests.RequestException as exc:
        return None, f"API request failed: {exc}"

    except ValueError:
        return None, "API returned invalid JSON."


# ============================================================
# DATA TRANSFORMATION
# ============================================================

def tmdb_movie_to_card(movie: dict[str, Any]) -> dict[str, Any] | None:
    """Convert a TMDB movie object into the card format used by the UI."""

    movie_id = movie.get("tmdb_id") or movie.get("id")
    title = (movie.get("title") or "").strip()

    if not movie_id or not title:
        return None

    poster_url = movie.get("poster_url")

    if not poster_url and movie.get("poster_path"):
        poster_url = f"{TMDB_IMAGE_BASE}{movie['poster_path']}"

    return {
        "tmdb_id": int(movie_id),
        "title": title,
        "poster_url": poster_url,
        "release_date": movie.get("release_date", ""),
    }


def parse_search_results(
    data: Any,
    keyword: str,
    limit: int = 24,
):
    """
    Convert different API search response formats into:

    suggestions:
        [(label, tmdb_id), ...]

    cards:
        [{tmdb_id, title, poster_url}, ...]
    """

    if isinstance(data, dict):
        movies = data.get("results", [])

    elif isinstance(data, list):
        movies = data

    else:
        return [], []

    cards = []

    for movie in movies:
        if not isinstance(movie, dict):
            continue

        card = tmdb_movie_to_card(movie)

        if card:
            cards.append(card)

    keyword = keyword.strip().lower()

    matching_cards = [
        movie
        for movie in cards
        if keyword in movie["title"].lower()
    ]

    # Prefer exact keyword matches, but never leave the page blank
    final_cards = matching_cards or cards

    suggestions = []

    for movie in final_cards[:10]:
        release_date = movie.get("release_date", "")
        year = release_date[:4]

        label = (
            f"{movie['title']} ({year})"
            if year
            else movie["title"]
        )

        suggestions.append(
            (label, movie["tmdb_id"])
        )

    return suggestions, final_cards[:limit]


def tfidf_to_cards(items: list[dict[str, Any]] | None):
    """Convert TF-IDF recommendation objects into movie cards."""

    cards = []

    for item in items or []:
        tmdb = item.get("tmdb") or {}

        movie_id = tmdb.get("tmdb_id")

        if not movie_id:
            continue

        cards.append(
            {
                "tmdb_id": movie_id,
                "title": (
                    tmdb.get("title")
                    or item.get("title")
                    or "Untitled"
                ),
                "poster_url": tmdb.get("poster_url"),
            }
        )

    return cards


# ============================================================
# MOVIE GRID
# ============================================================

def movie_grid(
    movies: list[dict[str, Any]],
    columns: int = 6,
    key_prefix: str = "movies",
) -> None:
    """Render movies in a Netflix-style poster grid."""

    if not movies:
        st.info("No movies available.")
        return

    for row_start in range(0, len(movies), columns):
        row_movies = movies[row_start:row_start + columns]
        cols = st.columns(columns, gap="small")

        for index, movie in enumerate(row_movies):
            with cols[index]:
                movie_id = movie.get("tmdb_id")
                title = movie.get("title", "Untitled")
                poster_url = movie.get("poster_url")

                if poster_url:
                    st.image(
                        poster_url,
                        use_container_width=True,
                    )
                else:
                    st.markdown(
                        "<div style='height:260px;background:#222;border-radius:5px;'></div>",
                        unsafe_allow_html=True,
                    )

                st.markdown(
                    f"<div class='movie-title'>{title}</div>",
                    unsafe_allow_html=True,
                )

                if st.button(
                    "View",
                    key=f"{key_prefix}_{row_start}_{index}_{movie_id}",
                    use_container_width=True,
                ) and movie_id:
                    go_to_details(movie_id)


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:
    st.markdown("<div class='brand'>MOVIEFLIX</div>", unsafe_allow_html=True)
    st.markdown(
        "<div class='tagline'>Discover your next favorite movie.</div>",
        unsafe_allow_html=True,
    )

    if st.button("Home", use_container_width=True):
        go_home()

    st.divider()

    st.markdown("#### Browse")

    home_category = st.selectbox(
        "Category",
        options=[
            "trending",
            "popular",
            "top_rated",
            "now_playing",
            "upcoming",
        ],
        format_func=lambda value: value.replace("_", " ").title(),
        label_visibility="collapsed",
    )

    grid_columns = st.slider(
        "Posters per row",
        min_value=4,
        max_value=8,
        value=6,
    )

    st.divider()

    st.caption("Powered by your ML recommendation engine + TMDB")


# ============================================================
# HEADER
# ============================================================

st.markdown(
    "<div class='brand'>MOVIEFLIX</div>",
    unsafe_allow_html=True,
)

st.markdown(
    "<div class='tagline'>AI-powered movie discovery and recommendations.</div>",
    unsafe_allow_html=True,
)


# ============================================================
# HOME PAGE
# ============================================================

def render_home() -> None:

    search_query = st.text_input(
        "Search movies",
        placeholder="Try: Avengers, Batman, Interstellar...",
    )

    # --------------------------------------------------------
    # SEARCH
    # --------------------------------------------------------

    if search_query.strip():

        query = search_query.strip()

        if len(query) < 2:
            st.caption("Enter at least 2 characters.")
            return

        data, error = api_get(
            "/tmdb/search",
            params={"query": query},
        )

        if error:
            st.error(error)
            return

        suggestions, results = parse_search_results(
            data,
            query,
            limit=24,
        )

        if suggestions:

            labels = [
                "Select a movie"
            ] + [
                label
                for label, _ in suggestions
            ]

            selected = st.selectbox(
                "Suggestions",
                labels,
            )

            if selected != "Select a movie":

                selected_id = dict(suggestions).get(selected)

                if selected_id:
                    go_to_details(selected_id)

        else:
            st.info("No matching movies found.")

        st.markdown(
            "<h3 class='section-title'>Search Results</h3>",
            unsafe_allow_html=True,
        )

        movie_grid(
            results,
            columns=grid_columns,
            key_prefix="search",
        )

        return

    # --------------------------------------------------------
    # HOME FEED
    # --------------------------------------------------------

    # Use the first available movie as a dynamic hero.
    hero_movies, hero_error = api_get(
        "/home",
        params={
            "category": "trending",
            "limit": 1,
        },
    )

    if not hero_error and hero_movies:
        hero = hero_movies[0]
        hero_title = hero.get("title", "Featured Movie")
        hero_backdrop = hero.get("backdrop_url") or hero.get("poster_url")
        hero_overview = hero.get("overview") or "Discover something new today."

        background_style = (
            f"background-image: linear-gradient(90deg, rgba(0,0,0,.96) 0%, "
            f"rgba(0,0,0,.72) 40%, rgba(0,0,0,.12) 100%), "
            f"linear-gradient(0deg, #141414 0%, rgba(20,20,20,0) 55%), "
            f"url('{hero_backdrop}'); background-size: cover; "
            f"background-position: center;"
        ) if hero_backdrop else "background: linear-gradient(90deg, #1c1c1c, #111);"

        st.markdown(
            f"""
            <div class="hero" style="{background_style}">
                <div class="hero-content">
                    <div class="hero-kicker">Featured</div>
                    <div class="hero-title">{hero_title}</div>
                    <div class="hero-description">{hero_overview}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        hero_id = hero.get("tmdb_id")
        if hero_id and st.button("View Featured Movie", key="hero_movie"):
            go_to_details(hero_id)

    category_name = home_category.replace(
        "_", " "
    ).title()

    st.markdown(
        f"<h3 class='section-title'>{category_name}</h3>",
        unsafe_allow_html=True,
    )

    movies, error = api_get(
        "/home",
        params={
            "category": home_category,
            "limit": 24,
        },
    )

    if error:
        st.error(error)
        return

    if not movies:
        st.info("No movies available.")
        return

    movie_grid(
        movies,
        columns=grid_columns,
        key_prefix="home",
    )


# ============================================================
# DETAILS PAGE
# ============================================================

def render_details() -> None:

    movie_id = st.session_state.selected_tmdb_id

    if not movie_id:
        st.warning("No movie selected.")

        if st.button("Back to Home"):
            go_home()

        return

    if st.button("← Back to Home"):
        go_home()

    data, error = api_get(
        f"/movie/id/{movie_id}"
    )

    if error:
        st.error(error)
        return

    if not data:
        st.warning("Movie details are unavailable.")
        return

    title = data.get("title", "Untitled")
    release_date = data.get("release_date") or "Unknown"

    genres = data.get("genres") or []

    genre_names = [
        genre.get("name", "")
        for genre in genres
        if genre.get("name")
    ]

    genre_text = ", ".join(genre_names) or "Unknown"

    # --------------------------------------------------------
    # MOVIE INFORMATION
    # --------------------------------------------------------

    backdrop_url = data.get("backdrop_url")

    if backdrop_url:
        st.markdown(
            f"""
            <div class="hero" style="
                background-image:
                    linear-gradient(90deg, rgba(0,0,0,.95) 0%, rgba(0,0,0,.65) 45%, rgba(0,0,0,.15) 100%),
                    linear-gradient(0deg, #141414 0%, rgba(20,20,20,0) 60%),
                    url('{backdrop_url}');
                background-size: cover;
                background-position: center;
            ">
                <div class="hero-content">
                    <div class="hero-kicker">Movie Details</div>
                    <div class="hero-title">{title}</div>
                    <div class="hero-meta">{release_date} &nbsp; • &nbsp; {genre_text}</div>
                    <div class="hero-description">
                        {data.get("overview") or "No overview available."}
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    poster_col, info_col = st.columns([1, 2.5], gap="large")

    with poster_col:
        poster_url = data.get("poster_url")

        if poster_url:
            st.image(
                poster_url,
                use_container_width=True,
            )
        else:
            st.info("Poster unavailable.")

    with info_col:
        st.markdown(
            f"<div class='details-title'>{title}</div>",
            unsafe_allow_html=True,
        )

        st.markdown(
            f"<div class='details-meta'>{release_date} &nbsp; • &nbsp; {genre_text}</div>",
            unsafe_allow_html=True,
        )

        st.markdown(
            f"<div class='details-overview'>"
            f"{data.get('overview') or 'No overview available.'}"
            f"</div>",
            unsafe_allow_html=True,
        )


    # --------------------------------------------------------
    # RECOMMENDATIONS
    # --------------------------------------------------------

    st.divider()

    st.markdown("## Recommended Movies")

    if not title:
        st.info(
            "Recommendations cannot be generated because the movie title is unavailable."
        )
        return

    bundle, bundle_error = api_get(
        "/movie/search",
        params={
            "query": title,
            "tfidf_top_n": 12,
            "genre_limit": 12,
        },
    )

    if not bundle_error and bundle:

        tfidf_movies = tfidf_to_cards(
            bundle.get("tfidf_recommendations")
        )

        genre_movies = bundle.get(
            "genre_recommendations",
            [],
        )

        if tfidf_movies:

            st.markdown("### Similar Movies")

            movie_grid(
                tfidf_movies,
                columns=grid_columns,
                key_prefix="tfidf",
            )

        if genre_movies:

            st.markdown("### More Like This")

            movie_grid(
                genre_movies,
                columns=grid_columns,
                key_prefix="genre",
            )

        if not tfidf_movies and not genre_movies:
            st.info(
                "No recommendations are available for this movie."
            )

        return

    # --------------------------------------------------------
    # GENRE FALLBACK
    # --------------------------------------------------------

    genre_movies, genre_error = api_get(
        "/recommend/genre",
        params={
            "tmdb_id": movie_id,
            "limit": 18,
        },
    )

    if genre_error:
        st.warning(
            "Recommendations are temporarily unavailable."
        )
        return

    if genre_movies:
        st.markdown("### More Like This")

        movie_grid(
            genre_movies,
            columns=grid_columns,
            key_prefix="genre_fallback",
        )

    else:
        st.info(
            "No recommendations are available."
        )


# ============================================================
# APPLICATION ROUTER
# ============================================================

if st.session_state.view == "home":
    render_home()

elif st.session_state.view == "details":
    render_details()

else:
    go_home()
