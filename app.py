import os
from typing import Any

import requests
import streamlit as st


# ============================================================
# CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Movie Recommender",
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
        .block-container {
            max-width: 1400px;
            padding-top: 2rem;
            padding-bottom: 3rem;
        }

        .app-subtitle {
            color: #6b7280;
            font-size: 0.95rem;
            margin-bottom: 1.5rem;
        }

        .movie-title {
            font-size: 0.9rem;
            font-weight: 600;
            line-height: 1.2rem;
            min-height: 2.4rem;
            margin-top: 0.5rem;
            overflow: hidden;
        }

        .movie-meta {
            color: #6b7280;
            font-size: 0.85rem;
        }

        .detail-card {
            border: 1px solid rgba(128, 128, 128, 0.2);
            border-radius: 14px;
            padding: 1.2rem;
            margin-bottom: 1rem;
        }

        .section-title {
            margin-top: 1.5rem;
            margin-bottom: 1rem;
        }

        [data-testid="stSidebar"] {
            border-right: 1px solid rgba(128, 128, 128, 0.15);
        }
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
    """Render movies in a responsive grid."""

    if not movies:
        st.info("No movies available.")
        return

    for row_start in range(0, len(movies), columns):
        row_movies = movies[row_start:row_start + columns]

        cols = st.columns(columns)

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
                    st.empty()

                st.markdown(
                    f"<div class='movie-title'>{title}</div>",
                    unsafe_allow_html=True,
                )

                if st.button(
                    "View Details",
                    key=f"{key_prefix}_{row_start}_{index}_{movie_id}",
                    use_container_width=True,
                ):
                    if movie_id:
                        go_to_details(movie_id)


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    st.markdown("## Movie Recommender")

    if st.button(
        "Home",
        use_container_width=True,
    ):
        go_home()

    st.divider()

    st.markdown("### Home Feed")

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
    )

    grid_columns = st.slider(
        "Movies per row",
        min_value=4,
        max_value=8,
        value=6,
    )


# ============================================================
# HEADER
# ============================================================

st.title("Movie Recommender")

st.markdown(
    "<div class='app-subtitle'>"
    "Search for a movie, explore its details, and discover similar movies."
    "</div>",
    unsafe_allow_html=True,
)

st.divider()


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

    poster_col, info_col = st.columns(
        [1, 2.5],
        gap="large",
    )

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
            f"## {title}"
        )

        st.markdown(
            f"**Release:** {release_date}"
        )

        st.markdown(
            f"**Genres:** {genre_text}"
        )

        st.divider()

        st.markdown("### Overview")

        st.write(
            data.get("overview")
            or "No overview available."
        )

    # --------------------------------------------------------
    # BACKDROP
    # --------------------------------------------------------

    backdrop_url = data.get("backdrop_url")

    if backdrop_url:

        st.divider()

        st.markdown("### Backdrop")

        st.image(
            backdrop_url,
            use_container_width=True,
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