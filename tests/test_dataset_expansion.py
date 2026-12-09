"""Dataset Expansion Validation Tests (Day 26 — Feature 4)."""
import unittest
from model.steam_database import clear_cache, get_all_games, get_game_by_appid, search_games, get_database_stats
from model.rig_feed import compatibility
from model.rigcheck_engine import recommend_game


class DatasetExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        clear_cache()
        cls.games = get_all_games()

    def test_unique_game_count_exceeds_2500(self):
        appids = [g.get("appid") for g in self.games]
        self.assertGreaterEqual(len(self.games), 2500)
        self.assertEqual(len(appids), len(set(appids)), "Duplicate appids found in catalog")

    def test_existing_core_games_preserved(self):
        for appid in (730, 304430, 292030, 1091500, 72850):
            g = get_game_by_appid(appid)
            self.assertIsNotNone(g, f"Expected core game {appid} to remain in catalog")
            self.assertTrue(g.get("name"))

    def test_unknown_hardware_never_marked_compatible(self):
        rig = {
            "profile_id": "test",
            "updated_at": "2026-01-01T00:00:00Z",
            "cpu": "Intel Core i5-12400",
            "gpu": "RTX 3060",
            "ram_gb": 16,
            "free_storage_gb": 200,
        }
        unknown_checked = 0
        for g in self.games:
            m = g.get("minimum") or {}
            if not m:
                fit = compatibility(rig, g)
                self.assertEqual(fit["state"], "unknown")
                unknown_checked += 1
                if unknown_checked >= 10:
                    break

    def test_search_and_bm25_work_on_expanded_catalog(self):
        stats = get_database_stats()
        self.assertGreaterEqual(stats["total_games"], 2500)

        results = search_games("witcher")
        self.assertGreater(len(results), 0)

        rec = recommend_game(
            user_input="open world rpg story rich",
            budget=5000,
            gpu_name="RTX 3060",
            ram=16,
            cpu_name="Intel Core i5-12400",
            storage_gb=100,
        )
        self.assertIn("appid", rec)
        self.assertIn("compatibility", rec)


if __name__ == "__main__":
    unittest.main()
