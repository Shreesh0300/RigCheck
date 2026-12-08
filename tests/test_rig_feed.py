import unittest
from copy import deepcopy

from model.rig_feed import compatibility, assess, rank_candidates, sections
from unittest.mock import patch


def rig(cpu="Ryzen 5 5600X", gpu="RTX 3060", ram=16, storage=150):
    return dict(cpu=cpu, gpu=gpu, ram_gb=ram, free_storage_gb=storage, profile_id="one", updated_at="now")


def game():
    low = dict(cpu_raw="AMD Ryzen 3 1200", gpu_raw="GTX 1050", ram_raw="4 GB RAM", storage_raw="500 MB available")
    high = dict(cpu_raw="AMD Ryzen 5 5600X", gpu_raw="RTX 3060", ram_raw="16 GB RAM", storage_raw="10 GB available")
    return dict(minimum=low, recommended=high)


class RigFeedTests(unittest.TestCase):
    def test_three_hardware_levels(self):
        g = game()
        for pc, state in [(rig(ram=2), "below"), (rig(ram=8), "playable"), (rig(), "comfortable")]:
            fit = compatibility(pc, g)
            self.assertEqual(fit["state"], state)
            self.assertEqual("estimated_fps" in fit, state == "comfortable")

    def test_uncertain_evidence_and_known_failure(self):
        g = game()
        self.assertEqual(compatibility(rig(gpu="RTX 999999"), g)["state"], "unknown")
        self.assertEqual(compatibility(rig(), {})["state"], "unknown")
        del g["recommended"]
        self.assertEqual(compatibility(rig(), g)["state"], "playable")
        g["minimum"]["gpu_raw"] = "RTX 4090 or Prototype Unknown"
        self.assertEqual(compatibility(rig(), g)["state"], "unknown")
        self.assertIn("STORAGE", compatibility(rig(storage=0), g)["reason"])

    def test_requirement_and_spec_cache_keys(self):
        assess.cache_clear()
        g = game()
        fit = compatibility(rig(), g)
        fit["state"] = "mutated"
        self.assertEqual(compatibility(rig(), deepcopy(g))["state"], "comfortable")
        self.assertEqual(assess.cache_info().hits, 1)
        g["minimum"]["ram_raw"] = "64 GB"
        self.assertEqual(compatibility(rig(), g)["state"], "below")
        self.assertEqual(compatibility(rig(ram=64), g)["state"], "comfortable")

    def test_tier_only_and_ambiguous_capacity(self):
        g = game()
        del g["minimum"]["gpu_raw"]
        g["minimum"]["gpu_tiers"] = [{"tier": "D"}]
        self.assertEqual(compatibility(rig(), g)["state"], "comfortable")
        g["minimum"]["ram_raw"] = "4-8 GB"
        self.assertEqual(compatibility(rig(), g)["state"], "unknown")

    def test_ranking_and_sections(self):
        games = {n: game() for n in range(20)}
        for n in range(0, 20, 2):
            games[n]["minimum"]["ram_raw"] = "128 GB"
        candidates = [dict(appid=n, raw_score=20 if n==0 else 5, explanation="Because you enjoy RPG") for n in games]
        with patch("model.rig_feed.get_game_by_appid", side_effect=games.get):
            ranked = rank_candidates(candidates, rig(), 2)
        self.assertEqual(ranked[0]["appid"], 0)
        self.assertEqual(ranked[1]["rig_fit"]["state"], "comfortable")
        groups = sections(ranked, ranked[:2], False)
        ids = [g["appid"] for section in groups for g in section["games"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {r["appid"] for r in ranked[:2]})
        for group in groups:
            if "Upgrading" in group["title"]:
                self.assertTrue(all(g["rig_fit"]["state"]=="below" for g in group["games"]))
