"""Real MongoDB integration suite. Set RIGCHECK_TEST_MONGO=1 to use localhost."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from unittest.mock import patch

from bson import ObjectId
from fastapi.testclient import TestClient
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient

import app
import db
from auth import SESSION_COOKIE_NAME, CSRF_COOKIE_NAME


@unittest.skipUnless(os.getenv("RIGCHECK_TEST_MONGO") == "1", "requires isolated localhost MongoDB tests")
class ProfileApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name = "rigcheck_test_" + uuid4().hex
        sync = MongoClient("mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=3000)
        cls.addClassCleanup(sync.close)
        cls.addClassCleanup(sync.drop_database, name)
        cls.users = sync[name].users
        motor = AsyncIOMotorClient("mongodb://127.0.0.1:27017")
        cls.addClassCleanup(motor.close)
        cls.enterClassContext(patch.multiple(db, db=motor[name], _activity_collection=None, _ai_history_collection=None))
        cls.client = cls.enterClassContext(TestClient(app.app))
        cls.rig = dict(name="Laptop", cpu="Ryzen 5 5600H", gpu="RTX 3050 Laptop GPU", ram_gb=16, free_storage_gb=120)

    def setUp(self):
        self.user_id = ObjectId()
        self.token = uuid4().hex
        self.headers = {"Authorization": "Bearer " + self.token}
        self.users.insert_one({"_id": self.user_id, "interests": ["adventure"]})
        self.users.database.sessions.insert_one({"token": self.token, "user_id": str(self.user_id),
                                                "expires_at": "2099-01-01T00:00:00+00:00"})

    def call(self, method="GET", path="", **kwargs):
        return self.client.request(method, "/api/rigs" + path, headers=self.headers, **kwargs)

    def create(self, **changes):
        response = self.call("POST", json={**self.rig, **changes})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_lifecycle_and_legacy_user(self):
        self.assertEqual(self.call().json()["profiles"], [])
        self.assertNotIn("hardware_profiles", self.users.find_one({"_id": self.user_id}))
        first = self.create()
        a = first["active_id"]
        self.assertEqual(a, first["default_id"])
        second = self.create(name="Desktop")
        b = second["profiles"][1]["profile_id"]
        self.assertEqual(self.call("PUT", f"/{b}/active").json()["default_id"], a)
        self.assertEqual(self.call().json()["active_id"], b)
        body = {**self.rig, "name": "Work", "ram_gb": 32, "expected_updated_at": second["profiles"][1]["updated_at"]}
        self.assertEqual(self.call("PUT", f"/{b}", json=body).status_code, 200)
        self.assertEqual(self.call("PUT", f"/{b}", json=body).status_code, 409)
        detail = self.call(path=f"/{b}").json()
        self.assertEqual((detail["name"], detail["ram_gb"], detail["is_active"]), ("Work", 32, True))
        self.assertEqual(self.call("DELETE", f"/{b}").json()["active_id"], a)
        c = self.create(name="Second")["profiles"][1]["profile_id"]
        self.assertEqual(self.call("PUT", f"/{c}/default").json()["active_id"], a)
        self.assertEqual(self.call("DELETE", f"/{c}").json()["default_id"], a)
        empty = self.call("DELETE", f"/{a}").json()
        self.assertEqual((empty["active_id"], empty["default_id"], empty["profiles"]), (None, None, []))
        self.assertEqual(self.users.find_one({"_id": self.user_id})["interests"], ["adventure"])

    def test_feed_switch_and_return_to_legacy_feed(self):
        def feed():
            response = self.client.get("/api/recommendations/personalized?limit=12", headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        baseline = feed()
        self.assertNotIn("rig_key", baseline)
        first = self.create(free_storage_gb=0)
        limited = feed()
        second = self.create(cpu="Ryzen 5 5600X", gpu="RTX 4090", ram_gb=64, free_storage_gb=2000)
        powerful = second["profiles"][-1]["profile_id"]
        self.call("PUT", "/" + powerful + "/active").raise_for_status()
        updated = feed()
        self.assertNotEqual(updated["rig_key"], limited["rig_key"])
        for result in (limited, updated):
            for entry in result["recommendations"]:
                self.assertEqual(entry["rig_key"], result["rig_key"])
        self.assertTrue(any(g["rig_fit"]["state"] == "comfortable" for g in updated["recommendations"]))
        self.assertFalse(any(g["rig_fit"]["state"] == "comfortable" for g in limited["recommendations"]))
        self.call("DELETE", "/" + powerful).raise_for_status()
        self.call("DELETE", "/" + first["active_id"]).raise_for_status()
        self.assertEqual(baseline, feed())

    def test_validation_and_unknown(self):
        for field, value in (("ram_gb", 0), ("ram_gb", True), ("free_storage_gb", -1),
                             ("name", "   "), ("cpu", ""), ("gpu", 123), ("user_id", "another")):
            self.assertEqual(self.call("POST", json={**self.rig, field: value}).status_code, 422)
        self.assertEqual(self.call("POST", json={}).status_code, 422)
        profile = self.create(cpu="Prototype Purple", gpu="RTX 999999", free_storage_gb=0)["profiles"][0]
        self.assertEqual(len(profile["warnings"]), 2)
        self.assertIsNone(profile["gpu_id"])

        # Saved unknown hardware in Ask RigCheck AI degrades gracefully to Compatibility Unknown
        rec = self.client.post("/recommend", json={
            "saved_rig_search": True,
            "description": "racing",
            "budget": 2000,
            "gpu_name": "RTX 999999",
            "ram": 16,
            "cpu_name": "Prototype Purple",
            "storage_gb": 100,
        })
        self.assertEqual(rec.status_code, 200, rec.text)
        body = rec.json()
        self.assertTrue(body["compatibility_unknown"])
        self.assertIsNone(body["compatibility"])
        # Manual unrecognized hardware still returns 400
        bad = self.client.post("/recommend", json={
            "saved_rig_search": False,
            "description": "racing",
            "budget": 2000,
            "gpu_name": "RTX 999999",
            "ram": 16,
        })
        self.assertEqual(bad.status_code, 400)

        # Windows-formatted 13th Gen HX and Core Ultra CPUs + modern GPUs resolve cleanly with zero warnings
        for cpu_str, gpu_str in (
            ("13th Gen(R) Core (TM) i7-13650HX", "RTX 4050 Laptop GPU"),
            ("Intel(R) Core(TM) Ultra 5 125H (1.20 GHz)", "Intel Arc 140V"),
            ("AMD Ryzen 7 9800X3D", "RTX 5050 Laptop GPU"),
        ):
            modern = self.create(name="ModernRig", cpu=cpu_str, gpu=gpu_str)["profiles"][-1]
            self.assertEqual(modern["warnings"], [], f"Unexpected warnings for {cpu_str}/{gpu_str}: {modern}")
            self.assertIsNotNone(modern["cpu_id"])
            self.assertIsNotNone(modern["gpu_id"])

    def test_auth_csrf_and_ownership(self):
        self.assertEqual(self.client.get("/api/rigs").status_code, 401)
        rig_id = self.create()["active_id"]
        other = ObjectId()
        token = uuid4().hex
        self.users.insert_one({"_id": other})
        self.users.database.sessions.insert_one({"token": token, "user_id": str(other), "expires_at": "2099-01-01T00:00:00+00:00"})
        for method, suffix, body in (("GET", "", None), ("PUT", "", self.rig), ("DELETE", "", None),
                                     ("PUT", "/active", None), ("PUT", "/default", None)):
            response = self.client.request(method, f"/api/rigs/{rig_id}{suffix}", json=body,
                                           headers={"Authorization": "Bearer " + token})
            self.assertEqual(response.status_code, 404)
        cookies = {SESSION_COOKIE_NAME: self.token, CSRF_COOKIE_NAME: "test"}
        self.assertEqual(self.client.post("/api/rigs", cookies=cookies, json=self.rig).status_code, 403)
        self.assertEqual(self.client.post("/api/rigs", cookies=cookies, json=self.rig,
                                         headers={"Authorization": "Bearer ignored"}).status_code, 403)
        self.assertEqual(self.client.post("/api/rigs", cookies=cookies, json=self.rig,
                                         headers={"X-CSRF-Token": "test"}).status_code, 201)

    def test_simultaneous_creates_and_selections(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda n: self.create(name=str(n)), range(8)))
            state = self.call().json()
            ids = [p["profile_id"] for p in state["profiles"]]
            self.assertEqual(len(set(ids)), 8)
            list(pool.map(lambda i: self.call("PUT", f"/{i}/active").raise_for_status(), ids))
        final = self.call().json()
        self.assertIn(final["active_id"], ids)
        self.assertEqual(final["default_id"], ids[0])
        self.assertEqual(final["revision"], 16)
