// MovieFlix v4.0 — Vanilla ES Module SPA (XSS-safe DOM builders, zero framework bloat)

const STORAGE_KEY = "movieflix_library_v1";
const HOME_CACHE_KEY = "movieflix_home_cache_v1";
const inflightRequests = new Map();
const prefetchedIds = new Set();

const LANG_NAMES = {
  en: "English", fr: "French", it: "Italian", ja: "Japanese",
  de: "German", es: "Spanish", ru: "Russian", hi: "Hindi",
  ko: "Korean", zh: "Chinese", sv: "Swedish", pt: "Portuguese",
};

const CATEGORY_LABELS = {
  trending: "Trending Today",
  popular: "Popular Right Now",
  top_rated: "Top Rated",
  now_playing: "In Theaters Now",
  upcoming: "Coming Soon",
  hidden_gems: "Hidden Gems",
  classics: "Timeless Classics",
  blockbusters: "Biggest Box Office Hits",
};

const state = {
  activeTab: "discover",
  category: "trending",
  filtersActive: false,
  filters: { genre: "", language: "", decade: "", minRating: 0, maxRuntime: "", sortBy: "" },
  browseOffset: 0,
  browseTotal: 0,
  browseItems: [],
  meta: null,
  statsLoaded: false,
  heroMovie: null,
  listSubTab: "watchlist",
  watchlist: [],
  liked: [],
  compare: [],
  mixerSeeds: [],
  detailQuality: 0.2,
  currentDetailId: null,
};

