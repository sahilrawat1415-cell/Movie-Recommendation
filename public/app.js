// MovieFlix v4.0 — Vanilla ES Module SPA (XSS-safe DOM builders, zero framework bloat)

const STORAGE_KEY = "movieflix_library_v1";
const HOME_CACHE_KEY = "movieflix_home_cache_v1";
const inflightRequests = new Map();
const byId = (id) => document.getElementById(id);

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
  featured: [],
  slide: 0,
  statsLoaded: false,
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
  const stack = byId("toastStack");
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
  if (/sony[\s-]*liv/.test(name)) return `https://www.sonyliv.com/search?q=${q}`;
  if (name.includes("zee5")) return `https://www.zee5.com/search?q=${q}`;
  if (name.includes("mubi")) return `https://mubi.com/en/search/films?query=${q}`;
  if (name.includes("crunchyroll")) return `https://www.crunchyroll.com/search?q=${q}`;
  return fallbackLink || null;
}

const USER_REGION = detectUserRegion();

function createWatchSection(movie) {
  const providers = movie.watch_providers || {};
  const region = providers.region || USER_REGION;
  const watchUrl = providers.link || `https://www.themoviedb.org/movie/${movie.tmdb_id}/watch?locale=${region}`;
  const external = { target: "_blank", rel: "noopener noreferrer" };
  const platforms = new Map();
  const offers = { flatrate: "Stream", free: "Free", ads: "With ads", rent: "Rent", buy: "Buy" };
  for (const [type, label] of Object.entries(offers)) {
    for (const provider of providers[type] || []) {
      const key = provider.name.trim().toLowerCase();
      if (!key) continue;
      if (!platforms.has(key)) platforms.set(key, { ...provider, labels: new Set() });
      platforms.get(key).labels.add(label);
    }
  }

  const previewLimit = 4;
  const row = el("div", { class: "provider-row", id: "watchPlatforms" });
  if (!platforms.size) {
    const searches = ["Netflix", "Prime Video", region === "IN" ? "JioHotstar" : "Apple TV"];
    for (const name of searches) {
      row.appendChild(el("a", {
        ...external, class: "provider-badge is-link", href: getProviderUrl(name, movie.title, watchUrl, region),
      }, `Search ${name} ↗`));
    }
  }
  for (const { name, logo_url, labels } of platforms.values()) {
    const href = getProviderUrl(name, movie.title, watchUrl, region);
    row.appendChild(el(
      "a",
      {
        ...external, class: "provider-badge is-link", href, hidden: row.childElementCount >= previewLimit,
        title: href === watchUrl ? "View watch options on TMDB" : `Find ${movie.title} on ${name}`,
      },
      logo_url ? el("img", { src: logo_url, alt: "" }) : null,
      el("span", {}, name),
      el("span", { class: "muted" }, [...labels].join(" · ")),
      el("span", { class: "provider-arrow", "aria-hidden": "true" }, "↗")
    ));
  }
  const toggle = platforms.size > previewLimit
    ? el("button", {
        type: "button",
        class: "ghost-btn",
        "aria-controls": row.id,
        "aria-expanded": "false",
        onclick: (event) => {
          const button = event.currentTarget;
          const expanded = button.getAttribute("aria-expanded") !== "true";
          button.setAttribute("aria-expanded", String(expanded));
          button.textContent = expanded ? "Show fewer" : "All options";
          for (let i = previewLimit; i < row.children.length; i++) {
            row.children[i].hidden = !expanded;
          }
        },
      }, "All options")
    : null;
  return el(
    "div",
    { class: "detail-section" },
    el("div", { class: "detail-section-head" },
      el("h3", {}, `Where to Watch (${region})`),
      toggle
    ),
    !platforms.size ? el("p", { class: "muted" }, "Availability is unconfirmed. Search for this movie on a platform below.") : null,
    row,
    platforms.size ? el("small", { class: "muted" }, "Availability by JustWatch") : null
  );
}

function prefetchMovie(id) {
  if (!navigator.connection?.saveData) {
    apiFetch(`/api/movie/${id}?region=${USER_REGION}`).catch(() => {});
  }
}

function createPosterImg(url, tmdbId, title, { className = "", size = "w342", fallbackClass = "poster-fallback" } = {}) {
  if (!url) {
    return el("div", { class: fallbackClass }, title);
  }
  const img = el("img", {
    class: className || undefined,
    src: url.replace("/t/p/w500/", `/t/p/${size}/`),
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

function saveLibrary(changedId) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ watchlist: state.watchlist, liked: state.liked }));
  } catch {
    toast("Storage is full or unavailable. Changes will last for this session only.");
  }
  updateLibraryBadges(changedId);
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
  saveLibrary(id);
  if (state.activeTab === "watchlist") renderWatchlist();
}

