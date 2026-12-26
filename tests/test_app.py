"""End-to-end verification tests for MovieFlix v4.0 engine and FastAPI routes."""

from __future__ import annotations

import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from engine import MovieEngine


class TestMovieEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = MovieEngine(main.ARTIFACTS_DIR)
        cls.engine.ensure_loaded()

    def test_zero_duplicate_ids_and_alignment(self) -> None:
        self.assertEqual(len(self.engine.tmdb_to_idx), self.engine.n_movies)
        self.assertGreater(self.engine.n_movies, 45_000)
        self.assertEqual(int(self.engine.csr_indptr[-1]), int(self.engine.csc_indptr[-1]))

    def test_canonical_title_resolution(self) -> None:
        # Previously overwritten by 2-vote duplicate tmdb_id=72003
        self.assertEqual(self.engine.movies[self.engine.resolve_idx(title="The Dark Knight")]["id"], 155)
        self.assertEqual(self.engine.movies[self.engine.resolve_idx(title="Interstellar")]["id"], 157336)
        self.assertEqual(self.engine.movies[self.engine.resolve_idx(title="Avengers: Age of Ultron")]["id"], 99861)
        self.assertEqual(self.engine.movies[self.engine.resolve_idx(title="Inception")]["id"], 27205)

    def test_similar_recommendations_quality_and_no_self(self) -> None:
        seed, recs = self.engine.recommend_similar(tmdb_id=99861, top_n=10)
        self.assertEqual(seed["title"], "Avengers: Age of Ultron")
        rec_titles = [r["title"] for r in recs]
        self.assertNotIn("Avengers: Age of Ultron", rec_titles)
        self.assertIn("The Avengers", rec_titles)
        self.assertTrue(any("match_percent" in r and "shared_keywords" in r for r in recs))

        _, dk_recs = self.engine.recommend_similar(tmdb_id=155, top_n=6)
        dk_titles = [r["title"] for r in dk_recs]
        self.assertIn("The Dark Knight Rises", dk_titles)
        self.assertIn("Batman Begins", dk_titles)

        _, ts_recs = self.engine.recommend_similar(tmdb_id=862, top_n=6)
        ts_titles = [r["title"] for r in ts_recs]
        self.assertIn("Toy Story 2", ts_titles)
        self.assertIn("Toy Story 3", ts_titles)

    def test_mood_and_blend_search(self) -> None:
        tokens, mood = self.engine.recommend_mood("mind bending space time travel thriller", top_n=10)
        self.assertGreater(len(tokens), 0)
        self.assertGreater(len(mood), 0)

        seeds, blend = self.engine.recommend_blend([27205, 157336], top_n=10)
        self.assertEqual(len(seeds), 2)
        blend_ids = {m["tmdb_id"] for m in blend}
        self.assertNotIn(27205, blend_ids)
        self.assertNotIn(157336, blend_ids)
        self.assertGreaterEqual(len(blend), 5)

    def test_browse_and_filters(self) -> None:
        total, gems = self.engine.browse_local(preset="hidden_gems", genres=["Drama"], min_rating=7.5, limit=10)
        self.assertGreater(total, 0)
        self.assertTrue(all(m["vote_average"] >= 7.5 for m in gems))
        self.assertTrue(all("Drama" in m["genres"] for m in gems))

    def test_no_heavy_ml_runtime_imports(self) -> None:
        forbidden = {"pandas", "scipy", "sklearn", "streamlit", "pyarrow"}
        loaded = {name.split(".")[0] for name in sys.modules}
        self.assertEqual(forbidden & loaded, set(), f"Heavy deps imported at runtime: {forbidden & loaded}")


class TestFastAPIRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = TestClient(main.app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def test_health_meta_stats(self) -> None:
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertGreater(body["movies_indexed"], 45_000)

        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/api/meta").status_code, 200)
        stats = self.client.get("/api/stats").json()
        self.assertGreater(len(stats["genre_counts"]), 10)

    def test_home_browse_search_surprise(self) -> None:
        home = self.client.get("/api/home?category=trending&limit=6")
        self.assertEqual(home.status_code, 200)
        self.assertEqual(len(home.json()), 6)

        bad = self.client.get("/api/home?category=invalid")
        self.assertEqual(bad.status_code, 400)

        browse = self.client.get("/api/browse?preset=classics&limit=6")
        self.assertEqual(browse.status_code, 200)
        self.assertGreater(browse.json()["total"], 10)

        search = self.client.get("/api/search?query=interstellar&include_tmdb=false&limit=5")
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json()["results"][0]["tmdb_id"], 157336)

        surprise = self.client.get("/api/surprise?min_rating=7.5")
        self.assertEqual(surprise.status_code, 200)
        self.assertIn("tmdb_id", surprise.json())

    @patch.object(main, "TMDB_API_KEY", "test")
    @patch.object(main, "tmdb_get")
    def test_browse_category_sort(self, tmdb_get) -> None:
        tmdb_get.return_value = {"results": [{"id": 1, "title": "Movie"}]}
        for preset, sort_by, expected in [
            ("top_rated", None, "vote_average.desc"),
            ("hidden_gems", None, "vote_average.desc"),
            ("blockbusters", None, "revenue.desc"),
            ("newest", None, "primary_release_date.desc"),
            ("blockbusters", "votes", "vote_count.desc"),
        ]:
            with self.subTest(preset=preset, sort_by=sort_by):
                params = {"preset": preset, "limit": 1}
                if sort_by:
                    params["sort_by"] = sort_by
                result = self.client.get("/api/browse", params=params)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(tmdb_get.await_args.args[1]["sort_by"], expected)

    @patch.object(main, "tmdb_get")
    def test_regional_watch_links(self, tmdb_get) -> None:
        link = "https://www.themoviedb.org/movie/157336/watch?locale=IN"
        tmdb_get.return_value = {
            "id": 157336,
            "title": "Interstellar",
            "watch/providers": {"results": {"IN": {
                "link": link,
                "free": [{"provider_name": "Free service", "logo_path": "/free.png"}],
                "ads": [{"provider_name": "Ad service"}],
                "rent": [{"provider_name": f"Store {i}"} for i in range(7)],
            }}},
        }
        providers = self.client.get("/api/movie/157336?region=in").json()["watch_providers"]
        self.assertIn("watch/providers", tmdb_get.await_args.args[1]["append_to_response"])
        self.assertEqual(providers["link"], link)
        self.assertEqual(providers["free"][0]["logo_url"], main.TMDB_IMG_W92 + "/free.png")
        self.assertEqual(providers["ads"][0]["name"], "Ad service")
        self.assertEqual(len(providers["rent"]), 7)

        missing = self.client.get("/api/movie/157336?region=GB").json()["watch_providers"]
        self.assertEqual(missing["region"], "GB")
        self.assertIsNone(missing["link"])
        self.assertFalse(missing["rent"])

    def test_recommend_and_compare_routes(self) -> None:
        sim = self.client.get("/api/recommend/similar?tmdb_id=155&top_n=6")
        self.assertEqual(sim.status_code, 200)
        self.assertIn(sim.json()["source"], {"hybrid_live", "hybrid_tfidf"})
        self.assertEqual(len(sim.json()["results"]), 6)

        mood = self.client.get("/api/recommend/mood?query=heist+robbery+detective&top_n=6")
        self.assertEqual(mood.status_code, 200)
        self.assertGreater(len(mood.json()["results"]), 0)

        blend = self.client.post("/api/recommend/blend", json={"tmdb_ids": [27205, 157336], "top_n": 6})
        self.assertEqual(blend.status_code, 200)
        self.assertEqual(len(blend.json()["results"]), 6)

        cmp_resp = self.client.get("/api/compare?ids=155,27205")
        self.assertEqual(cmp_resp.status_code, 200)
        self.assertEqual(len(cmp_resp.json()["movies"]), 2)
        self.assertIsNotNone(cmp_resp.json()["pairs"][0]["similarity_percent"])

        legacy = self.client.get("/recommend/tfidf?tmdb_id=862&top_n=5")
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(len(legacy.json()), 5)

    def test_new_tmdb_movies_live_scoring(self) -> None:
        if not main.TMDB_API_KEY:
            self.skipTest("TMDB_API_KEY not set")

        # 1. Dune: Part Two (2024) — brand new movie NOT in 2017 movies_metadata.csv
        sim = self.client.get("/api/recommend/similar?tmdb_id=693134&top_n=10")
        self.assertEqual(sim.status_code, 200)
        body = sim.json()
        self.assertEqual(body["seed"]["title"], "Dune: Part Two")
        self.assertGreater(body["live_candidates_scored"], 0)
        self.assertEqual(len(body["results"]), 10)
        self.assertTrue(all(r.get("match_percent") is not None for r in body["results"]))

        # 2. Compare brand-new Oppenheimer (2023) vs Interstellar (2014) -> real similarity %
        cmp_resp = self.client.get("/api/compare?ids=872585,157336")
        self.assertEqual(cmp_resp.status_code, 200)
        pair = cmp_resp.json()["pairs"][0]
        self.assertIsNotNone(pair["similarity_percent"])
        self.assertGreater(pair["similarity_percent"], 0)

        # 3. Blend Dune: Part Two (2024) + Interstellar (2014)
        blend = self.client.post("/api/recommend/blend", json={"tmdb_ids": [693134, 157336], "top_n": 8})
        self.assertEqual(blend.status_code, 200)
        b_body = blend.json()
        self.assertEqual(len(b_body["seeds"]), 2)
        self.assertGreater(b_body["live_candidates_scored"], 0)
        self.assertTrue(all(r.get("match_percent") is not None for r in b_body["results"]))

        # 4. Mood search includes live TMDB releases
        mood = self.client.get("/api/recommend/mood?query=mind+bending+space+time+travel&top_n=10")
        self.assertEqual(mood.status_code, 200)
        self.assertGreater(mood.json()["live_candidates_scored"], 0)

        # 5. Browse 2023+ returns live TMDB movies
        browse = self.client.get("/api/browse?preset=popular&year_min=2023&limit=8")
        self.assertEqual(browse.status_code, 200)
        self.assertEqual(browse.json()["source"], "tmdb_live")
        self.assertTrue(all((m.get("year") or 0) >= 2023 for m in browse.json()["results"]))

        # 6. Search surfaces new releases first
        search = self.client.get("/api/search?query=Dune+Part+Two&limit=5")
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json()["results"][0]["tmdb_id"], 693134)

    def test_static_frontend_served(self) -> None:
        index = self.client.get("/")
        self.assertEqual(index.status_code, 200)
        self.assertIn("MOVIEFLIX", index.text.upper())
        self.assertEqual(self.client.get("/styles.css").status_code, 200)
        self.assertEqual(self.client.get("/app.js").status_code, 200)
        self.assertEqual(self.client.get("/favicon.svg").status_code, 200)


if __name__ == "__main__":
    unittest.main()