// ============================================================
// SAFE DOM HELPERS
// ============================================================
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "dataset") {
      for (const [dk, dv] of Object.entries(v)) {
        if (dv !== undefined && dv !== null) node.dataset[dk] = String(dv);
      }
    } else if (k.startsWith("on") && typeof v === "function") {
      node.addEventListener(k.slice(2), v);
    } else if (v === true) {
      node.setAttribute(k, "");
    } else {
      node.setAttribute(k, String(v));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function toast(message) {
  const stack = document.getElementById("toastStack");
  const item = el("div", { class: "toast" }, message);
  stack.appendChild(item);
  setTimeout(() => item.remove(), 2800);
}

function formatMoney(n) {
  if (!n || n <= 0) return "—";
  if (n >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  return `$${Math.round(n / 1e3).toLocaleString()}K`;
}

function formatRuntime(mins) {
  if (!mins || mins <= 0) return "";
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h ? `${h}h ${m}m` : `${m}m`;
}

function langLabel(code) {
  if (!code) return "";
  return LANG_NAMES[code] || code.toUpperCase();
}

function debounce(fn, delay = 220) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

// ============================================================
// API CLIENT
// ============================================================
const apiCache = new Map();
const API_CACHE_TTL_MS = 5 * 60 * 1000;

async function apiFetch(url, options = {}) {
  const isGet = !options.method || options.method.toUpperCase() === "GET";
  if (isGet && !url.startsWith("/api/surprise")) {
    const cached = apiCache.get(url);
    if (cached && cached.expiresAt > Date.now()) {
      return cached.data;
    }
    if (inflightRequests.has(url)) {
      return inflightRequests.get(url);
    }
  }
  const reqPromise = (async () => {
    const resp = await fetch(url, options);
    if (!resp.ok) {
      let detail = `Request failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (data && data.detail) detail = data.detail;
      } catch {
        // ignore json parse error
      }
      throw new Error(detail);
    }
    const data = await resp.json();
    if (isGet && !url.startsWith("/api/surprise")) {
      apiCache.set(url, { data, expiresAt: Date.now() + API_CACHE_TTL_MS });
      if (apiCache.size > 160) {
        apiCache.delete(apiCache.keys().next().value);
      }
    }
    return data;
  })().finally(() => {
    inflightRequests.delete(url);
  });

  if (isGet && !url.startsWith("/api/surprise")) {
    inflightRequests.set(url, reqPromise);
  }
  return reqPromise;
}

function detectUserRegion() {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    if (tz.startsWith("Asia/Kolkata") || tz.startsWith("Asia/Calcutta")) return "IN";
    const loc = (navigator.language || "").split("-")[1];
    if (loc && /^[A-Za-z]{2}$/.test(loc)) return loc.toUpperCase();
  } catch {
    // ignore
  }
  return "US";
}

function getProviderUrl(providerName, movieTitle, fallbackLink, region) {
  const name = String(providerName || "").toLowerCase();
  const q = encodeURIComponent(movieTitle || "");
  if (name.includes("netflix")) return `https://www.netflix.com/search?q=${q}`;
  if (name.includes("prime video") || name.includes("amazon")) {
    return region === "IN"
      ? `https://www.primevideo.com/search/ref=atv_nb_sr?phrase=${q}`
      : `https://www.amazon.com/s?k=${q}&i=instant-video`;
  }
  if (name.includes("hotstar")) return `https://www.hotstar.com/in/explore?search_query=${q}`;
  if (name.includes("disney")) return region === "IN" ? `https://www.hotstar.com/in/explore?search_query=${q}` : "https://www.disneyplus.com/";
  if (name.includes("apple tv")) return `https://tv.apple.com/search?term=${q}`;
  if (name.includes("google play")) return `https://play.google.com/store/search?q=${q}&c=movies`;
  if (name.includes("youtube")) return `https://www.youtube.com/results?search_query=${encodeURIComponent(`${movieTitle} full movie`)}`;
  if (name.includes("hulu")) return `https://www.hulu.com/search?q=${q}`;
  if (name.includes("max") || name.includes("hbo")) return `https://play.max.com/search/result?q=${q}`;
  if (name.includes("paramount")) return `https://www.paramountplus.com/search/?q=${q}`;
  if (name.includes("peacock")) return `https://www.peacocktv.com/watch/search?q=${q}`;
  if (name.includes("fandango") || name.includes("vudu")) return `https://www.vudu.com/content/movies/search?searchString=${q}`;
  if (name.includes("sonyliv")) return `https://www.sonyliv.com/search?q=${q}`;
  if (name.includes("zee5")) return `https://www.zee5.com/search?q=${q}`;
  if (name.includes("mubi")) return `https://mubi.com/en/search/films?query=${q}`;
  if (name.includes("crunchyroll")) return `https://www.crunchyroll.com/search?q=${q}`;
  return fallbackLink || null;
}

const USER_REGION = detectUserRegion();

function prefetchMovie(tmdbId) {
  const id = Number(tmdbId);
  if (!id || prefetchedIds.has(id)) return;
  prefetchedIds.add(id);
  apiFetch(`/api/movie/${id}?region=${USER_REGION}`).catch(() => {});
  apiFetch(`/api/recommend/similar?tmdb_id=${id}&top_n=12&quality_weight=${state.detailQuality}`).catch(() => {});
}

function warmSecondaryCategories() {
  const run = () => {
    for (const cat of ["popular", "top_rated", "now_playing", "upcoming"]) {
      apiFetch(`/api/home?category=${cat}&limit=20`).catch(() => {});
    }
  };
  if ("requestIdleCallback" in window) {
    window.requestIdleCallback(run, { timeout: 2000 });
  } else {
    setTimeout(run, 1200);
  }
}

function createPosterImg(url, tmdbId, title, { className = "", size = "w342", fallbackClass = "poster-fallback" } = {}) {
  if (!url) {
    return el("div", { class: fallbackClass }, title);
  }
  const img = el("img", {
    class: className || undefined,
    src: url,
    alt: `${title} poster`,
    loading: "lazy",
    decoding: "async",
  });
  let healed = false;
  img.addEventListener("error", () => {
    if (!healed && tmdbId) {
      healed = true;
      img.src = `/api/poster/${encodeURIComponent(tmdbId)}?size=${size}`;
      return;
    }
    img.replaceWith(el("div", { class: fallbackClass }, title));
  });
  return img;
}

// ============================================================
// LOCAL LIBRARY (WATCHLIST / LIKED / COMPARE)
// ============================================================
function loadLibrary() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
    state.watchlist = Array.isArray(raw.watchlist) ? raw.watchlist : [];
    state.liked = Array.isArray(raw.liked) ? raw.liked : [];
  } catch {
    state.watchlist = [];
    state.liked = [];
  }
  updateLibraryBadges();
}

function saveLibrary() {
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify({ watchlist: state.watchlist, liked: state.liked })
  );
  updateLibraryBadges();
}

function slimMovie(movie) {
  return {
    tmdb_id: Number(movie.tmdb_id),
    title: movie.title || "Untitled",
    poster_url: movie.poster_url || null,
    release_date: movie.release_date || null,
    year: movie.year || (movie.release_date ? Number(movie.release_date.slice(0, 4)) : null),
    vote_average: movie.vote_average ?? null,
    genres: Array.isArray(movie.genres)
      ? movie.genres.map((g) => (typeof g === "string" ? g : g.name)).filter(Boolean)
      : [],
  };
}

function isInWatchlist(id) {
  return state.watchlist.some((m) => Number(m.tmdb_id) === Number(id));
}

function isLiked(id) {
  return state.liked.some((m) => Number(m.tmdb_id) === Number(id));
}

function isInCompare(id) {
  return state.compare.some((m) => Number(m.tmdb_id) === Number(id));
}

function toggleWatchlist(movie) {
  const id = Number(movie.tmdb_id);
  if (isInWatchlist(id)) {
    state.watchlist = state.watchlist.filter((m) => Number(m.tmdb_id) !== id);
    toast(`Removed "${movie.title}" from Watchlist`);
  } else {
    state.watchlist.unshift(slimMovie(movie));
    toast(`Saved "${movie.title}" to Watchlist`);
  }
  saveLibrary();
  if (state.activeTab === "watchlist") renderWatchlist();
}

function toggleLiked(movie) {
  const id = Number(movie.tmdb_id);
  if (isLiked(id)) {
    state.liked = state.liked.filter((m) => Number(m.tmdb_id) !== id);
    toast(`Removed like for "${movie.title}"`);
  } else {
    state.liked.unshift(slimMovie(movie));
    toast(`Liked "${movie.title}" — updating For You picks`);
  }
  saveLibrary();
  refreshForYouShelf();
  if (state.activeTab === "watchlist") renderWatchlist();
}

function toggleCompare(movie) {
  const id = Number(movie.tmdb_id);
  if (isInCompare(id)) {
    state.compare = state.compare.filter((m) => Number(m.tmdb_id) !== id);
  } else {
    if (state.compare.length >= 3) {
      toast("You can compare up to 3 movies at once");
      return;
    }
    state.compare.push(slimMovie(movie));
    toast(`Added "${movie.title}" to Compare (${state.compare.length}/3)`);
  }
  updateLibraryBadges();
}

function updateLibraryBadges() {
  const total = state.watchlist.length + state.liked.length;
  const badge = document.getElementById("listBadge");
  badge.textContent = String(total);
  badge.hidden = total === 0;
  document.getElementById("wlCount").textContent = String(state.watchlist.length);
  document.getElementById("lkCount").textContent = String(state.liked.length);

  const cmpBtn = document.getElementById("compareBtn");
  document.getElementById("compareCount").textContent = String(state.compare.length);
  cmpBtn.hidden = state.compare.length === 0;
}

// ============================================================
// CARD & GRID RENDERERS
// ============================================================
function renderSkeletons(container, count = 12) {
  clear(container);
  for (let i = 0; i < count; i++) {
    container.appendChild(el("div", { class: "skeleton-card" }));
  }
}

function createMovieCard(movie) {
  const id = Number(movie.tmdb_id);
  const year = movie.year || (movie.release_date ? movie.release_date.slice(0, 4) : "");
  const rating = movie.vote_average ? Number(movie.vote_average).toFixed(1) : null;
  const genresText = Array.isArray(movie.genres)
    ? movie.genres
        .map((g) => (typeof g === "string" ? g : g.name))
        .filter(Boolean)
        .slice(0, 2)
        .join(" · ")
    : "";

  const posterContent = createPosterImg(movie.poster_url, id, movie.title, { size: "w342" });

  const leftBadge = movie.same_franchise
    ? el("span", { class: "badge-franchise" }, "Same Series")
    : movie.match_percent
      ? el("span", { class: "badge-match" }, `${movie.match_percent}% match`)
      : null;

  const rightBadge = rating ? el("span", { class: "badge-dark" }, `★ ${rating}`) : null;

  const likeBtn = el(
    "button",
    {
      class: `quick-btn ${isLiked(id) ? "is-active" : ""}`,
      type: "button",
      title: isLiked(id) ? "Unlike" : "Like for recommendations",
      "aria-label": isLiked(id) ? "Unlike movie" : "Like movie",
      onclick: (e) => {
        e.stopPropagation();
        toggleLiked(movie);
        likeBtn.classList.toggle("is-active", isLiked(id));
      },
    },
    "♥"
  );

  const wlBtn = el(
    "button",
    {
      class: `quick-btn ${isInWatchlist(id) ? "is-active" : ""}`,
      type: "button",
      title: isInWatchlist(id) ? "Remove from Watchlist" : "Add to Watchlist",
      "aria-label": isInWatchlist(id) ? "Remove from watchlist" : "Add to watchlist",
      onclick: (e) => {
        e.stopPropagation();
        toggleWatchlist(movie);
        wlBtn.classList.toggle("is-active", isInWatchlist(id));
      },
    },
    isInWatchlist(id) ? "✓" : "+"
  );

  const cmpBtn = el(
    "button",
    {
      class: `quick-btn ${isInCompare(id) ? "is-active" : ""}`,
      type: "button",
      title: "Add to side-by-side comparison",
      "aria-label": "Compare movie",
      onclick: (e) => {
        e.stopPropagation();
        toggleCompare(movie);
        cmpBtn.classList.toggle("is-active", isInCompare(id));
      },
    },
    "⇄"
  );

  const whyPills = [];
  if (Array.isArray(movie.shared_keywords) && movie.shared_keywords.length) {
    for (const kw of movie.shared_keywords.slice(0, 3)) {
      whyPills.push(el("span", { class: "why-pill" }, kw));
    }
  }
  if (Array.isArray(movie.shared_studios) && movie.shared_studios.length && whyPills.length < 3) {
    whyPills.push(el("span", { class: "why-pill is-studio" }, movie.shared_studios[0]));
  }

  let hoverTimer;
  return el(
    "article",
    {
      class: "movie-card",
      tabindex: "0",
      role: "button",
      "aria-label": `Open details for ${movie.title}`,
      onpointerenter: () => {
        hoverTimer = setTimeout(() => prefetchMovie(id), 80);
      },
      onpointerleave: () => clearTimeout(hoverTimer),
      onclick: () => openMovieDetails(id),
      onkeydown: (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openMovieDetails(id);
        }
      },
    },
    el(
      "div",
      { class: "poster-wrap" },
      posterContent,
      el("div", { class: "card-badges" }, leftBadge || el("span"), rightBadge),
      el("div", { class: "card-quick" }, likeBtn, wlBtn, cmpBtn)
    ),
    el(
      "div",
      { class: "card-body" },
      el("h3", { class: "card-title" }, movie.title),
      el("div", { class: "card-meta" }, [year, genresText].filter(Boolean).join(" · ") || "Movie"),
      whyPills.length ? el("div", { class: "card-why" }, whyPills) : null
    )
  );
}

function renderGrid(container, movies) {
  clear(container);
  if (!movies || !movies.length) {
    container.appendChild(el("p", { class: "muted" }, "No movies found."));
    return;
  }
  const frag = document.createDocumentFragment();
  for (const m of movies) frag.appendChild(createMovieCard(m));
  container.appendChild(frag);
}

// ============================================================
// HERO
// ============================================================
function renderHero(movie) {
  state.heroMovie = movie;
  const slot = document.getElementById("heroSlot");
  clear(slot);
  slot.className = "hero";

  const bgUrl = movie.backdrop_url || movie.poster_url;
  const year = movie.year || (movie.release_date ? movie.release_date.slice(0, 4) : "");
  const rating = movie.vote_average ? Number(movie.vote_average).toFixed(1) : null;
  const genres = Array.isArray(movie.genres)
    ? movie.genres.map((g) => (typeof g === "string" ? g : g.name)).filter(Boolean).slice(0, 3).join(" · ")
    : "";

  const wlLabel = isInWatchlist(movie.tmdb_id) ? "✓ In Watchlist" : "+ Watchlist";

  slot.append(
    bgUrl ? el("img", { class: "hero-bg", src: bgUrl, alt: movie.title, fetchpriority: "high", decoding: "async" }) : null,
    el("div", { class: "hero-overlay" }),
    el(
      "div",
      { class: "hero-content" },
      el("span", { class: "kicker" }, "Featured Spotlight"),
      el("h1", { class: "hero-title" }, movie.title),
      el(
        "div",
        { class: "hero-meta" },
        rating ? el("span", { class: "rating-pill" }, `★ ${rating}`) : null,
        year ? el("span", {}, year) : null,
        genres ? el("span", {}, genres) : null
      ),
      el("p", { class: "hero-desc" }, movie.overview || "Find your next favorite movie tailored to your taste."),
      el(
        "div",
        { class: "hero-actions" },
        el("button", { class: "accent-btn", type: "button", onclick: () => openMovieDetails(movie.tmdb_id) }, "Explore Movie"),
        el(
          "button",
          {
            class: "pill-btn",
            type: "button",
            onclick: (e) => {
              toggleWatchlist(movie);
              e.currentTarget.textContent = isInWatchlist(movie.tmdb_id) ? "✓ In Watchlist" : "+ Watchlist";
            },
          },
          wlLabel
        )
      )
    )
  );
}

// ============================================================
// PERSONALIZED "BECAUSE YOU LIKED" SHELF
// ============================================================
async function refreshForYouShelf() {
  const section = document.getElementById("forYouSection");
  if (!state.liked.length) {
    section.hidden = true;
    return;
  }
  const seeds = state.liked.slice(0, 10);
  const subtitle = document.getElementById("forYouSubtitle");
  const names = seeds.slice(0, 3).map((m) => m.title).join(", ");
  subtitle.textContent = `Inspired by ${names}${seeds.length > 3 ? ` + ${seeds.length - 3} more` : ""}`;
  section.hidden = false;

  const grid = document.getElementById("forYouGrid");
  renderSkeletons(grid, 6);
  try {
    const data = await apiFetch("/api/recommend/blend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tmdb_ids: seeds.map((m) => Number(m.tmdb_id)),
        top_n: 12,
        quality_weight: 0.22,
      }),
    });
    if (!data.results.length) {
      section.hidden = true;
      return;
    }
    renderGrid(grid, data.results);
  } catch {
    section.hidden = true;
  }
}