function toggleLiked(movie) {
  const id = Number(movie.tmdb_id);
  if (isLiked(id)) {
    state.liked = state.liked.filter((m) => Number(m.tmdb_id) !== id);
    toast(`Removed like for "${movie.title}"`);
  } else {
    state.liked.unshift(slimMovie(movie));
    toast(`Liked "${movie.title}". See For you below the Discover results.`);
  }
  saveLibrary(id);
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
  updateLibraryBadges(id);
}

function updateLibraryBadges(changedId) {
  const total = new Set([...state.watchlist, ...state.liked].map(m => m.tmdb_id)).size;
  const selector = changedId ? `[data-action][data-id="${changedId}"]` : "[data-action]";
  document.querySelectorAll(selector).forEach(syncMovieAction);
  const badge = byId("listBadge");
  badge.textContent = String(total);
  badge.hidden = total === 0;
  byId("wlCount").textContent = String(state.watchlist.length);
  byId("lkCount").textContent = String(state.liked.length);

  const cmpBtn = byId("compareBtn");
  byId("compareCount").textContent = String(state.compare.length);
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

const paths = {
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v5M12 7.5v.1",
  like: "M20.6 5.8a5.5 5.5 0 0 0-7.8 0l-.8.8-.8-.8a5.5 5.5 0 0 0-7.8 7.8L12 22l8.6-8.4a5.5 5.5 0 0 0 0-7.8Z",
  watchlist: "M5 5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-5-7 5Z",
  compare: "M3 7h17l-4-4m5 14H4l4 4",
  star: "m12 2 3 6.4 7 1-5 5 1.2 7L12 18l-6.2 3.4L7 14.4l-5-5 7-1Z",
};

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("icon-" + name);
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}

const movieActions = {
  watchlist: { toggle: toggleWatchlist, has: isInWatchlist, labels: ["My List", "Saved"], hints: ["Save to My List", "Remove from My List"] },
  like: { toggle: toggleLiked, has: isLiked, labels: ["Like", "Liked"], hints: ["Like for recommendations", "Unlike"] },
  compare: { toggle: toggleCompare, has: isInCompare, labels: ["Compare", "Selected"], hints: ["Compare", "Remove from comparison"] },
};

function syncMovieAction(button) {
  const { action, id } = button.dataset;
  const { has, labels, hints } = movieActions[action];
  const active = has(id);
  if (button.getAttribute("aria-pressed") === String(active)) return;
  button.setAttribute("aria-pressed", String(active));
  button.title = hints[Number(active)];
  button.setAttribute("aria-label", button.title);
  const label = button.querySelector("span");
  if (label) label.textContent = labels[Number(active)];
}

function movieAction(movie, action, compact = false) {
  const button = el("button", {
    class: compact ? "quick-btn" : "pill-btn",
    type: "button",
    dataset: { action, id: movie.tmdb_id },
    onclick: () => movieActions[action].toggle(movie),
  }, icon(action), compact ? null : el("span"));
  syncMovieAction(button);
  return button;
}

function movieYear(movie) {
  return movie.year || movie.release_date?.slice(0, 4);
}

function movieGenres(movie, limit) {
  return (movie.genres || []).map(g => typeof g === "string" ? g : g.name).filter(Boolean).slice(0, limit).join(", ");
}

function ratingBadge(movie) {
  return movie.vote_average > 0
    ? el("span", { class: "rating-pill" }, icon("star"), Number(movie.vote_average).toFixed(1))
    : null;
}

