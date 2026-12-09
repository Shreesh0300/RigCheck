"""
expand_to_2500.py — Expand RigCheck game dataset from 1,000 to 2,500+ unique games.

Reuses the existing Steam pipeline helpers from steam/expand_to_1000.py:
  - parse_game_from_steam (preserves minimum & recommended raw + parsed fields)
  - apply_tier_mapping (maps CPUs/GPUs using cpu_lookup.json & gpu_lookup.json)
  - Robust duplicate detection (AppID, steam_appid, normalized title + edition awareness)
  - Resumable checkpointing (data/expand_2500_checkpoint.json)
  - Validation report generation (data/expansion_validation_report.json)
"""

import json
import os
import re
import sys
import time
from collections import Counter
from typing import Any

import httpx

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from steam.expand_to_1000 import (  # noqa: E402
    CPU_LUT,
    DATA_DIR,
    DB_FILE,
    GPU_LUT,
    _build_lookup,
    apply_tier_mapping,
    load_json,
    parse_game_from_steam,
    save_json,
)

CHECKPOINT_FILE = os.path.join(DATA_DIR, "expand_2500_checkpoint.json")
REPORT_FILE = os.path.join(DATA_DIR, "expansion_validation_report.json")
APPID_POOL_FILE = os.path.join(DATA_DIR, "games_appid.json")

TARGET_TOTAL_GAMES = 2550
REQUEST_DELAY_SEC = 0.35

EDITION_MARKERS = (
    "remastered",
    "remake",
    "definitive edition",
    "enhanced edition",
    "goty",
    "game of the year",
    "director's cut",
    "complete edition",
    "legacy",
    "classic",
    "anniversary",
    "hd",
    "vr",
    "part i",
    "part ii",
    "2007",
    "2009",
    "2023",
    "2024",
    "2025",
)


def normalize_title(name: str) -> str:
    """Normalize title for duplicate comparison while preserving edition/year words."""
    if not name:
        return ""
    cleaned = re.sub(r"[™®©:]", "", name.lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def is_distinct_edition(name_a: str, name_b: str) -> bool:
    """Return True if two titles differ by edition/remaster markers or year."""
    na = normalize_title(name_a)
    nb = normalize_title(name_b)
    if na == nb:
        return False
    for marker in EDITION_MARKERS:
        if (marker in na) != (marker in nb):
            return True
    return False


def assess_req_quality(req: dict[str, Any] | None) -> str:
    """Assess whether a requirement block is structured, partial, or unavailable."""
    if not req or not isinstance(req, dict):
        return "unavailable"
    has_cpu = bool(req.get("cpu_tiers") or req.get("cpu"))
    has_gpu = bool(req.get("gpu_tiers") or req.get("gpu"))
    has_ram = bool(req.get("ram_gb"))
    if has_cpu and has_gpu and has_ram:
        return "structured"
    if has_cpu or has_gpu or has_ram or req.get("cpu_raw") or req.get("gpu_raw") or req.get("ram_raw"):
        return "partial"
    return "unavailable"


def discover_candidate_appids(existing_appids: set[int]) -> list[int]:
    """Collect diverse PC game App IDs from SteamSpy + local games_appid.json."""
    candidates: list[int] = []
    seen: set[int] = set(existing_appids)

    endpoints = [
        "https://steamspy.com/api.php?request=top100in2weeks",
        "https://steamspy.com/api.php?request=top100forever",
        "https://steamspy.com/api.php?request=top100owned",
        "https://steamspy.com/api.php?request=all&page=0",
        "https://steamspy.com/api.php?request=all&page=1",
        "https://steamspy.com/api.php?request=all&page=2",
        "https://steamspy.com/api.php?request=all&page=3",
        "https://steamspy.com/api.php?request=all&page=4",
        "https://steamspy.com/api.php?request=genre&genre=RPG",
        "https://steamspy.com/api.php?request=genre&genre=Strategy",
        "https://steamspy.com/api.php?request=genre&genre=Indie",
        "https://steamspy.com/api.php?request=genre&genre=Simulation",
        "https://steamspy.com/api.php?request=genre&genre=Racing",
        "https://steamspy.com/api.php?request=genre&genre=Sports",
    ]

    with httpx.Client(timeout=15.0) as client:
        for url in endpoints:
            try:
                resp = client.get(url)
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, dict):
                        for key in payload.keys():
                            if str(key).isdigit():
                                aid = int(key)
                                if aid > 0 and aid not in seen:
                                    seen.add(aid)
                                    candidates.append(aid)
                time.sleep(0.5)
            except Exception as exc:
                print(f"[Discovery] Warning fetching {url}: {exc}")

    # Supplement from local games_appid.json if needed
    if len(candidates) < 4000 and os.path.exists(APPID_POOL_FILE):
        try:
            pool = load_json(APPID_POOL_FILE)
            for item in pool:
                aid = item.get("appid") if isinstance(item, dict) else item
                if isinstance(aid, int) and aid > 0 and aid not in seen:
                    seen.add(aid)
                    candidates.append(aid)
                if len(candidates) >= 6000:
                    break
        except Exception as exc:
            print(f"[Discovery] Warning reading {APPID_POOL_FILE}: {exc}")

    return candidates