// ============================================================
// DISCOVER FEED + FILTERS
// ============================================================
function buildFilterParams() {
  const p = new URLSearchParams();
  if (state.filters.genre) p.set("genres", state.filters.genre);
  if (state.filters.language) p.set("language", state.filters.language);
  if (state.filters.decade) {
    const [ymin, ymax] = state.filters.decade.split("-");
    if (ymin) p.set("year_min", ymin);
    if (ymax) p.set("year_max", ymax);
  }
  if (Number(state.filters.minRating) > 0) p.set("min_rating", String(state.filters.minRating));
  if (state.filters.maxRuntime) p.set("max_runtime", state.filters.maxRuntime);
  if (state.filters.sortBy) p.set("sort_by", state.filters.sortBy);
  return p;
}

async function loadDiscoverFeed({ append = false, updateHero = false } = {}) {
  const grid = document.getElementById("feedGrid");
  const titleEl = document.getElementById("feedTitle");
  const metaEl = document.getElementById("feedMeta");
  const loadMoreBtn = document.getElementById("loadMoreBtn");

  const localOnlyCats = new Set(["hidden_gems", "classics", "blockbusters"]);
  const useBrowse = state.filtersActive || localOnlyCats.has(state.category) || append;

  if (!append) {
    state.browseOffset = 0;
    state.browseItems = [];
    if (!useBrowse && state.category === "trending") {
      try {
        const cachedHome = JSON.parse(localStorage.getItem(HOME_CACHE_KEY) || "null");
        if (cachedHome && Array.isArray(cachedHome.items) && cachedHome.items.length) {
          renderGrid(grid, cachedHome.items);
          metaEl.textContent = `${cachedHome.items.length} curated picks`;
          if (updateHero) renderHero(cachedHome.items[0]);
        } else {
          renderSkeletons(grid, 12);
        }
      } catch {
        renderSkeletons(grid, 12);
      }
    } else {
      renderSkeletons(grid, 12);
    }
  }

  titleEl.textContent = CATEGORY_LABELS[state.category] || "Discover";

  try {
    if (useBrowse) {
      const preset = localOnlyCats.has(state.category)
        ? state.category
        : state.category === "top_rated"
          ? "top_rated"
          : state.category === "upcoming" || state.category === "now_playing"
            ? "newest"
            : "popular";
      const params = buildFilterParams();
      params.set("preset", preset);
      params.set("offset", String(state.browseOffset));
      params.set("limit", "20");
      const data = await apiFetch(`/api/browse?${params.toString()}`);
      state.browseTotal = data.total;
      state.browseItems = append ? [...state.browseItems, ...data.results] : data.results;
      state.browseOffset = state.browseItems.length;
      renderGrid(grid, state.browseItems);
      metaEl.textContent = `${data.total.toLocaleString()} movies found`;
      loadMoreBtn.hidden = state.browseOffset >= data.total;
      if (updateHero && state.browseItems.length) renderHero(state.browseItems[0]);
    } else {
      const items = await apiFetch(`/api/home?category=${encodeURIComponent(state.category)}&limit=20`);
      renderGrid(grid, items);
      metaEl.textContent = `${items.length} curated picks`;
      loadMoreBtn.hidden = true;
      if (updateHero && items.length) renderHero(items[0]);
      if (state.category === "trending" && items.length) {
        try {
          localStorage.setItem(HOME_CACHE_KEY, JSON.stringify({ ts: Date.now(), items }));
        } catch {
          // ignore storage quota
        }
      }
    }
  } catch (err) {
    clear(grid);
    grid.appendChild(el("p", { class: "muted" }, `Could not load movies: ${err.message}`));
    loadMoreBtn.hidden = true;
  }
}