function createMovieCard(movie) {
  const id = Number(movie.tmdb_id);
  const why = (movie.shared_keywords || []).slice(0, 3).map(kw => el("span", { class: "why-pill" }, kw));
  if (movie.shared_studios?.length && why.length < 3) {
    why.push(el("span", { class: "why-pill is-studio" }, movie.shared_studios[0]));
  }
  const match = movie.same_franchise ? "Same series" : movie.match_percent ? `${movie.match_percent}% match` : "";
  let timer;
  const open = el("button", {
    class: "card-open", type: "button", title: movie.title,
    "aria-label": `Open details for ${movie.title}`,
    onclick: () => openMovieDetails(id),
    onpointerenter: e => {
      if (e.pointerType === "mouse") timer = setTimeout(() => prefetchMovie(id), 300);
    },
    onpointerleave: () => clearTimeout(timer),
  }, movie.title);

  return el("article", { class: "movie-card" },
    el("div", { class: "poster-wrap" },
      createPosterImg(movie.poster_url, id, movie.title),
      ratingBadge(movie),
      match ? el("span", { class: "badge-match" }, match) : null
    ),
    el("h3", { class: "card-title" }, open),
    el("div", { class: "card-meta" }, [movieYear(movie), movieGenres(movie, 2)].filter(Boolean).join(" · ")),
    why.length ? el("div", { class: "card-why" }, why) : null,
    el("div", { class: "card-quick" },
      movieAction(movie, "watchlist", true), movieAction(movie, "like", true), movieAction(movie, "compare", true)
    )
  );
}

function renderGrid(container, movies, append = false) {
  if (!append) container.replaceChildren();
  if (!movies?.length) {
    if (!append) container.append(el("p", { class: "muted" }, "No movies found. Try another search or fewer filters."));
    return;
  }
  container.append(...movies.map(createMovieCard));
}

// Keep the controls mounted so keyboard focus survives slide changes.
function setFeatured(items) {
  const current = state.featured[state.slide]?.tmdb_id;
  const withArt = items.filter(m => m.backdrop_url);
  state.featured = (withArt.length ? withArt : items).slice(0, 5);
  const slot = byId("heroSlot");
  slot.hidden = !state.featured.length;
  if (slot.hidden) return;
  slot.className = "hero";
  slot.querySelector(".hero-controls").hidden = state.featured.length < 2;
  byId("heroDots").replaceChildren(...state.featured.map((movie, i) => el("button", {
    type: "button", "aria-label": `Show ${movie.title}`, onclick: () => showSlide(i)
  })));
  showSlide(Math.max(0, state.featured.findIndex(m => m.tmdb_id === current)));
}

function showSlide(index) {
  const count = state.featured.length;
  state.slide = (index + count) % count;
  const movie = state.featured[state.slide];
  const bgUrl = movie.backdrop_url || movie.poster_url;
  const slide = byId("heroSlide");
  const image = bgUrl ? el("img", {
    class: movie.backdrop_url ? "hero-bg" : "hero-bg is-poster",
    src: bgUrl, alt: "", fetchpriority: "high", decoding: "async",
    onerror: e => {
      if (movie.poster_url && !e.target.classList.contains("is-poster")) {
        e.target.classList.add("is-poster");
        e.target.src = movie.poster_url;
      } else {
        e.target.remove();
      }
    },
  }) : null;
  slide.replaceChildren();
  if (image) slide.append(image);
  const meta = [movieYear(movie), formatRuntime(movie.runtime), movieGenres(movie, 3)].filter(Boolean);
  slide.append(el("div", { class: "hero-content" },
    el("span", { class: "kicker" }, "In the spotlight"),
    el("h1", { class: "hero-title" }, movie.title),
    el("div", { class: "hero-meta" }, ratingBadge(movie), meta.map(item => el("span", {}, item))),
    movie.overview ? el("p", { class: "hero-desc" }, movie.overview) : null,
    el("div", { class: "hero-actions" },
      el("button", { class: "accent-btn", type: "button", onclick: () => openMovieDetails(movie.tmdb_id) },
        icon("info"), "More info"),
      movieAction(movie, "watchlist")
    )
  ));
  [...byId("heroDots").children].forEach((dot, i) => dot.setAttribute("aria-pressed", String(i === state.slide)));
}

