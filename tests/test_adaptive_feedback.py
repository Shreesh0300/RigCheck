"""Adaptive FYP Feedback System Tests (Day 26 — Feature 3)."""
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from bson import ObjectId
from fastapi.testclient import TestClient

import app as api
import auth
from model import feedback_engine as fb
from model.personalized_engine import generate_personalized_feed
from model.steam_database import get_game_by_appid


class AdaptiveFeedbackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user_a_id = ObjectId()
        self.user_b_id = ObjectId()
        self.user_a = auth.AuthenticatedUser(self.user_a_id)
        self.user_b = auth.AuthenticatedUser(self.user_b_id)

        self.profiles_store: dict[str, dict] = {}
        self.events_store: list[dict] = []
        self.users_store: dict[str, dict] = {
            str(self.user_a_id): {"_id": self.user_a_id, "preferred_genres": [], "interests": [], "feed_revision": 1},
            str(self.user_b_id): {"_id": self.user_b_id, "preferred_genres": [], "interests": [], "feed_revision": 1},
        }
        self.activities_store: dict[str, list[dict]] = {
            str(self.user_a_id): [],
            str(self.user_b_id): [],
        }

        # Mock feedback profiles collection
        self.profiles_col = AsyncMock()

        async def mock_profile_find_one(flt):
            uid = str(flt.get("user_id"))
            return self.profiles_store.get(uid)

        async def mock_profile_find_one_and_update(flt, upd, *, upsert=False, return_document=None):
            uid = str(flt.get("user_id"))
            doc = self.profiles_store.get(uid)
            if doc is None:
                if not upsert:
                    return None
                doc = {"user_id": flt.get("user_id"), **upd.get("$setOnInsert", {})}
            if "$set" in upd:
                doc.update(upd["$set"])
            self.profiles_store[uid] = doc
            return doc

        async def mock_profile_update_one(flt, upd, *, upsert=False):
            await mock_profile_find_one_and_update(flt, upd, upsert=upsert)

        self.profiles_col.find_one.side_effect = mock_profile_find_one
        self.profiles_col.find_one_and_update.side_effect = mock_profile_find_one_and_update
        self.profiles_col.update_one.side_effect = mock_profile_update_one

        # Mock feedback events collection
        self.events_col = AsyncMock()

        async def mock_event_insert_one(doc):
            self.events_store.append(doc)

        self.events_col.insert_one.side_effect = mock_event_insert_one

        # Mock activity collection
        self.activity_col = AsyncMock()

        def mock_activity_find(flt):
            uid = str(flt.get("user_id"))
            docs = self.activities_store.get(uid, [])
            cursor = MagicMock()
            cursor.to_list = AsyncMock(return_value=docs)
            return cursor

        self.activity_col.find = mock_activity_find

        # Mock db
        self.mock_db = MagicMock()
        self.users_col = AsyncMock()
        self.mock_db.__getitem__.return_value = self.users_col

        self.enterContext(patch.object(fb, "get_feedback_profiles_collection", new=AsyncMock(return_value=self.profiles_col)))
        self.enterContext(patch.object(fb, "get_feedback_events_collection", new=AsyncMock(return_value=self.events_col)))
        self.enterContext(patch.object(fb, "get_database", return_value=self.mock_db))
        self.enterContext(patch("model.personalized_engine.get_activity_collection", new=AsyncMock(return_value=self.activity_col)))
        self.enterContext(patch("model.personalized_engine.get_user_preferences", new=self.mock_get_prefs))
        self.enterContext(patch("model.personalized_engine.get_user_ai_history", new=AsyncMock(return_value=[])))

    async def mock_get_prefs(self, user):
        u = self.users_store[str(user.id)]
        return {
            "preferred_genres": u.get("preferred_genres", []),
            "interests": u.get("interests", []),
            "feed_revision": u.get("feed_revision", 1),
            **({"active_rig": u["active_rig"]} if "active_rig" in u else {}),
        }

    async def test_new_user_no_feedback_cold_start(self):
        feed = await generate_personalized_feed(self.user_a, limit=12)
        self.assertTrue(feed["success"])
        self.assertTrue(feed["is_cold_start"])
        self.assertEqual(len(feed["recommendations"]), 12)

    async def test_positive_interactions_and_wishlist(self):
        # Witcher 3 (292030) is RPG; Skyrim (72850) is RPG
        res1 = await fb.record_feedback_event(self.user_a, 292030, "wishlist_added", source="fyp")
        self.assertEqual(res1["weight_applied"], 5.0)
        self.assertFalse(res1["deduplicated"])

        res2 = await fb.record_feedback_event(self.user_a, 72850, "game_opened", source="detail_modal")
        self.assertEqual(res2["weight_applied"], 2.0)

        profile = await fb.get_feedback_profile(self.user_a)
        self.assertGreater(profile["genre_weights"].get("rpg", 0.0), 0.0)
        self.assertGreater(profile["category_weights"].get("single-player", 0.0), 0.0)

        # Feed should no longer be cold-start and should reflect RPG preference
        feed = await generate_personalized_feed(self.user_a, limit=15)
        self.assertFalse(feed["is_cold_start"])
        rpg_count = sum(1 for r in feed["recommendations"] if "RPG" in (r.get("genres") or []))
        self.assertGreater(rpg_count, 0)

    async def test_repeated_clicks_and_opens_deduplicated(self):
        # First open: +2.0
        r1 = await fb.record_feedback_event(self.user_a, 292030, "game_opened")
        self.assertEqual(r1["weight_applied"], 2.0)
        self.assertFalse(r1["deduplicated"])

        # Immediate repeat open within cooldown: deduplicated (+0.0)
        r2 = await fb.record_feedback_event(self.user_a, 292030, "game_opened")
        self.assertEqual(r2["weight_applied"], 0.0)
        self.assertTrue(r2["deduplicated"])

        # First recommendation click: +1.5; repeat click: deduplicated
        c1 = await fb.record_feedback_event(self.user_a, 292030, "recommendation_clicked")
        c2 = await fb.record_feedback_event(self.user_a, 292030, "recommendation_clicked")
        self.assertEqual(c1["weight_applied"], 1.5)
        self.assertFalse(c1["deduplicated"])
        self.assertEqual(c2["weight_applied"], 0.0)
        self.assertTrue(c2["deduplicated"])

    async def test_negative_dismissal_excludes_game_from_fyp(self):
        feed_before = await generate_personalized_feed(self.user_a, limit=12)
        target_appid = feed_before["recommendations"][0]["appid"]

        res = await fb.record_feedback_event(self.user_a, target_appid, "not_interested", source="fyp")
        self.assertEqual(res["weight_applied"], -5.0)

        feed_after = await generate_personalized_feed(self.user_a, limit=20)
        rec_ids = {r["appid"] for r in feed_after["recommendations"]}
        self.assertNotIn(target_appid, rec_ids)

        # Even on refresh, dismissed game must stay excluded
        feed_refreshed = await generate_personalized_feed(self.user_a, limit=20, refresh=True)
        self.assertNotIn(target_appid, {r["appid"] for r in feed_refreshed["recommendations"]})

    async def test_already_played_is_neutral_and_does_not_penalize_genres(self):
        # Establish positive RPG weight first
        await fb.record_feedback_event(self.user_a, 72850, "wishlist_added")
        rpg_before = (await fb.get_feedback_profile(self.user_a))["genre_weights"].get("rpg", 0.0)

        # Marking another RPG (292030) as already_played must not reduce rpg_before
        res = await fb.record_feedback_event(self.user_a, 292030, "already_played")
        self.assertEqual(res["weight_applied"], 0.0)
        rpg_after = (await fb.get_feedback_profile(self.user_a))["genre_weights"].get("rpg", 0.0)
        self.assertEqual(rpg_before, rpg_after)

    async def test_user_profile_isolation_and_persistence(self):
        await fb.record_feedback_event(self.user_a, 292030, "wishlist_added")
        await fb.record_feedback_event(self.user_b, 304430, "not_interested")

        prof_a = await fb.get_feedback_profile(self.user_a)
        prof_b = await fb.get_feedback_profile(self.user_b)

        self.assertIn(292030, prof_a["wishlisted_appids"])
        self.assertNotIn(292030, prof_b["wishlisted_appids"])
        self.assertIn(304430, prof_b["dismissed_appids"])
        self.assertNotIn(304430, prof_a["dismissed_appids"])

    async def test_fyp_refresh_rotates_and_preserves_diversity(self):
        await fb.record_feedback_event(self.user_a, 292030, "wishlist_added")
        feed1 = await generate_personalized_feed(self.user_a, limit=12, refresh=False)
        ids1 = [r["appid"] for r in feed1["recommendations"]]

        feed2 = await generate_personalized_feed(self.user_a, limit=12, refresh=True)
        ids2 = [r["appid"] for r in feed2["recommendations"]]

        # Refresh should rotate at least some recommendations
        self.assertNotEqual(ids1, ids2)
        # Diversity: no single primary genre should dominate > max_per_genre (3 for limit=12)
        from collections import Counter
        primary_genres = Counter(
            (r["genres"][0].lower() if r.get("genres") else "other")
            for r in feed2["recommendations"]
        )
        self.assertLessEqual(max(primary_genres.values()), 3)

    async def test_hardware_compatibility_preserved_with_feedback(self):
        # Give user_a a low-end active rig and strong positive feedback
        self.users_store[str(self.user_a_id)]["active_rig"] = {
            "profile_id": "rig1",
            "updated_at": "2026-01-01T00:00:00Z",
            "cpu": "Intel Core i3-10100",
            "gpu": "GTX 1050",
            "ram_gb": 8,
            "free_storage_gb": 100,
        }
        await fb.record_feedback_event(self.user_a, 292030, "wishlist_added")
        feed = await generate_personalized_feed(self.user_a, limit=12)
        self.assertIn("rig_key", feed)
        for rec in feed["recommendations"]:
            self.assertIn("rig_fit", rec)
            self.assertIn(rec["rig_fit"]["state"], ("comfortable", "playable", "below", "unknown"))

    async def test_missing_feedback_store_graceful_fallback(self):
        with patch.object(fb, "get_feedback_profiles_collection", side_effect=RuntimeError("DB down")):
            feed = await generate_personalized_feed(self.user_a, limit=10)
            self.assertTrue(feed["success"])
            self.assertEqual(len(feed["recommendations"]), 10)


class AdaptiveFeedbackEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)
        self.addCleanup(self.client.close)

    def test_feedback_endpoints_require_auth_and_csrf(self):
        # Unauthenticated request -> 401
        resp = self.client.post("/api/feedback", json={"appid": 292030, "event_type": "game_opened"})
        self.assertEqual(resp.status_code, 401)

        # Authenticated via session cookie without CSRF -> 403
        user = auth.AuthenticatedUser(ObjectId())
        api.app.dependency_overrides[auth.require_authenticated_user] = lambda: user
        try:
            self.client.cookies.set(auth.SESSION_COOKIE_NAME, "test-session-token")
            resp2 = self.client.post("/api/feedback", json={"appid": 292030, "event_type": "game_opened"})
            self.assertEqual(resp2.status_code, 403)
        finally:
            self.client.cookies.clear()
            api.app.dependency_overrides.clear()

    def test_feedback_post_and_profile_get_authenticated(self):
        user = auth.AuthenticatedUser(ObjectId())
        api.app.dependency_overrides[auth.require_authenticated_user] = lambda: user
        api.app.dependency_overrides[auth.require_csrf] = lambda: None
        try:
            with patch("app.record_feedback_event", new=AsyncMock(return_value={
                "success": True, "appid": 292030, "event_type": "game_opened", "weight_applied": 2.0, "deduplicated": False
            })):
                resp = self.client.post("/api/feedback", json={"appid": 292030, "event_type": "game_opened"})
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.json()["success"])

            with patch("app.get_feedback_profile", new=AsyncMock(return_value={
                "genre_weights": {"rpg": 3.0}, "category_weights": {"single-player": 2.0}, "dismissed_appids": []
            })):
                resp_prof = self.client.get("/api/feedback/profile")
                self.assertEqual(resp_prof.status_code, 200)
                self.assertEqual(resp_prof.json()["profile"]["top_genres"][0]["genre"], "Rpg")
        finally:
            api.app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