// ============================================================
// GLOBAL SEARCH + AUTOCOMPLETE
// ============================================================
const runDropdownSearch = debounce(async (query) => {
  const dropdown = document.getElementById("searchDropdown");
  if (query.trim().length < 2) {
    dropdown.hidden = true;
    return;
  }
  try {
    const data = await apiFetch(`/api/search?query=${encodeURIComponent(query)}&limit=8`);
    clear(dropdown);
    if (!data.results.length) {
      dropdown.appendChild(el("div", { class: "dropdown-meta", style: "padding:10px" }, "No matching movies"));
    } else {
      for (const m of data.results) {
        const year = m.year || (m.release_date ? m.release_date.slice(0, 4) : "");
        const item = el(
          "button",
          {
            class: "dropdown-item",
            type: "button",
            role: "option",
            onclick: () => {
              dropdown.hidden = true;
              openMovieDetails(m.tmdb_id);
            },
          },
          m.poster_url
            ? el("img", { src: m.poster_url, alt: "" })
            : el("div", { class: "dropdown-thumb-empty" }),
          el(
            "div",
            { class: "dropdown-text" },
            el("div", { class: "dropdown-title" }, m.title),
            el(
              "div",
              { class: "dropdown-meta" },
              [year, m.vote_average ? `★ ${Number(m.vote_average).toFixed(1)}` : "", (m.genres || []).slice(0, 2).join(", ")]
                .filter(Boolean)
                .join(" · ")
            )
          )
        );
        dropdown.appendChild(item);
      }
    }
    dropdown.hidden = false;
  } catch {
    dropdown.hidden = true;
  }
}, 120);

async function runFullSearch(query) {
  const q = query.trim();
  const sec = document.getElementById("searchResultsSection");
  if (q.length < 2) {
    sec.hidden = true;
    return;
  }
  switchTab("discover");
  sec.hidden = false;
  document.getElementById("searchResultsTitle").textContent = `Results for “${q}”`;
  const meta = document.getElementById("searchResultsMeta");
  meta.textContent = "Searching…";
  const grid = document.getElementById("searchResultsGrid");
  renderSkeletons(grid, 6);
  try {
    const data = await apiFetch(`/api/search?query=${encodeURIComponent(q)}&limit=24`);
    meta.textContent = `${data.count} movies found`;
    renderGrid(grid, data.results);
  } catch (err) {
    meta.textContent = err.message;
    renderGrid(grid, []);
  }
}

// ============================================================
// MOOD SEARCH
// ============================================================
async function runMoodSearch(query) {
  const grid = document.getElementById("moodGrid");
  const meta = document.getElementById("moodMeta");
  const qw = document.getElementById("moodQuality").value;
  const minRating = document.getElementById("moodMinRating").value;
  renderSkeletons(grid, 12);
  clear(meta);
  try {
    const params = new URLSearchParams({
      query,
      top_n: "24",
      quality_weight: qw,
      min_rating: minRating,
    });
    const data = await apiFetch(`/api/recommend/mood?${params.toString()}`);
    meta.append(el("span", {}, `${data.results.length} movies matching your mood`));
    if (data.matched_terms.length) {
      meta.append(el("span", {}, " · Themes: "));
      for (const term of data.matched_terms.slice(0, 8)) {
        meta.append(el("span", { class: "why-pill" }, term));
      }
    }
    renderGrid(grid, data.results);
  } catch (err) {
    meta.textContent = `Mood search error: ${err.message}`;
    clear(grid);
  }
}

// ============================================================
// MOVIE MIXER (VECTOR BLENDING)
// ============================================================
function renderMixerSeeds() {
  const wrap = document.getElementById("mixerSeeds");
  clear(wrap);
  for (const s of state.mixerSeeds) {
    wrap.appendChild(
      el(
        "span",
        { class: "seed-chip" },
        s.title,
        el(
          "button",
          {
            type: "button",
            "aria-label": `Remove ${s.title}`,
            onclick: () => {
              state.mixerSeeds = state.mixerSeeds.filter((x) => x.tmdb_id !== s.tmdb_id);
              renderMixerSeeds();
            },
          },
          "×"
        )
      )
    );
  }
}

async function addMixerSeed(movie) {
  if (state.mixerSeeds.length >= 4) {
    toast("Up to 4 movies can be blended at once");
    return;
  }
  if (state.mixerSeeds.some((m) => Number(m.tmdb_id) === Number(movie.tmdb_id))) return;
  state.mixerSeeds.push(slimMovie(movie));
  renderMixerSeeds();
}

const runMixerAutocomplete = debounce(async (query) => {
  const dropdown = document.getElementById("mixerDropdown");
  if (query.trim().length < 2) {
    dropdown.hidden = true;
    return;
  }
  try {
    const data = await apiFetch(`/api/search?query=${encodeURIComponent(query)}&limit=6&include_tmdb=true`);
    clear(dropdown);
    for (const m of data.results) {
      dropdown.appendChild(
        el(
          "button",
          {
            class: "dropdown-item",
            type: "button",
            onclick: () => {
              addMixerSeed(m);
              document.getElementById("mixerSearch").value = "";
              dropdown.hidden = true;
            },
          },
          m.poster_url ? el("img", { src: m.poster_url, alt: "" }) : el("div", { class: "dropdown-thumb-empty" }),
          el(
            "div",
            { class: "dropdown-text" },
            el("div", { class: "dropdown-title" }, m.title),
            el("div", { class: "dropdown-meta" }, [m.year, m.vote_average ? `★ ${m.vote_average}` : ""].filter(Boolean).join(" · "))
          )
        )
      );
    }
    dropdown.hidden = data.results.length === 0;
  } catch {
    dropdown.hidden = true;
  }
}, 180);