// ============================================================
// PERSONALIZED "BECAUSE YOU LIKED" SHELF
// ============================================================
let shelfRequest = 0;
async function refreshForYouShelf() {
  const request = ++shelfRequest;
  const section = byId("forYouSection");
  if (!state.liked.length) {
    section.hidden = true;
    return;
  }
  const seeds = state.liked.slice(0, 10);
  const subtitle = byId("forYouSubtitle");
  const names = seeds.slice(0, 3).map((m) => m.title).join(", ");
  subtitle.textContent = `Inspired by ${names}${seeds.length > 3 ? ` + ${seeds.length - 3} more` : ""}`;
  section.hidden = false;

  const grid = byId("forYouGrid");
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
    if (request !== shelfRequest) return;
    if (!data.results.length) {
      section.hidden = true;
      return;
    }
    renderGrid(grid, data.results);
  } catch {
    if (request === shelfRequest) section.hidden = true;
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

let feedRequest = 0;

async function loadDiscoverFeed({ append = false } = {}) {
  const request = ++feedRequest;
  const grid = byId("feedGrid");
  const meta = byId("feedMeta");
  const more = byId("loadMoreBtn");
  const category = state.category;
  const preset = { trending: "popular", upcoming: "newest", now_playing: "newest" }[category] || category;
  const useBrowse = state.filtersActive || ["hidden_gems", "classics", "blockbusters"].includes(category);
  const home = category === "trending" && !useBrowse;
  byId("feedTitle").textContent = CATEGORY_LABELS[category];
  const count = Object.values(state.filters).filter(Boolean).length;
  byId("filterCount").hidden = !count;
  byId("filterCount").textContent = count;
  more.disabled = true;
  let cached;
  if (!append) {
    state.browseOffset = 0;
    meta.textContent = "";
    more.hidden = true;
    if (home) {
      try {
        cached = JSON.parse(localStorage.getItem(HOME_CACHE_KEY))?.items;
        if (cached?.length) {
          renderGrid(grid, cached);
          if (!state.featured.length) setFeatured(cached);
        }
      } catch {
        cached = null;
      }
    }
    if (!cached?.length) renderSkeletons(grid);
  }
  try {
    let items;
    if (useBrowse) {
      const params = buildFilterParams();
      params.set("preset", preset);
      params.set("offset", state.browseOffset);
      params.set("limit", "20");
      const data = await apiFetch(`/api/browse?${params}`);
      if (request !== feedRequest) return;
      items = data.results;
      state.browseOffset += items.length;
      more.hidden = !items.length || state.browseOffset >= data.total || state.browseOffset > 5000;
      meta.textContent = `${data.total.toLocaleString()} movies found`;
    } else {
      items = await apiFetch(`/api/home?category=${category}&limit=20`);
      if (request !== feedRequest) return;
    }
    if (!cached || JSON.stringify(cached) !== JSON.stringify(items)) {
      renderGrid(grid, items, append);
      if (!state.featured.length || home) setFeatured(items);
    }
    if (home && items.length) {
      try {
        localStorage.setItem(HOME_CACHE_KEY, JSON.stringify({ ts: Date.now(), items }));
      } catch {
        // Browsing still works without persistent storage.
      }
    }
  } catch {
    if (request !== feedRequest) return;
    if (!cached?.length && !append) clear(grid);
    if (!state.featured.length) byId("heroSlot").hidden = true;
    meta.replaceChildren(cached?.length ? "Showing saved results. " : "Couldn’t load movies. ",
      el("button", { class: "ghost-btn", onclick: () => loadDiscoverFeed({ append }) }, "Try again"));
    more.hidden = true;
  } finally {
    if (request === feedRequest) more.disabled = false;
  }
}

// Global and mixer searches share keyboard navigation and stale response handling.
function setupSearch(input, dropdown, selectMovie, submit) {
  let generation = 0;
  let selected = -1;
  let timer;
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", dropdown.id);
  input.setAttribute("aria-autocomplete", "list");
  dropdown.setAttribute("role", "listbox");

  function dismiss() {
    clearTimeout(timer);
    generation++;
    selected = -1;
    dropdown.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  async function suggest(query, request) {
    try {
      const { results } = await apiFetch(`/api/search?query=${encodeURIComponent(query)}&limit=8`);
      if (request !== generation) return;
      dropdown.replaceChildren(...results.map((movie, i) => el("button", {
        class: "dropdown-item", id: dropdown.id + i, type: "button", role: "option", tabindex: "-1",
        "aria-selected": "false",
        onmousedown: e => e.preventDefault(),
        onclick: () => {
          dismiss();
          selectMovie(movie);
        },
      },
        movie.poster_url ? el("img", { src: movie.poster_url, alt: "", onerror: e => e.target.hidden = true }) : null,
        el("div", { class: "dropdown-text" },
          el("div", { class: "dropdown-title" }, movie.title),
          el("div", { class: "dropdown-meta" }, [movieYear(movie), movieGenres(movie, 2)].filter(Boolean).join(" · "))
        )
      )));
      if (!results.length) dropdown.append(el("p", { class: "dropdown-meta" }, "No matching movies"));
      dropdown.hidden = false;
      input.setAttribute("aria-expanded", "true");
    } catch {
      if (request === generation) dismiss();
    }
  }

  dismiss();
  input.addEventListener("input", () => {
    dismiss();
    const query = input.value.trim();
    if (query.length >= 2) timer = setTimeout(() => suggest(query, generation), 200);
  });
  input.addEventListener("blur", dismiss);
  input.addEventListener("keydown", e => {
    if (e.isComposing) return;
    const items = dropdown.querySelectorAll("button");
    if (e.key === "Escape") {
      e.preventDefault();
      dismiss();
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (selected >= 0) items[selected].click();
      else if (submit) {
        dismiss();
        submit(input.value);
      }
    } else if (!dropdown.hidden && items.length && ["ArrowDown", "ArrowUp"].includes(e.key)) {
      e.preventDefault();
      const direction = e.key === "ArrowDown" ? 1 : -1;
      selected = selected < 0 && direction < 0 ? items.length - 1 : (selected + direction + items.length) % items.length;
      items.forEach((item, i) => item.setAttribute("aria-selected", String(i === selected)));
      input.setAttribute("aria-activedescendant", items[selected].id);
      items[selected].scrollIntoView({ block: "nearest" });
    }
  });
}

let searchRequest = 0;
function clearSearch() {
  searchRequest++;
  byId("globalSearch").value = "";
  byId("clearSearchBtn").hidden = true;
  byId("searchResultsSection").hidden = true;
  byId("discovery").hidden = false;
}

async function runFullSearch(query) {
  const q = query.trim();
  const sec = byId("searchResultsSection");
  if (!q) return clearSearch();
  const request = ++searchRequest;
  byId("globalSearch").blur();
  switchTab("discover", true);
  byId("discovery").hidden = true;
  sec.hidden = false;
  byId("searchResultsTitle").textContent = `Results for “${q}”`;
  const meta = byId("searchResultsMeta");
  meta.textContent = "Searching…";
  const grid = byId("searchResultsGrid");
  renderSkeletons(grid, 6);
  try {
    const data = await apiFetch(`/api/search?query=${encodeURIComponent(q)}&limit=24`);
    if (request !== searchRequest) return;
    meta.textContent = `${data.results.length} movies found`;
    renderGrid(grid, data.results);
  } catch (err) {
    if (request !== searchRequest) return;
    meta.textContent = err.message;
    clear(grid);
  }
}

// ============================================================
// MOOD SEARCH
// ============================================================
let moodRequest = 0;
async function runMoodSearch(query) {
  const request = ++moodRequest;
  const grid = byId("moodGrid");
  const meta = byId("moodMeta");
  const qw = byId("moodQuality").value;
  const minRating = byId("moodMinRating").value;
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
    if (request !== moodRequest) return;
    meta.append(el("span", {}, `${data.results.length} movies matching your mood`));
    if (data.matched_terms.length) {
      meta.append(el("span", {}, " · Themes: "));
      for (const term of data.matched_terms.slice(0, 8)) {
        meta.append(el("span", { class: "why-pill" }, term));
      }
    }
    renderGrid(grid, data.results);
  } catch (err) {
    if (request !== moodRequest) return;
    meta.textContent = `Mood search error: ${err.message}`;
    clear(grid);
  }
}

// ============================================================
// MOVIE MIXER (VECTOR BLENDING)
// ============================================================
let mixRequest = 0;
function renderMixerSeeds() {
  mixRequest++;
  byId("runMixBtn").disabled = !state.mixerSeeds.length;
  byId("mixerMeta").textContent = "";
  clear(byId("mixerGrid"));
  const wrap = byId("mixerSeeds");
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

function addMixerSeed(movie) {
  if (state.mixerSeeds.length >= 4) {
    toast("Up to 4 movies can be blended at once");
    return;
  }
  if (state.mixerSeeds.some((m) => Number(m.tmdb_id) === Number(movie.tmdb_id))) {
    toast("That movie is already in your mix.");
    return;
  }
  state.mixerSeeds.push(slimMovie(movie));
  renderMixerSeeds();
  return true;
}

async function runBlend() {
  if (!state.mixerSeeds.length) {
    toast("Add at least 1 movie to blend");
    return;
  }
  const request = ++mixRequest;
  const grid = byId("mixerGrid");
  const meta = byId("mixerMeta");
  renderSkeletons(grid, 12);
  try {
    const qw = Number(byId("mixerQuality").value);
    const data = await apiFetch("/api/recommend/blend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tmdb_ids: state.mixerSeeds.map((m) => m.tmdb_id),
        top_n: 18,
        quality_weight: qw,
      }),
    });
    if (request !== mixRequest) return;
    meta.textContent = `Movies that feel like ${data.seeds.map((s) => s.title).join(" + ")}`;
    renderGrid(grid, data.results);
  } catch (err) {
    if (request !== mixRequest) return;
    meta.textContent = err.message;
    clear(grid);
  }
}

