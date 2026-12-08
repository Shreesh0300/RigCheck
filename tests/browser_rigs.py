"""Run with a Python installation containing Playwright, after a Vite production build."""
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.request import urlopen
from uuid import uuid4

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
PYTHON = str(ROOT / "venv/Scripts/python.exe")
SERVER = """
from app import app
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn,sys
@app.middleware("http")
async def spa(request, call_next):
    if request.url.path in ("/", "/for-you", "/my-rigs", "/my-games"):
        return FileResponse("dist/index.html")
    return await call_next(request)
app.mount("/", StaticFiles(directory="dist"))
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
"""


def run():
    database = "rigcheck_browser_test_" + uuid4().hex
    env = dict(os.environ, MONGODB_URI="mongodb://127.0.0.1:27017/?tls=false", MONGODB_DB_NAME=database, PYTHONUTF8="1")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([PYTHON, "-c", SERVER, str(port)], env=env, cwd=ROOT)
    try:
        for _ in range(100):
            try:
                with urlopen(base + "/stats", timeout=1):
                    break
            except OSError:
                time.sleep(.25)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context(base_url=base, viewport={"width": 1200, "height": 800})
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            credentials = dict(email=f"browser1_{uuid4().hex[:8]}@example.org", password=uuid4().hex)
            assert page.request.post(base + "/auth/register", data=credentials).ok
            assert page.request.post(base + "/auth/login", data=credentials).ok
            csrf = page.request.get(base + "/auth/me").json()["csrf_token"]
            assert page.request.put(base + "/api/preferences", data=dict(preferred_genres=["RPG", "Action"], onboarding_completed=True),
                                    headers={"X-CSRF-Token": csrf}).ok
            button = lambda name: page.get_by_role("button", name=name, exact=True)

            # Navigate to My Rigs via ProfileDropdown from Home
            page.goto(base + "/", wait_until="domcontentloaded")
            button("Account menu").click()
            page.get_by_role("menuitem", name="My Rigs").click()
            expect(page).to_have_url(base + "/my-rigs")
            button("Add Your First Rig").click()

            def save(name, cpu, gpu, ram, storage):
                for label, value in (("Rig name", name), ("CPU model", cpu), ("GPU model", gpu),
                                     ("Installed RAM (GB)", ram), ("Available storage (GB)", storage)):
                    page.get_by_label(label, exact=True).fill(value)
                button("Save rig").click()
                expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()

            # Create powerful desktop and genuine low-end laptop profiles
            save("Desktop", "Core i9-12900K", "RTX 4090", "64", "2000")
            button("Add rig").click()
            save("Laptop", "Intel Core i3-1005G1", "Intel UHD Graphics", "8", "50")
            button("Use this rig").click()
            expect(page.locator("article").filter(has_text="Laptop").get_by_text("Active", exact=True)).to_be_visible()

            # Verify persistence after reload
            page.reload(wait_until="domcontentloaded")
            expect(page.locator("article").filter(has_text="Laptop").get_by_text("Active", exact=True)).to_be_visible()

            # Ask RigCheck AI: prefill, temporary override, budget independence, saved unchanged, restore
            button("Open RigCheck AI Diagnostic").click()
            ram = page.get_by_placeholder("e.g. 16", exact=True)
            gpu = page.get_by_placeholder("e.g. RTX 4050", exact=True)
            cpu = page.get_by_placeholder("e.g. Core i5-12400F", exact=True)
            storage = page.get_by_placeholder("e.g. 250", exact=True)
            expect(ram).to_have_value("8")
            expect(gpu).to_have_value("Intel UHD Graphics")
            expect(cpu).to_have_value("Intel Core i3-1005G1")
            expect(storage).to_have_value("50")
            ram.fill("4")
            budget = page.get_by_placeholder("e.g. 3500")
            budget.fill("1500")
            page.get_by_placeholder("Tell RigCheck what you want to play...").fill("racing")
            with page.expect_response(lambda res: res.url.endswith("/recommend")) as result:
                button("Find My Game").click()
            assert result.value.ok
            payload = result.value.request.post_data_json
            assert (payload["ram"], payload["budget"], payload["description"]) == (4, 1500, "racing")
            stored = page.request.get(base + "/api/rigs").json()
            assert next(p for p in stored["profiles"] if p["profile_id"] == stored["active_id"])["ram_gb"] == 8
            selector = page.locator("select:visible").last
            selector.select_option(label="Desktop")
            expect(ram).to_have_value("64")
            expect(gpu).to_have_value("RTX 4090")
            expect(budget).to_have_value("1500")
            ram.fill("9")
            button("Restore saved specifications").click()
            expect(ram).to_have_value("64")
            button("Close diagnostic modal").click()

            # Hardware-aware FYP: Desktop (high-end) checks
            button("Open For You Recommendations").click()
            card = page.locator(".game-card").first
            expect(card).to_be_visible(timeout=15000)
            expect(page.get_by_text("Core i9-12900K · RTX 4090 · 64 GB RAM · 2000 GB free", exact=True)).to_be_visible()
            expect(card.locator("strong").last).to_be_visible()
            comfortable_card = page.locator(".game-card").filter(has_text="Runs Comfortably").first
            expect(comfortable_card).to_be_visible()
            expect(comfortable_card.locator("p").last).not_to_be_empty()

            # Modal integration + FPS shown ONLY when supported (Runs Comfortably)
            comfortable_card.click()
            expect(page.get_by_text("RigCheck Analysis", exact=True)).to_be_visible()
            expect(page.get_by_text("Desktop", exact=True).filter(visible=True).last).to_be_visible()
            expect(page.get_by_text("Estimated ", exact=False)).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_text("RigCheck Analysis", exact=True)).to_be_hidden()

            # Hover trailer regression: delay (400ms), muted playback, cleanup on leave, non-interference
            response = page.request.get(base + "/api/recommendations/personalized?limit=24").json()
            preview = next(g for g in response["recommendations"] if g.get("trailer"))
            preview_card = page.locator(".game-card").filter(has=page.get_by_role("heading", name=preview["name"], exact=True)).first
            page.mouse.move(1, 1)
            preview_card.hover()
            page.wait_for_timeout(120)
            assert preview_card.locator("video").count() == 0, "Hover delay should prevent immediate trailer mount"
            expect(preview_card.locator("video")).to_be_visible(timeout=5000)
            assert preview_card.locator("video").evaluate("v => v.muted === true")
            page.mouse.move(1, 1)
            expect(preview_card.locator("video")).to_have_count(0)

            # Switch to low-end Laptop in FYP and verify compatibility changes + FPS gated off when unsupported
            page.get_by_label("Active rig").select_option(label="Laptop")
            expect(page.get_by_text("Intel Core i3-1005G1 · Intel UHD Graphics · 8 GB RAM · 50 GB free", exact=True)).to_be_visible()
            below_card = page.locator(".game-card").filter(has_text="Below Requirements").first
            expect(below_card).to_be_visible(timeout=15000)
            below_card.click()
            expect(page.get_by_text("RigCheck Analysis", exact=True)).to_be_visible()
            expect(page.get_by_text("Laptop", exact=True).filter(visible=True).last).to_be_visible()
            expect(page.get_by_text("Estimated ", exact=False)).to_have_count(0)

            # Cross-tab synchronization while GameDetailModal is open
            other = page.context.new_page()
            other.goto(base + "/my-rigs", wait_until="domcontentloaded")
            other.get_by_label("Active rig").select_option(label="Desktop")
            expect(page.get_by_text("Desktop", exact=True).filter(visible=True).last).to_be_visible()
            expect(page.locator("select").first.locator("option:checked")).to_have_text("Desktop")
            page.keyboard.press("Escape")
            expect(page.get_by_text("RigCheck Analysis", exact=True)).to_be_hidden()
            expect(page.get_by_text("64 GB RAM", exact=False).first).to_be_visible()
            other.get_by_label("Active rig").select_option(label="Laptop")
            expect(page.get_by_text("8 GB RAM", exact=False).first).to_be_visible()
            other.get_by_label("Active rig").select_option(label="Desktop")
            expect(page.get_by_text("64 GB RAM", exact=False).first).to_be_visible()
            other.close()

            # Delayed API response protection: old Desktop response arrives after switching to Laptop
            old_feed = page.request.get(base + "/api/recommendations/personalized?limit=24").json()
            held = []
            page.route("**/api/recommendations/personalized?*refresh=true", lambda route: held.append(route))
            button("Refresh Feed").click()
            for _ in range(50):
                if held:
                    break
                page.wait_for_timeout(50)
            assert held
            page.get_by_label("Active rig").select_option(label="Laptop")
            expect(page.get_by_text("8 GB RAM", exact=False).first).to_be_visible()
            expect(card).to_be_visible()
            held[0].fulfill(json=old_feed)
            page.wait_for_timeout(150)
            expect(page.get_by_text("Failed to Load Feed")).to_have_count(0)
            expect(page.get_by_text("8 GB RAM", exact=False).first).to_be_visible()
            page.unroute("**/api/recommendations/personalized?*refresh=true")

            # Rapid profile switching settles on latest active rig
            sel = page.get_by_label("Active rig")
            sel.select_option(label="Desktop")
            sel.select_option(label="Laptop")
            expect(page.get_by_text("8 GB RAM", exact=False).first).to_be_visible(timeout=15000)
            expect(card).to_be_visible()

            # Already Played synchronization + discovery exclusion + zero discovery duplicates
            played_title = card.get_by_role("heading").inner_text()
            card.get_by_role("button", name="Mark as Played", exact=True).click()
            played = page.locator("section").filter(has=page.get_by_role("heading", name="From Your Played Collection", exact=True))
            expect(played.get_by_role("heading", name=played_title, exact=True)).to_be_visible(timeout=15000)
            main_grid = page.locator("div.grid").first
            expect(main_grid.get_by_role("heading", name=played_title, exact=True)).to_have_count(0)
            discovery_sections = page.locator("section").filter(has_not=page.get_by_role("heading", name="From Your Played Collection", exact=True)).locator(".game-card h3")
            titles = discovery_sections.all_inner_texts()
            assert played_title not in titles, f"{played_title} leaked into discovery sections"
            assert len(titles) == len(set(titles)), "Duplicate discovery cards across FYP sections"

            # Touch/mobile interaction test in isolated touch context sharing authenticated state
            touch_ctx = browser.new_context(base_url=base, viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True,
                                            storage_state=context.storage_state())
            touch_page = touch_ctx.new_page()
            touch_page.goto(base + "/for-you", wait_until="domcontentloaded")
            touch_card = touch_page.locator(".game-card").first
            expect(touch_card).to_be_visible(timeout=15000)
            touch_card.tap()
            expect(touch_page.get_by_text("RigCheck Analysis", exact=True)).to_be_visible()
            touch_page.wait_for_timeout(450)
            assert touch_card.locator("video").count() == 0
            touch_ctx.close()

            # Error handling and recovery:
            # 1) Temporary HTTP 503 followed by successful Try Again AND subsequent Refresh Feed
            page.route("**/api/recommendations/personalized*", lambda route: route.fulfill(status=503, json={"detail": "Test unavailable"}), times=1)
            button("Refresh Feed").click()
            expect(page.get_by_text("Failed to Load Feed")).to_be_visible()
            button("Try Again").click()
            expect(card).to_be_visible(timeout=15000)
            expect(page.get_by_text("Failed to Load Feed")).to_have_count(0)
            button("Refresh Feed").click()
            expect(card).to_be_visible(timeout=15000)

            # 2) Temporary network failure followed by successful Try Again
            page.route("**/api/recommendations/personalized*", lambda route: route.abort(), times=1)
            button("Refresh Feed").click()
            expect(page.get_by_text("Failed to Load Feed")).to_be_visible()
            button("Try Again").click()
            expect(card).to_be_visible(timeout=15000)

            # 3) Expired / invalid authentication (401) surfaces session error cleanly and recovers when unrouted
            page.route("**/api/recommendations/personalized*", lambda route: route.fulfill(status=401, json={"detail": "Not authenticated"}), times=1)
            button("Refresh Feed").click()
            expect(page.get_by_text("Failed to Load Feed")).to_be_visible()
            expect(page.get_by_text("session has expired", exact=False)).to_be_visible()
            button("Try Again").click()
            expect(card).to_be_visible(timeout=15000)

            # My Rigs: Failed profile update error handling, Rename, Default, Mobile layout, Active & Final deletion
            page.goto(base + "/my-rigs", wait_until="domcontentloaded")
            article = page.locator("article").filter(has_text="Laptop")
            article.get_by_text("Edit", exact=True).click()
            page.route("**/api/rigs/*", lambda route: route.fulfill(status=500, json={"detail": "Simulated update failure"}) if route.request.method == "PUT" else route.continue_(), times=1)
            page.get_by_label("Rig name").fill("BrokenEdit")
            button("Save rig").click()
            expect(page.get_by_role("alert")).to_contain_text("Simulated update failure")
            button("Cancel").click()
            expect(page.locator("article").filter(has_text="Laptop")).to_be_visible()

            article.get_by_text("Edit", exact=True).click()
            page.get_by_label("Rig name").fill("College")
            button("Save rig").click()
            article = page.locator("article").filter(has_text="College")
            article.get_by_text("Set as default").click()
            expect(article.get_by_text("Default", exact=True)).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            article.get_by_text("Delete", exact=True).click()
            button("Keep rig").click()
            article.get_by_text("Delete", exact=True).click()
            button("Confirm delete").click()
            expect(article).to_have_count(0)
            expect(page.locator("article").get_by_text("Active", exact=True)).to_be_visible()
            expect(page.locator("article").get_by_text("Default", exact=True)).to_be_visible()

            # Delete final profile -> verify no-profile experience across My Rigs, FYP, Ask RigCheck AI
            page.locator("article").filter(has_text="Desktop").get_by_text("Delete", exact=True).click()
            button("Confirm delete").click()
            expect(button("Add Your First Rig")).to_be_visible()
            button("Open For You Recommendations").click()
            expect(page.get_by_text("Add your PC to see which games it can run", exact=True)).to_be_visible(timeout=15000)
            expect(page.locator(".game-card").first).to_be_visible()
            expect(page.locator(".game-card").first.locator("strong")).to_have_count(0)
            button("Open RigCheck AI Diagnostic").click()
            expect(page.get_by_label("Active rig")).to_have_count(0)
            expect(page.get_by_placeholder("e.g. RTX 4050", exact=True)).to_be_visible()
            button("Close diagnostic modal").click()

            # Logout clears state and blocks /api/rigs; second isolated account sees only its own rigs
            button("Account menu").click()
            page.get_by_role("menuitem", name="Logout").click()
            expect(page.get_by_placeholder("Enter your email address")).to_be_visible()
            assert page.request.get(base + "/api/rigs").status == 401

            creds2 = dict(email=f"browser2_{uuid4().hex[:8]}@example.org", password=uuid4().hex)
            assert page.request.post(base + "/auth/register", data=creds2).ok
            assert page.request.post(base + "/auth/login", data=creds2).ok
            page.goto(base + "/my-rigs", wait_until="domcontentloaded")
            expect(button("Add Your First Rig")).to_be_visible()
            button("Add Your First Rig").click()
            save("UserTwoRig", "Ryzen 5 5600X", "RTX 3060", "16", "250")
            button("Account menu").click()
            page.get_by_role("menuitem", name="Logout").click()
            expect(page.get_by_placeholder("Enter your email address")).to_be_visible()

            assert page.request.post(base + "/auth/login", data=credentials).ok
            page.goto(base + "/my-rigs", wait_until="domcontentloaded")
            expect(button("Add Your First Rig")).to_be_visible()
            expect(page.locator("article").filter(has_text="UserTwoRig")).to_have_count(0)

            assert not errors, errors
            browser.close()
            print("Browser passed: CRUD, active/default, fallback, no-profile, diagnostic override/restore, FYP badges/sections/FPS gating, hover delay/muted/cleanup, touch, cross-tab, stale response, rapid switch, Already Played sync, 503/network/401/PUT error recovery, mobile, logout & user isolation.")
    finally:
        server.terminate()
        server.wait(timeout=10)
        subprocess.run([PYTHON, "-c", "from pymongo import MongoClient; import sys; MongoClient('mongodb://127.0.0.1:27017').drop_database(sys.argv[1])", database], check=True)


if __name__ == "__main__":
    run()