async function runBlend() {
  if (!state.mixerSeeds.length) {
    toast("Add at least 1 movie to blend");
    return;
  }
  const grid = document.getElementById("mixerGrid");
  const meta = document.getElementById("mixerMeta");
  renderSkeletons(grid, 12);
  try {
    const qw = Number(document.getElementById("mixerQuality").value);
    const data = await apiFetch("/api/recommend/blend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tmdb_ids: state.mixerSeeds.map((m) => m.tmdb_id),
        top_n: 18,
        quality_weight: qw,
      }),
    });
    meta.textContent = `Movies that feel like ${data.seeds.map((s) => s.title).join(" + ")}`;
    renderGrid(grid, data.results);
  } catch (err) {
    meta.textContent = err.message;
    clear(grid);
  }
}

// ============================================================
// WATCHLIST VIEW
// ============================================================
function renderWatchlist() {
  const grid = document.getElementById("watchlistGrid");
  const empty = document.getElementById("watchlistEmpty");
  const items = state.listSubTab === "liked" ? state.liked : state.watchlist;
  if (!items.length) {
    clear(grid);
    empty.hidden = false;
    return;
  }
  empty.hidden = true;
  renderGrid(grid, items);
}

// ============================================================
// INSIGHTS VIEW
// ============================================================
function renderBarChart(container, rows, labelKey, valueKey, maxItems = 12) {
  clear(container);
  const sliced = rows.slice(0, maxItems);
  const maxVal = Math.max(...sliced.map((r) => Number(r[valueKey]) || 0), 1);
  for (const r of sliced) {
    const pct = Math.max(2, (Number(r[valueKey]) / maxVal) * 100);
    container.appendChild(
      el(
        "div",
        { class: "bar-row" },
        el("span", { class: "bar-label" }, r[labelKey]),
        el("div", { class: "bar-track" }, el("div", { class: "bar-fill", style: `width:${pct.toFixed(1)}%` })),
        el("span", { class: "bar-val" }, Number(r[valueKey]).toLocaleString())
      )
    );
  }
}

async function loadInsights() {
  if (state.statsLoaded) return;
  try {
    const s = await apiFetch("/api/stats");
    const kpis = document.getElementById("statsKpis");
    clear(kpis);
    const items = [
      [Number(s.total_movies).toLocaleString(), "Classic Movies"],
      [String((s.genre_counts || []).length), "Genres"],
      [String((s.decade_counts || []).length), "Decades Covered"],
      [Number(s.total_franchises).toLocaleString(), "Film Series"],
      [`${s.year_min}–${s.year_max}`, "Years of Cinema"],
      [`★ ${s.avg_rating}`, "Average Rating"],
    ];
    for (const [val, label] of items) {
      kpis.appendChild(
        el("div", { class: "kpi-card" }, el("div", { class: "kpi-val" }, val), el("div", { class: "kpi-label" }, label))
      );
    }
    renderBarChart(document.getElementById("genreChart"), s.genre_counts, "name", "count", 14);
    renderBarChart(document.getElementById("decadeChart"), s.decade_counts, "decade", "count", 12);
    renderBarChart(
      document.getElementById("languageChart"),
      s.top_languages.map((l) => ({ name: langLabel(l.code), count: l.count })),
      "name",
      "count",
      10
    );
    const fl = document.getElementById("franchiseList");
    clear(fl);
    for (const f of s.top_franchises.slice(0, 10)) {
      fl.appendChild(
        el("div", { class: "rank-item" }, el("span", {}, f.name), el("span", { class: "rank-count" }, `${f.count} films`))
      );
    }
    state.statsLoaded = true;
  } catch (err) {
    toast(`Could not load insights: ${err.message}`);
  }
}

// ============================================================
// MOVIE DETAILS MODAL
// ============================================================
function openModal(id) {
  const modal = document.getElementById(id);
  modal.hidden = false;
  document.body.style.overflow = "hidden";
}

function closeModal(id) {
  const modal = document.getElementById(id);
  modal.hidden = true;
  if (id === "trailerModal") clear(document.getElementById("trailerBody"));
  if (id === "movieModal") {
    state.currentDetailId = null;
    const url = new URL(window.location.href);
    url.searchParams.delete("movie");
    history.replaceState({}, "", url.toString());
  }
  const anyOpen = [...document.querySelectorAll(".modal")].some((m) => !m.hidden);
  if (!anyOpen) document.body.style.overflow = "";
}