// ============================================================
// WATCHLIST VIEW
// ============================================================
function renderWatchlist() {
  const grid = byId("watchlistGrid");
  const empty = byId("watchlistEmpty");
  const items = state.listSubTab === "liked" ? state.liked : state.watchlist;
  if (!items.length) {
    const liked = state.listSubTab === "liked";
    empty.querySelector("h3").textContent = liked ? "No liked movies yet" : "Your watchlist is empty";
    empty.querySelector("p").textContent = liked
      ? "Tap the heart on a movie to get personalized picks in Discover."
      : "Tap the bookmark on a movie to save it here.";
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
    const kpis = byId("statsKpis");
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
    renderBarChart(byId("genreChart"), s.genre_counts, "name", "count", 14);
    renderBarChart(byId("decadeChart"), s.decade_counts, "decade", "count", 12);
    renderBarChart(
      byId("languageChart"),
      s.top_languages.map((l) => ({ name: langLabel(l.code), count: l.count })),
      "name",
      "count",
      10
    );
    const fl = byId("franchiseList");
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
const modalStack = [];
function updateModalFocus() {
  const active = modalStack.at(-1)?.modal;
  document.body.style.overflow = active ? "hidden" : "";
  document.querySelectorAll(".topbar, main, footer, .modal").forEach(node => {
    node.inert = Boolean(active && node !== active);
  });
}

function openModal(id) {
  const modal = byId(id);
  if (modal.hidden) modalStack.push({ modal, opener: document.activeElement });
  modal.hidden = false;
  updateModalFocus();
  modal.scrollTop = 0;
  modal.querySelector(".modal-close").focus({ preventScroll: true });
}

function closeModal(id) {
  const modal = byId(id);
  modal.hidden = true;
  if (id === "trailerModal") clear(byId("trailerBody"));
  if (id === "movieModal") {
    state.currentDetailId = null;
    const url = new URL(window.location.href);
    url.searchParams.delete("movie");
    history.replaceState({}, "", url.toString());
  }
  const { opener } = modalStack.pop();
  updateModalFocus();
  opener.focus({ preventScroll: true });
}

function openTrailer(trailer) {
  const body = byId("trailerBody");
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

async function loadDetailRecs(id, grid, meta) {
  const quality = state.detailQuality;
  renderSkeletons(grid, 6);
  try {
    const data = await apiFetch(`/api/recommend/similar?tmdb_id=${id}&top_n=12&quality_weight=${quality}`);
    if (state.currentDetailId !== id || state.detailQuality !== quality) return;
    meta.textContent = data.source === "hybrid_tfidf"
      ? "Picked for similar story, tone & style"
      : "Including new releases & timeless favorites";
    renderGrid(grid, data.results);
  } catch (err) {
    if (state.currentDetailId !== id || state.detailQuality !== quality) return;
    meta.textContent = err.message;
    clear(grid);
  }
}

async function openMovieDetails(tmdbId) {
  const id = Number(tmdbId);
  state.currentDetailId = id;
  const url = new URL(window.location.href);
  url.searchParams.set("movie", String(id));
  history.replaceState({}, "", url.toString());

  const body = byId("modalBody");
  clear(body);
  body.appendChild(el("div", { style: "padding:64px;text-align:center;color:var(--muted)" }, "Loading movie details…"));
  openModal("movieModal");

  // Start recommendations while the detail request is in flight.
  const recsGrid = el("div", { class: "movie-grid" });
  const recsMeta = el("span", { class: "muted", style: "font-size:0.82rem" });
  loadDetailRecs(id, recsGrid, recsMeta);

  try {
    const d = await apiFetch(`/api/movie/${id}?region=${USER_REGION}`);
    if (state.currentDetailId !== id) return;
    clear(body);

    const genres = (d.genres || []).map((g) => g.name).filter(Boolean);
    const hero = el(
      "div",
      { class: "detail-hero" },
      d.backdrop_url
        ? [
            el("img", { class: "backdrop-blur", src: d.backdrop_url, alt: "", "aria-hidden": "true", decoding: "async" }),
            el("img", { class: "backdrop", src: d.backdrop_url, alt: d.title, decoding: "async", onerror: () => hero.replaceChildren() }),
          ]
        : null,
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

    const actions = [
      d.trailer ? el("button", { class: "accent-btn", type: "button", onclick: () => openTrailer(d.trailer) }, "▶ Watch Trailer") : null,
      movieAction(d, "watchlist"),
      movieAction(d, "like"),
      movieAction(d, "compare"),
      el(
        "button",
        {
          class: "pill-btn",
          type: "button",
          onclick: () => {
            if (!addMixerSeed(d)) return;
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
      onchange: () => loadDetailRecs(id, recsGrid, recsMeta),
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
            : null,
          el("p", { class: "detail-overview" }, d.overview || "No synopsis available.")
        )
      ),
      el("div", { class: "detail-actions" }, actions)
    );

    content.appendChild(createWatchSection(d));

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
  } catch (err) {
    if (state.currentDetailId !== id) return;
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
  const body = byId("compareBody");
  clear(body);
  body.appendChild(el("p", { class: "muted" }, "Comparing movies…"));
  openModal("compareModal");

  try {
    const ids = state.compare.map((m) => m.tmdb_id).join(",");
    const data = await apiFetch(`/api/compare?ids=${encodeURIComponent(ids)}`);
    clear(body);

    const moviesById = Object.fromEntries(data.movies.map((m) => [m.tmdb_id, m]));
    const simBanner = el("div", { class: "sim-banner" });
    for (const pair of data.pairs) {
      const a = moviesById[pair.id_a];
      const b = moviesById[pair.id_b];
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
function switchTab(tabName, searching = false) {
  if (!searching) clearSearch();
  window.scrollTo({ top: 0, behavior: "instant" });
  state.activeTab = tabName;
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.tab === tabName);
    if (btn.dataset.tab === tabName) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  });
  document.querySelectorAll(".view").forEach((view) => {
    const match = view.id === `view-${tabName}`;
    view.hidden = !match;
    view.classList.toggle("is-active", match);
  });
  if (tabName === "watchlist") renderWatchlist();
  if (tabName === "insights") loadInsights();
}

async function loadMeta() {
  try {
    const meta = await apiFetch("/api/meta");
    if (!meta.tmdb_configured) {
      const heroSlot = byId("heroSlot");
      heroSlot.parentNode.insertBefore(
        el(
          "div",
          { class: "source-banner" },
          "Showing classic catalog titles only."
        ),
        heroSlot.nextSibling
      );
    }
    const gSel = byId("filterGenre");
    for (const g of meta.genres) gSel.appendChild(el("option", { value: g }, g));

    const lSel = byId("filterLanguage");
    for (const l of meta.languages) {
      lSel.appendChild(el("option", { value: l.code }, `${langLabel(l.code)} (${l.count.toLocaleString()})`));
    }

    const mp = byId("moodPresets");
    clear(mp);
    for (const preset of meta.mood_presets) {
      mp.appendChild(
        el(
          "button",
          {
            class: "chip chip-sm",
            type: "button",
            onclick: () => {
              byId("moodInput").value = preset.query;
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
  byId("prevHero").onclick = () => showSlide(state.slide - 1);
  byId("nextHero").onclick = () => showSlide(state.slide + 1);

  // Nav tabs
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-go-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.goTab));
  });
  byId("brandHome").addEventListener("click", (e) => {
    e.preventDefault();
    switchTab("discover");
  });

  // Search
  const searchInput = byId("globalSearch");
  setupSearch(searchInput, byId("searchDropdown"), movie => openMovieDetails(movie.tmdb_id), runFullSearch);
  searchInput.addEventListener("input", () => {
    byId("clearSearchBtn").hidden = !searchInput.value;
    if (!searchInput.value) clearSearch();
  });
  byId("clearSearchBtn").onclick = () => {
    clearSearch();
    searchInput.focus();
  };
  byId("exitSearchBtn").onclick = clearSearch;

  document.querySelectorAll("[data-cat], [data-list-tab]").forEach(btn => {
    btn.setAttribute("aria-pressed", String(btn.classList.contains("is-active")));
  });
  const categories = document.querySelectorAll("[data-cat]");
  const categorySelect = byId("categorySelect");
  function chooseCategory(category) {
    categorySelect.value = category;
    categories.forEach(chip => {
      const active = chip.dataset.cat === category;
      chip.classList.toggle("is-active", active);
      chip.setAttribute("aria-pressed", String(active));
    });
    if (state.category === category) return;
    state.category = category;
    loadDiscoverFeed();
  }
  categories.forEach(chip => {
    categorySelect.add(new Option(chip.textContent, chip.dataset.cat));
    chip.onclick = () => chooseCategory(chip.dataset.cat);
  });
  categorySelect.onchange = () => chooseCategory(categorySelect.value);

  // Filters
  const filtersPanel = byId("filtersPanel");
  byId("toggleFiltersBtn").addEventListener("click", (e) => {
    filtersPanel.hidden = !filtersPanel.hidden;
    e.currentTarget.setAttribute("aria-expanded", String(!filtersPanel.hidden));
  });
  byId("filterMinRating").addEventListener("input", (e) => {
    byId("filterMinRatingVal").textContent = Number(e.target.value).toFixed(1);
  });
  byId("applyFiltersBtn").addEventListener("click", () => {
    state.filters = {
      genre: byId("filterGenre").value,
      language: byId("filterLanguage").value,
      decade: byId("filterDecade").value,
      minRating: Number(byId("filterMinRating").value),
      maxRuntime: byId("filterRuntime").value,
      sortBy: byId("filterSort").value,
    };
    state.filtersActive = Object.values(state.filters).some(Boolean);
    byId("toggleFiltersBtn").click();
    byId("toggleFiltersBtn").focus();
    loadDiscoverFeed();
  });
  byId("resetFiltersBtn").addEventListener("click", () => {
    state.filters = { genre: "", language: "", decade: "", minRating: 0, maxRuntime: "", sortBy: "" };
    state.filtersActive = false;
    byId("filterGenre").value = "";
    byId("filterLanguage").value = "";
    byId("filterDecade").value = "";
    byId("filterMinRating").value = "0";
    byId("filterMinRatingVal").textContent = "0.0";
    byId("filterRuntime").value = "";
    byId("filterSort").value = "";
    loadDiscoverFeed();
  });
  byId("loadMoreBtn").addEventListener("click", () => loadDiscoverFeed({ append: true }));
  byId("forYouRefreshBtn").onclick = () => {
    const grid = byId("forYouGrid");
    const cards = [...grid.children];
    for (let i = cards.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [cards[i], cards[j]] = [cards[j], cards[i]];
    }
    grid.replaceChildren(...cards);
  };

  // Surprise Me
  byId("surpriseBtn").addEventListener("click", async () => {
    byId("surpriseBtn").disabled = true;
    try {
      const g = state.filters.genre || "";
      const pick = await apiFetch(`/api/surprise?min_rating=7.2${g ? `&genre=${encodeURIComponent(g)}` : ""}`);
      if (!modalStack.length) openMovieDetails(pick.tmdb_id);
    } catch (err) {
      toast(err.message);
    } finally {
      byId("surpriseBtn").disabled = false;
    }
  });

  // Compare
  byId("compareBtn").addEventListener("click", openCompareModal);
  byId("clearCompareBtn").addEventListener("click", () => {
    state.compare = [];
    updateLibraryBadges();
    closeModal("compareModal");
    toast("Cleared comparison selection");
  });

  // Mood
  byId("moodForm").addEventListener("submit", (e) => {
    e.preventDefault();
    runMoodSearch(byId("moodInput").value.trim());
  });
  byId("moodQuality").addEventListener("input", (e) => {
    byId("moodQualityVal").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
  });

  // Mixer
  const mixer = byId("mixerSearch");
  setupSearch(mixer, byId("mixerDropdown"), movie => {
    addMixerSeed(movie);
    mixer.value = "";
    mixer.focus();
  });
  byId("mixerQuality").addEventListener("input", (e) => {
    byId("mixerQualityVal").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
  });
  byId("runMixBtn").addEventListener("click", runBlend);
  byId("clearMixBtn").addEventListener("click", () => {
    state.mixerSeeds = [];
    renderMixerSeeds();
    mixer.value = "";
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
      document.querySelectorAll("#listSubTabs .chip").forEach((c) => {
        c.classList.remove("is-active");
        c.setAttribute("aria-pressed", "false");
      });
      chip.setAttribute("aria-pressed", "true");
      chip.classList.add("is-active");
      state.listSubTab = chip.dataset.listTab;
      renderWatchlist();
    });
  });
  byId("exportListBtn").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify({ watchlist: state.watchlist, liked: state.liked }, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "movieflix-library.json";
    a.click();
    URL.revokeObjectURL(a.href);
    toast("Exported library JSON");
  });
  byId("importListInput").addEventListener("change", async (e) => {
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
      if (!byId("trailerModal").hidden) closeModal("trailerModal");
      else if (!byId("compareModal").hidden) closeModal("compareModal");
      else if (!byId("movieModal").hidden) closeModal("movieModal");
    } else if (!modalStack.length && e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")) {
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
  await loadDiscoverFeed();
  refreshForYouShelf();
}

init();