def fetch_steam_app(client: httpx.Client, appid: int) -> tuple[str, dict[str, Any] | None]:
    """Fetch a single Steam appdetails record with 429 backoff."""
    url = f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=in&l=english"
    for attempt in range(3):
        try:
            resp = client.get(url)
            if resp.status_code == 429:
                wait = 35 * (attempt + 1)
                print(f"[RateLimit] 429 on appid={appid}, sleeping {wait}s...")
                time.sleep(wait)
                continue
            if resp.status_code != 200:
                return f"http_{resp.status_code}", None
            data = resp.json()
            entry = data.get(str(appid), {})
            if not entry.get("success"):
                return "unsuccessful", None
            app_data = entry.get("data")
            if not app_data:
                return "empty_data", None
            if app_data.get("type") != "game":
                return f"not_game:{app_data.get('type')}", None
            platforms = app_data.get("platforms") or {}
            if not platforms.get("windows", False):
                return "not_windows", None
            return "ok", app_data
        except Exception as exc:
            if attempt == 2:
                return f"error:{type(exc).__name__}", None
            time.sleep(2.0)
    return "failed", None


def build_validation_report(
    games: list[dict[str, Any]],
    initial_count: int,
    newly_added_count: int,
    duplicates_prevented: int,
    suspicious_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate a comprehensive dataset validation report."""
    appids = [g.get("appid") for g in games]
    unique_appids = len(set(appids))
    genre_dist: Counter[str] = Counter()
    missing_fields: Counter[str] = Counter()

    min_structured = 0
    rec_structured = 0
    hw_unknown = 0
    complete_meta = 0
    free_count = 0

    for g in games:
        if g.get("is_free"):
            free_count += 1
        genres = g.get("genres") or []
        for gn in genres:
            genre_dist[gn] += 1

        required_meta = ("name", "genres", "developers", "release_date", "short_description", "header_image")
        has_all_meta = all(bool(g.get(f)) for f in required_meta)
        if has_all_meta:
            complete_meta += 1
        for f in ("name", "genres", "developers", "publishers", "release_date", "short_description", "header_image", "price_overview"):
            if not g.get(f):
                missing_fields[f] += 1

        m = g.get("minimum") or {}
        r = g.get("recommended") or {}
        has_min = bool((m.get("cpu_tiers") or m.get("cpu")) and (m.get("gpu_tiers") or m.get("gpu")) and m.get("ram_gb"))
        has_rec = bool((r.get("cpu_tiers") or r.get("cpu")) and (r.get("gpu_tiers") or r.get("gpu")) and r.get("ram_gb"))
        if has_min:
            min_structured += 1
        if has_rec:
            rec_structured += 1
        if not (m.get("cpu_tiers") or m.get("gpu_tiers") or m.get("ram_gb")):
            hw_unknown += 1

    return {
        "initial_unique_games": initial_count,
        "final_total_records": len(games),
        "final_unique_games": unique_appids,
        "newly_added_games": newly_added_count,
        "duplicates_prevented": duplicates_prevented,
        "games_with_complete_metadata": complete_meta,
        "games_with_missing_metadata": len(games) - complete_meta,
        "missing_field_counts": dict(missing_fields),
        "games_with_structured_minimum_requirements": min_structured,
        "games_with_structured_recommended_requirements": rec_structured,
        "games_with_unknown_hardware_compatibility": hw_unknown,
        "free_to_play_games": free_count,
        "genre_distribution": dict(genre_dist.most_common()),
        "suspicious_records_count": len(suspicious_records),
        "suspicious_records_sample": suspicious_records[:20],
    }


def main():
    existing_db = load_json(DB_FILE)
    initial_count = len(existing_db)
    print(f"[Expand2500] Loaded existing database: {initial_count} games")

    cpu_lookup = _build_lookup(CPU_LUT)
    gpu_lookup = _build_lookup(GPU_LUT)

    existing_appids: set[int] = set()
    existing_titles: dict[str, list[dict[str, Any]]] = {}
    for g in existing_db:
        aid = g.get("appid")
        said = g.get("steam_appid")
        if isinstance(aid, int):
            existing_appids.add(aid)
        if isinstance(said, int):
            existing_appids.add(said)
        nt = normalize_title(g.get("name", ""))
        if nt:
            existing_titles.setdefault(nt, []).append({"appid": aid, "name": g.get("name")})

    # Resume from checkpoint if present
    added_games: list[dict[str, Any]] = []
    attempted_appids: set[int] = set()
    duplicates_prevented = 0
    suspicious_records: list[dict[str, Any]] = []

    if os.path.exists(CHECKPOINT_FILE):
        try:
            cp = load_json(CHECKPOINT_FILE)
            added_games = cp.get("added_games", [])
            attempted_appids = set(cp.get("attempted_appids", []))
            duplicates_prevented = int(cp.get("duplicates_prevented", 0))
            for g in added_games:
                existing_appids.add(g["appid"])
                nt = normalize_title(g.get("name", ""))
                if nt:
                    existing_titles.setdefault(nt, []).append({"appid": g["appid"], "name": g.get("name")})
            print(f"[Expand2500] Resumed checkpoint: {len(added_games)} new games, {len(attempted_appids)} attempted")
        except Exception as exc:
            print(f"[Expand2500] Failed to load checkpoint: {exc}")

    current_total = initial_count + len(added_games)
    if current_total >= TARGET_TOTAL_GAMES:
        print(f"[Expand2500] Target already reached ({current_total} >= {TARGET_TOTAL_GAMES}).")
    else:
        candidates = discover_candidate_appids(existing_appids | attempted_appids)
        print(f"[Expand2500] Discovered {len(candidates)} candidate App IDs")

        with httpx.Client(timeout=15.0) as client:
            for idx, cand_appid in enumerate(candidates, 1):
                if initial_count + len(added_games) >= TARGET_TOTAL_GAMES:
                    break
                if cand_appid in existing_appids or cand_appid in attempted_appids:
                    duplicates_prevented += 1
                    continue

                attempted_appids.add(cand_appid)
                status, app_data = fetch_steam_app(client, cand_appid)
                time.sleep(REQUEST_DELAY_SEC)

                if status != "ok" or not app_data:
                    continue

                resolved_appid = app_data.get("steam_appid", cand_appid)
                if not isinstance(resolved_appid, int) or resolved_appid <= 0:
                    continue
                if resolved_appid in existing_appids:
                    duplicates_prevented += 1
                    continue

                title = app_data.get("name", "").strip()
                if not title:
                    suspicious_records.append({"appid": resolved_appid, "reason": "missing_name"})
                    continue

                norm_t = normalize_title(title)
                if norm_t in existing_titles:
                    # Exact normalized title collision -> prevent duplicate unless distinct edition
                    existing_matches = existing_titles[norm_t]
                    if not any(is_distinct_edition(title, m["name"]) for m in existing_matches):
                        duplicates_prevented += 1
                        continue

                game = parse_game_from_steam(resolved_appid, app_data)
                game["appid"] = resolved_appid
                game = apply_tier_mapping(game, cpu_lookup, gpu_lookup)
                game["requirements_quality"] = {
                    "minimum": assess_req_quality(game.get("minimum")),
                    "recommended": assess_req_quality(game.get("recommended")),
                }

                # Sanity check: ensure no fabricated or invalid fields
                if not game.get("header_image"):
                    suspicious_records.append({"appid": resolved_appid, "name": title, "reason": "missing_header_image"})

                added_games.append(game)
                existing_appids.add(resolved_appid)
                existing_appids.add(cand_appid)
                existing_titles.setdefault(norm_t, []).append({"appid": resolved_appid, "name": title})

                if len(added_games) % 25 == 0:
                    total_now = initial_count + len(added_games)
                    print(f"[Expand2500] Progress: {total_now}/{TARGET_TOTAL_GAMES} (+{len(added_games)} new, {duplicates_prevented} dupes prevented)")

                if len(added_games) % 50 == 0:
                    save_json(
                        CHECKPOINT_FILE,
                        {
                            "added_games": added_games,
                            "attempted_appids": list(attempted_appids),
                            "duplicates_prevented": duplicates_prevented,
                        },
                    )

    # Final merge & deduplicate safeguard
    merged: list[dict[str, Any]] = []
    seen_final: set[int] = set()
    for g in existing_db + added_games:
        aid = g.get("appid")
        if isinstance(aid, int) and aid > 0 and aid not in seen_final:
            seen_final.add(aid)
            merged.append(g)

    save_json(DB_FILE, merged)
    print(f"[Expand2500] Saved {len(merged)} unique games to {DB_FILE}")

    report = build_validation_report(
        games=merged,
        initial_count=initial_count,
        newly_added_count=len(merged) - initial_count,
        duplicates_prevented=duplicates_prevented,
        suspicious_records=suspicious_records,
    )
    save_json(REPORT_FILE, report)
    print(f"[Expand2500] Validation report saved to {REPORT_FILE}")
    print(json.dumps({k: v for k, v in report.items() if k != "genre_distribution"}, indent=2))


if __name__ == "__main__":
    main()