function openTrailer(trailer) {
  const body = document.getElementById("trailerBody");
  clear(body);
  body.appendChild(
    el("iframe", {
      class: "trailer-frame",
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(trailer.key)}?autoplay=1&rel=0`,
      title: trailer.name || "Movie Trailer",
      allow: "autoplay; encrypted-media; picture-in-picture",
      allowfullscreen: true,
    })
  );
  openModal("trailerModal");
}

async function loadDetailRecs(tmdbId, title, container, metaEl) {
  renderSkeletons(container, 6);
  try {
    const params = new URLSearchParams({
      tmdb_id: String(tmdbId),
      title: title || "",
      top_n: "12",
      quality_weight: String(state.detailQuality),
    });
    const data = await apiFetch(`/api/recommend/similar?${params.toString()}`);
    if (data.source === "hybrid_live" || data.source === "tmdb_live") {
      metaEl.textContent = "Including new releases & timeless favorites";
    } else if (data.source === "hybrid_tfidf") {
      metaEl.textContent = "Picked for similar story, tone & style";
    } else {
      metaEl.textContent = "No similar movies found yet.";
    }
    renderGrid(container, data.results);
  } catch (err) {
    metaEl.textContent = err.message;
    clear(container);
  }
}

async function openMovieDetails(tmdbId) {
  const id = Number(tmdbId);
  state.currentDetailId = id;
  const url = new URL(window.location.href);
  url.searchParams.set("movie", String(id));
  history.replaceState({}, "", url.toString());

  const body = document.getElementById("modalBody");
  clear(body);
  body.appendChild(el("div", { style: "padding:64px;text-align:center;color:var(--muted)" }, "Loading movie details…"));
  openModal("movieModal");

  // Start details AND hybrid recommendations IN PARALLEL (eliminates sequential waterfall!)
  const recsPromise = apiFetch(
    `/api/recommend/similar?tmdb_id=${id}&top_n=12&quality_weight=${state.detailQuality}`
  ).catch((err) => ({ _error: err.message }));

  try {
    const d = await apiFetch(`/api/movie/${id}?region=${USER_REGION}`);
    clear(body);

    const genres = (d.genres || []).map((g) => g.name).filter(Boolean);
    const hero = el(
      "div",
      { class: "detail-hero" },
      d.backdrop_url ? el("img", { class: "backdrop", src: d.backdrop_url, alt: "" }) : null,
      el("div", { class: "detail-hero-overlay" })
    );

    const pills = [
      d.vote_average ? el("span", { class: "stat-pill is-gold" }, `★ ${Number(d.vote_average).toFixed(1)} (${Number(d.vote_count || 0).toLocaleString()})`) : null,
      d.year ? el("span", { class: "stat-pill" }, String(d.year)) : null,
      d.runtime ? el("span", { class: "stat-pill" }, formatRuntime(d.runtime)) : null,
      d.original_language ? el("span", { class: "stat-pill" }, langLabel(d.original_language)) : null,
      ...genres.map((g) => el("span", { class: "stat-pill" }, g)),
      d.budget ? el("span", { class: "stat-pill" }, `Budget ${formatMoney(d.budget)}`) : null,
      d.revenue ? el("span", { class: "stat-pill" }, `Box Office ${formatMoney(d.revenue)}`) : null,
    ];

    const likeBtn = el(
      "button",
      {
        class: `pill-btn ${isLiked(id) ? "is-active" : ""}`,
        type: "button",
        onclick: () => {
          toggleLiked(d);
          likeBtn.classList.toggle("is-active", isLiked(id));
          likeBtn.textContent = isLiked(id) ? "♥ Liked" : "♡ Like";
        },
      },
      isLiked(id) ? "♥ Liked" : "♡ Like"
    );

    const wlBtn = el(
      "button",
      {
        class: `pill-btn ${isInWatchlist(id) ? "is-active" : ""}`,
        type: "button",
        onclick: () => {
          toggleWatchlist(d);
          wlBtn.classList.toggle("is-active", isInWatchlist(id));
          wlBtn.textContent = isInWatchlist(id) ? "✓ In Watchlist" : "+ Watchlist";
        },
      },
      isInWatchlist(id) ? "✓ In Watchlist" : "+ Watchlist"
    );

    const cmpBtn = el(
      "button",
      {
        class: `pill-btn ${isInCompare(id) ? "is-active" : ""}`,
        type: "button",
        onclick: () => {
          toggleCompare(d);
          cmpBtn.classList.toggle("is-active", isInCompare(id));
          cmpBtn.textContent = isInCompare(id) ? "✓ In Compare" : "⇄ Compare";
        },
      },
      isInCompare(id) ? "✓ In Compare" : "⇄ Compare"
    );

    const actions = [
      d.trailer ? el("button", { class: "accent-btn", type: "button", onclick: () => openTrailer(d.trailer) }, "▶ Watch Trailer") : null,
      likeBtn,
      wlBtn,
      cmpBtn,
      el(
        "button",
        {
          class: "pill-btn",
          type: "button",
          onclick: () => {
            addMixerSeed(d);
            closeModal("movieModal");
            switchTab("mixer");
            toast(`Added "${d.title}" to Movie Mixer`);
          },
        },
        "Blend in Mixer"
      ),
      el(
        "button",
        {
          class: "ghost-btn",
          type: "button",
          onclick: async () => {
            try {
              await navigator.clipboard.writeText(window.location.href);
              toast("Share link copied!");
            } catch {
              toast("Copy URL from your browser address bar");
            }
          },
        },
        "Share Link"
      ),
      d.imdb_id
        ? el("a", { class: "ghost-btn", href: `https://www.imdb.com/title/${encodeURIComponent(d.imdb_id)}/`, target: "_blank", rel: "noopener noreferrer" }, "IMDb ↗")
        : null,
    ];

    const recsGrid = el("div", { class: "movie-grid" });
    const recsMeta = el("span", { class: "muted", style: "font-size:0.82rem" });
    const qVal = el("strong", {}, `${Math.round(state.detailQuality * 100)}%`);
    const qSlider = el("input", {
      type: "range",
      min: "0",
      max: "0.5",
      step: "0.05",
      value: String(state.detailQuality),
      oninput: (e) => {
        state.detailQuality = Number(e.target.value);
        qVal.textContent = `${Math.round(state.detailQuality * 100)}%`;
      },
      onchange: () => loadDetailRecs(id, d.title, recsGrid, recsMeta),
    });

    const content = el(
      "div",
      { class: "detail-content" },
      el(
        "div",
        { class: "detail-top" },
        createPosterImg(d.poster_url, id, d.title, {
          className: "detail-poster",
          size: "w500",
          fallbackClass: "detail-poster poster-fallback",
        }),
        el(
          "div",
          {},
          d.collection ? el("span", { class: "kicker" }, d.collection.name) : null,
          el("h2", { class: "detail-title", id: "modalTitle" }, d.title),
          d.tagline ? el("p", { class: "detail-tagline" }, `“${d.tagline}”`) : null,
          el("div", { class: "detail-pills" }, pills),
          d.directors && d.directors.length
            ? el("div", { class: "muted", style: "font-size:0.86rem" }, `Directed by ${d.directors.join(", ")}`)
            : null
        )
      ),
      el("p", { class: "detail-overview" }, d.overview || "No synopsis available."),
      el("div", { class: "detail-actions" }, actions)
    );

    // Watch providers (clickable links to each platform + full watch page)
    const prov = d.watch_providers;
    if (prov && ((prov.flatrate && prov.flatrate.length) || (prov.rent && prov.rent.length) || (prov.buy && prov.buy.length))) {
      const pRow = el("div", { class: "provider-row" });
      const seenProv = new Set();
      for (const p of [...(prov.flatrate || []), ...(prov.rent || []), ...(prov.buy || [])]) {
        const key = String(p.name || "").toLowerCase();
        if (!key || seenProv.has(key)) continue;
        seenProv.add(key);
        const href = getProviderUrl(p.name, d.title, prov.link, prov.region);
        const inner = [
          p.logo_url ? el("img", { src: p.logo_url, alt: "" }) : null,
          el("span", {}, p.name),
          href ? el("span", { class: "provider-arrow", "aria-hidden": "true" }, "↗") : null,
        ];
        pRow.appendChild(
          href
            ? el(
                "a",
                {
                  class: "provider-badge is-link",
                  href,
                  target: "_blank",
                  rel: "noopener noreferrer",
                  title: `Open ${d.title} on ${p.name}`,
                },
                inner
              )
            : el("span", { class: "provider-badge" }, inner)
        );
        if (seenProv.size >= 8) break;
      }
      content.appendChild(
        el(
          "div",
          { class: "detail-section" },
          el(
            "div",
            { class: "detail-section-head" },
            el("h3", {}, `Where to Watch (${prov.region})`),
            prov.link
              ? el(
                  "a",
                  { class: "ghost-btn", href: prov.link, target: "_blank", rel: "noopener noreferrer", style: "font-size:0.8rem" },
                  "All options ↗"
                )
              : null
          ),
          pRow
        )
      );
    }

    // Cast
    if (d.cast && d.cast.length) {
      const strip = el("div", { class: "cast-strip" });
      for (const c of d.cast) {
        strip.appendChild(
          el(
            "div",
            { class: "cast-card" },
            c.profile_url ? el("img", { src: c.profile_url, alt: c.name, loading: "lazy" }) : el("div", { class: "cast-empty" }, c.name.slice(0, 1)),
            el("div", { class: "cast-name" }, c.name),
            el("div", { class: "cast-role" }, c.character)
          )
        );
      }
      content.appendChild(
        el("div", { class: "detail-section" }, el("div", { class: "detail-section-head" }, el("h3", {}, "Top Cast")), strip)
      );
    }

    // Franchise / collection shelf
    if (d.collection_movies && d.collection_movies.length) {
      const colGrid = el("div", { class: "movie-grid" });
      renderGrid(colGrid, d.collection_movies.slice(0, 6));
      content.appendChild(
        el(
          "div",
          { class: "detail-section" },
          el("div", { class: "detail-section-head" }, el("h3", {}, `More in ${d.collection?.name || "This Series"}`)),
          colGrid
        )
      );
    }

    // Hybrid Recommendations
    content.appendChild(
      el(
        "div",
        { class: "detail-section" },
        el(
          "div",
          { class: "detail-section-head" },
          el("div", {}, el("h3", {}, "Similar Movies"), recsMeta),
          el("label", { class: "slider-label" }, "Closest Match", qSlider, "Top Rated", qVal)
        ),
        recsGrid
      )
    );

    // Primary Genre shelf
    if (genres.length) {
      const gGrid = el("div", { class: "movie-grid" });
      content.appendChild(
        el(
          "div",
          { class: "detail-section" },
          el("div", { class: "detail-section-head" }, el("h3", {}, `Popular in ${genres[0]}`)),
          gGrid
        )
      );
      apiFetch(`/api/recommend/genre?tmdb_id=${id}&limit=6`)
        .then((items) => renderGrid(gGrid, items))
        .catch(() => {});
    }

    body.append(hero, content);
    renderSkeletons(recsGrid, 6);
    recsPromise.then((data) => {
      if (state.currentDetailId !== id) return;
      if (data._error) {
        recsMeta.textContent = data._error;
        clear(recsGrid);
        return;
      }
      if (data.source === "hybrid_live" || data.source === "tmdb_live") {
        recsMeta.textContent = "Including new releases & timeless favorites";
      } else if (data.source === "hybrid_tfidf") {
        recsMeta.textContent = "Picked for similar story, tone & style";
      } else {
        recsMeta.textContent = "No similar movies found yet.";
      }
      renderGrid(recsGrid, data.results);
    });
  } catch (err) {
    clear(body);
    body.appendChild(el("div", { style: "padding:48px;text-align:center" }, el("h3", {}, "Could not load movie"), el("p", { class: "muted" }, err.message)));
  }
}

// ============================================================
// COMPARE MODAL
// ============================================================
async function openCompareModal() {
  if (state.compare.length < 2) {
    toast("Select at least 2 movies to compare (use the ⇄ button on any card)");
    return;
  }
  const body = document.getElementById("compareBody");
  clear(body);
  body.appendChild(el("p", { class: "muted" }, "Comparing movies…"));
  openModal("compareModal");

  try {
    const ids = state.compare.map((m) => m.tmdb_id).join(",");
    const data = await apiFetch(`/api/compare?ids=${encodeURIComponent(ids)}`);
    clear(body);

    const byId = Object.fromEntries(data.movies.map((m) => [m.tmdb_id, m]));
    const simBanner = el("div", { class: "sim-banner" });
    for (const pair of data.pairs) {
      const a = byId[pair.id_a];
      const b = byId[pair.id_b];
      simBanner.appendChild(
        el(
          "div",
          { class: "sim-card" },
          el("strong", {}, `${a.title} ↔ ${b.title}`),
          el(
            "div",
            { style: "font-size:1.35rem;font-weight:900;color:var(--accent);margin:6px 0" },
            pair.similarity_percent !== null ? `${pair.similarity_percent}% similar` : "Comparison unavailable"
          ),
          pair.shared_keywords.length
            ? el("div", { class: "card-why" }, pair.shared_keywords.map((k) => el("span", { class: "why-pill" }, k)))
            : el("div", { class: "muted", style: "font-size:0.78rem" }, "Different vibes & themes")
        )
      );
    }

    const rows = [
      ["Poster", (m) => (m.poster_url ? el("img", { class: "compare-poster", src: m.poster_url, alt: m.title }) : "—")],
      ["Rating", (m) => (m.vote_average ? `★ ${m.vote_average} (${Number(m.vote_count || 0).toLocaleString()} votes)` : "—")],
      ["Release", (m) => m.release_date || m.year || "—"],
      ["Runtime", (m) => formatRuntime(m.runtime) || "—"],
      ["Genres", (m) => (m.genres || []).map((g) => g.name).join(", ") || "—"],
      ["Director", (m) => (m.directors || []).join(", ") || "—"],
      ["Budget", (m) => formatMoney(m.budget)],
      ["Box Office", (m) => formatMoney(m.revenue)],
      ["Language", (m) => langLabel(m.original_language) || "—"],
    ];

    const table = el(
      "table",
      { class: "compare-table" },
      el("thead", {}, el("tr", {}, el("th", {}, ""), data.movies.map((m) => el("th", { style: "color:#fff;font-size:0.95rem;text-transform:none" }, m.title)))),
      el("tbody", {}, rows.map(([label, fn]) => el("tr", {}, el("th", {}, label), data.movies.map((m) => el("td", {}, fn(m))))))
    );

    body.append(simBanner, el("div", { class: "compare-table-wrap" }, table));
  } catch (err) {
    clear(body);
    body.appendChild(el("p", { class: "muted" }, err.message));
  }
}

// ============================================================
// TAB SWITCHING & INIT
// ============================================================
function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".view").forEach((view) => {
    const match = view.id === `view-${tabName}`;
    view.hidden = !match;
    view.classList.toggle("is-active", match);
  });
  if (tabName === "watchlist") renderWatchlist();
  if (tabName === "insights") loadInsights();
  if (tabName === "mixer" && !state.mixerSeeds.length) {
    state.mixerSeeds = state.meta && state.meta.tmdb_configured
      ? [
          { tmdb_id: 693134, title: "Dune: Part Two" },
          { tmdb_id: 157336, title: "Interstellar" },
        ]
      : [
          { tmdb_id: 27205, title: "Inception" },
          { tmdb_id: 157336, title: "Interstellar" },
        ];
    renderMixerSeeds();
    runBlend();
  }
}

async function loadMeta() {
  try {
    const meta = await apiFetch("/api/meta");
    state.meta = meta;
    if (!meta.tmdb_configured) {
      const heroSlot = document.getElementById("heroSlot");
      heroSlot.parentNode.insertBefore(
        el(
          "div",
          { class: "source-banner" },
          "Showing classic catalog titles only."
        ),
        heroSlot.nextSibling
      );
    }
    const gSel = document.getElementById("filterGenre");
    for (const g of meta.genres) gSel.appendChild(el("option", { value: g }, g));

    const lSel = document.getElementById("filterLanguage");
    for (const l of meta.languages) {
      lSel.appendChild(el("option", { value: l.code }, `${langLabel(l.code)} (${l.count.toLocaleString()})`));
    }

    const mp = document.getElementById("moodPresets");
    clear(mp);
    for (const preset of meta.mood_presets) {
      mp.appendChild(
        el(
          "button",
          {
            class: "chip chip-sm",
            type: "button",
            onclick: () => {
              document.getElementById("moodInput").value = preset.query;
              runMoodSearch(preset.query);
            },
          },
          preset.label
        )
      );
    }
  } catch (err) {
    toast(`Initialization warning: ${err.message}`);
  }
}

function wireEvents() {
  // Nav tabs
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-go-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.goTab));
  });
  document.getElementById("brandHome").addEventListener("click", (e) => {
    e.preventDefault();
    document.getElementById("searchResultsSection").hidden = true;
    document.getElementById("globalSearch").value = "";
    switchTab("discover");
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  // Search
  const searchInput = document.getElementById("globalSearch");
  const clearBtn = document.getElementById("clearSearchBtn");
  const dropdown = document.getElementById("searchDropdown");
  searchInput.addEventListener("input", () => {
    const val = searchInput.value;
    clearBtn.hidden = !val;
    runDropdownSearch(val);
  });
  searchInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      dropdown.hidden = true;
      runFullSearch(searchInput.value);
    }
  });
  clearBtn.addEventListener("click", () => {
    searchInput.value = "";
    clearBtn.hidden = true;
    dropdown.hidden = true;
    document.getElementById("searchResultsSection").hidden = true;
  });
  document.getElementById("exitSearchBtn").addEventListener("click", () => {
    searchInput.value = "";
    clearBtn.hidden = true;
    document.getElementById("searchResultsSection").hidden = true;
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#searchWrap")) dropdown.hidden = true;
    if (!e.target.closest(".mixer-search-wrap")) document.getElementById("mixerDropdown").hidden = true;
  });

  // Category chips
  document.querySelectorAll("#categoryChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#categoryChips .chip").forEach((c) => c.classList.remove("is-active"));
      chip.classList.add("is-active");
      state.category = chip.dataset.cat;
      loadDiscoverFeed();
    });
  });

  // Filters
  const filtersPanel = document.getElementById("filtersPanel");
  document.getElementById("toggleFiltersBtn").addEventListener("click", (e) => {
    filtersPanel.hidden = !filtersPanel.hidden;
    e.currentTarget.setAttribute("aria-expanded", String(!filtersPanel.hidden));
  });
  document.getElementById("filterMinRating").addEventListener("input", (e) => {
    document.getElementById("filterMinRatingVal").textContent = Number(e.target.value).toFixed(1);
  });
  document.getElementById("applyFiltersBtn").addEventListener("click", () => {
    state.filters = {
      genre: document.getElementById("filterGenre").value,
      language: document.getElementById("filterLanguage").value,
      decade: document.getElementById("filterDecade").value,
      minRating: Number(document.getElementById("filterMinRating").value),
      maxRuntime: document.getElementById("filterRuntime").value,
      sortBy: document.getElementById("filterSort").value,
    };
    state.filtersActive = Object.values(state.filters).some((v) => v && v !== 0);
    loadDiscoverFeed();
  });
  document.getElementById("resetFiltersBtn").addEventListener("click", () => {
    state.filters = { genre: "", language: "", decade: "", minRating: 0, maxRuntime: "", sortBy: "" };
    state.filtersActive = false;
    document.getElementById("filterGenre").value = "";
    document.getElementById("filterLanguage").value = "";
    document.getElementById("filterDecade").value = "";
    document.getElementById("filterMinRating").value = "0";
    document.getElementById("filterMinRatingVal").textContent = "0.0";
    document.getElementById("filterRuntime").value = "";
    document.getElementById("filterSort").value = "";
    loadDiscoverFeed();
  });
  document.getElementById("loadMoreBtn").addEventListener("click", () => loadDiscoverFeed({ append: true }));
  document.getElementById("forYouRefreshBtn").addEventListener("click", refreshForYouShelf);

  // Surprise Me
  document.getElementById("surpriseBtn").addEventListener("click", async () => {
    try {
      const g = state.filters.genre || "";
      const pick = await apiFetch(`/api/surprise?min_rating=7.2${g ? `&genre=${encodeURIComponent(g)}` : ""}`);
      openMovieDetails(pick.tmdb_id);
    } catch (err) {
      toast(err.message);
    }
  });

  // Compare
  document.getElementById("compareBtn").addEventListener("click", openCompareModal);
  document.getElementById("clearCompareBtn").addEventListener("click", () => {
    state.compare = [];
    updateLibraryBadges();
    closeModal("compareModal");
    toast("Cleared comparison selection");
  });

  // Mood
  document.getElementById("moodForm").addEventListener("submit", (e) => {
    e.preventDefault();
    runMoodSearch(document.getElementById("moodInput").value.trim());
  });
  document.getElementById("moodQuality").addEventListener("input", (e) => {
    document.getElementById("moodQualityVal").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
  });

  // Mixer
  document.getElementById("mixerSearch").addEventListener("input", (e) => runMixerAutocomplete(e.target.value));
  document.getElementById("mixerQuality").addEventListener("input", (e) => {
    document.getElementById("mixerQualityVal").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
  });
  document.getElementById("runMixBtn").addEventListener("click", runBlend);
  document.getElementById("clearMixBtn").addEventListener("click", () => {
    state.mixerSeeds = [];
    renderMixerSeeds();
    clear(document.getElementById("mixerGrid"));
    document.getElementById("mixerMeta").textContent = "";
  });
  document.querySelectorAll("[data-pair]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ids = btn.dataset.pair.split(",").map(Number);
      const label = btn.textContent.split(" + ");
      state.mixerSeeds = ids.map((id, i) => ({ tmdb_id: id, title: label[i] || `Movie #${id}` }));
      renderMixerSeeds();
      runBlend();
    });
  });

  // Watchlist subtabs & import/export
  document.querySelectorAll("#listSubTabs .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#listSubTabs .chip").forEach((c) => c.classList.remove("is-active"));
      chip.classList.add("is-active");
      state.listSubTab = chip.dataset.listTab;
      renderWatchlist();
    });
  });
  document.getElementById("exportListBtn").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify({ watchlist: state.watchlist, liked: state.liked }, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "movieflix-library.json";
    a.click();
    URL.revokeObjectURL(a.href);
    toast("Exported library JSON");
  });
  document.getElementById("importListInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      if (Array.isArray(parsed.watchlist)) state.watchlist = parsed.watchlist;
      if (Array.isArray(parsed.liked)) state.liked = parsed.liked;
      saveLibrary();
      renderWatchlist();
      refreshForYouShelf();
      toast("Imported library!");
    } catch {
      toast("Invalid JSON file");
    }
    e.target.value = "";
  });

  // Modals & Keyboard shortcuts
  document.querySelectorAll("[data-close-modal]").forEach((node) => {
    node.addEventListener("click", () => closeModal(node.dataset.closeModal));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!document.getElementById("trailerModal").hidden) closeModal("trailerModal");
      else if (!document.getElementById("compareModal").hidden) closeModal("compareModal");
      else if (!document.getElementById("movieModal").hidden) closeModal("movieModal");
    } else if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")) {
      e.preventDefault();
      searchInput.focus();
    }
  });
}

async function init() {
  loadLibrary();
  wireEvents();
  // Fire metadata non-blockingly so Discover hero & grid paint immediately
  loadMeta();
  const movieParam = new URLSearchParams(window.location.search).get("movie");
  if (movieParam && /^\d+$/.test(movieParam)) {
    openMovieDetails(Number(movieParam));
  }
  await loadDiscoverFeed({ updateHero: true });
  refreshForYouShelf();
  warmSecondaryCategories();
}

init();
