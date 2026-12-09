"""Adaptive FYP Feedback Engine for RigCheck (Day 26 — Feature 3).

Learns from actual user interactions (game opened, recommendation clicked,
wishlist added, already played, not interested/dismissed) while:
- Preventing repeated clicks from artificially inflating scores (cooldown + cap)
- Keeping Already Played neutral (never penalizing genres/preferences)
- Distinguishing explicit negative feedback (dismissed/not_interested) from passive skips
- Persisting per-user feedback events and learned profiles in MongoDB
- Providing bounded adaptive scoring that respects hardware compatibility
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Optional

from bson import ObjectId
from pymongo import ReturnDocument

from auth import AuthenticatedUser
from db import (
    get_database,
    get_feedback_events_collection,
    get_feedback_profiles_collection,
)
from model.concept_engine import extract_game_concepts
from model.steam_database import get_game_by_appid


FEEDBACK_WEIGHTS: dict[str, float] = {
    "wishlist_added": 5.0,
    "favourite_added": 5.0,
    "game_opened": 2.0,
    "repeated_engagement": 1.0,
    "recommendation_clicked": 1.5,
    "already_played": 0.0,
    "not_interested": -5.0,
    "dismissed": -5.0,
    "undo_dismiss": 0.0,
}

ALLOWED_FEEDBACK_EVENTS = frozenset(FEEDBACK_WEIGHTS.keys())
REPEAT_COOLDOWN_SECONDS = 3600  # 1 hour between meaningful repeat-open bonuses
MAX_OPEN_SCORE_PER_GAME = 3.0   # +2.0 first open + at most +1.0 repeat engagement

TRACKED_CATEGORIES = {
    "single-player": "Single-player",
    "multi-player": "Multiplayer",
    "online pvp": "Multiplayer",
    "lan pvp": "Multiplayer",
    "co-op": "Co-op",
    "online co-op": "Co-op",
    "lan co-op": "Co-op",
}


def _extract_categories(game: dict[str, Any]) -> list[str]:
    """Extract normalized gameplay mode categories (Single-player, Multiplayer, Co-op)."""
    cats = game.get("categories") or []
    found: list[str] = []
    seen: set[str] = set()
    for c in cats:
        desc = c.get("description", "") if isinstance(c, dict) else str(c or "")
        key = desc.strip().lower()
        if key in TRACKED_CATEGORIES and key not in seen:
            seen.add(key)
            found.append(key)
    return found


def _extract_concepts(game: dict[str, Any]) -> list[str]:
    genres_list = game.get("genres") or []
    genres_str = ", ".join(genres_list) if isinstance(genres_list, list) else str(genres_list or "")
    cats = game.get("categories") or []
    cat_items = [
        c.get("description", "") if isinstance(c, dict) else str(c or "")
        for c in cats
    ]
    return extract_game_concepts({
        "Genres": genres_str,
        "Categories": ", ".join(cat_items),
        "Title": game.get("name", ""),
        "Description": game.get("short_description", ""),
        "Tags": "",
    })


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def _default_profile(user_id: ObjectId) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "genre_weights": {},
        "concept_weights": {},
        "category_weights": {},
        "developer_weights": {},
        "dismissed_appids": [],
        "opened_appids": {},
        "clicked_appids": [],
        "wishlisted_appids": [],
        "recent_recommended_appids": [],
        "total_positive_events": 0,
        "total_negative_events": 0,
        "updated_at": None,
    }


async def get_feedback_profile(user: AuthenticatedUser) -> dict[str, Any]:
    """Fetch the authenticated user's learned feedback profile, or empty default."""
    if not isinstance(user, AuthenticatedUser) or not isinstance(user.id, ObjectId):
        raise TypeError("Expected an AuthenticatedUser instance")
    try:
        col = await get_feedback_profiles_collection()
        doc = await col.find_one({"user_id": user.id})
        if not doc:
            return _default_profile(user.id)
        return doc
    except Exception:
        # Graceful degradation if feedback store is unavailable
        return _default_profile(user.id)


async def record_feedback_event(
    user: AuthenticatedUser,
    appid: int,
    event_type: str,
    source: str = "fyp",
) -> dict[str, Any]:
    """Record a user interaction and update their learned preference profile.

    Handles deduplication and anti-inflation for repeated clicks/opens.
    """
    if not isinstance(user, AuthenticatedUser) or not isinstance(user.id, ObjectId):
        raise TypeError("Expected a session-authenticated user")

    if not isinstance(appid, int) or appid <= 0:
        raise ValueError("Invalid Steam App ID")

    game = get_game_by_appid(appid)
    if game is None:
        raise ValueError("Game not found in catalog")

    ev = (event_type or "").strip().lower()
    if ev not in ALLOWED_FEEDBACK_EVENTS:
        raise ValueError(f"Invalid feedback event_type: {event_type}")

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()

    profiles_col = await get_feedback_profiles_collection()
    events_col = await get_feedback_events_collection()

    profile = await profiles_col.find_one({"user_id": user.id})
    if not profile:
        profile = _default_profile(user.id)

    genre_weights: dict[str, float] = dict(profile.get("genre_weights") or {})
    concept_weights: dict[str, float] = dict(profile.get("concept_weights") or {})
    category_weights: dict[str, float] = dict(profile.get("category_weights") or {})
    developer_weights: dict[str, float] = dict(profile.get("developer_weights") or {})

    dismissed_appids: list[int] = list(profile.get("dismissed_appids") or [])
    opened_appids: dict[str, Any] = dict(profile.get("opened_appids") or {})
    clicked_appids: list[int] = list(profile.get("clicked_appids") or [])
    wishlisted_appids: list[int] = list(profile.get("wishlisted_appids") or [])

    pos_count = int(profile.get("total_positive_events") or 0)
    neg_count = int(profile.get("total_negative_events") or 0)

    deduplicated = False
    applied_weight = 0.0
    effective_event = ev

    if ev == "game_opened":
        key = str(appid)
        prev = opened_appids.get(key)
        if not prev:
            applied_weight = FEEDBACK_WEIGHTS["game_opened"]  # +2.0
            opened_appids[key] = {"count": 1, "last_at": now_iso, "score_applied": applied_weight}
        else:
            prev_score = float(prev.get("score_applied", 2.0))
            last_at_str = prev.get("last_at")
            elapsed = REPEAT_COOLDOWN_SECONDS + 1
            if last_at_str:
                try:
                    last_dt = datetime.fromisoformat(last_at_str)
                    elapsed = (now - last_dt).total_seconds()
                except Exception:
                    elapsed = 0
            if elapsed >= REPEAT_COOLDOWN_SECONDS and prev_score < MAX_OPEN_SCORE_PER_GAME:
                applied_weight = FEEDBACK_WEIGHTS["repeated_engagement"]  # +1.0
                effective_event = "repeated_engagement"
                opened_appids[key] = {
                    "count": int(prev.get("count", 1)) + 1,
                    "last_at": now_iso,
                    "score_applied": prev_score + applied_weight,
                }
            else:
                deduplicated = True
                applied_weight = 0.0
                opened_appids[key] = {
                    "count": int(prev.get("count", 1)) + 1,
                    "last_at": prev.get("last_at", now_iso),
                    "score_applied": prev_score,
                }

    elif ev == "recommendation_clicked":
        if appid in clicked_appids:
            deduplicated = True
            applied_weight = 0.0
        else:
            applied_weight = FEEDBACK_WEIGHTS["recommendation_clicked"]
            clicked_appids.append(appid)
            if len(clicked_appids) > 500:
                clicked_appids = clicked_appids[-500:]

    elif ev in ("wishlist_added", "favourite_added"):
        if appid in wishlisted_appids and ev == "wishlist_added":
            deduplicated = True
            applied_weight = 0.0
        else:
            applied_weight = FEEDBACK_WEIGHTS[ev]
            if appid not in wishlisted_appids:
                wishlisted_appids.append(appid)

    elif ev == "already_played":
        # Neutral: exclude from main FYP without penalizing genres/concepts
        applied_weight = 0.0

    elif ev in ("not_interested", "dismissed"):
        if appid in dismissed_appids:
            deduplicated = True
            applied_weight = 0.0
        else:
            dismissed_appids.append(appid)
            applied_weight = FEEDBACK_WEIGHTS[ev]  # -5.0

    elif ev == "undo_dismiss":
        if appid in dismissed_appids:
            dismissed_appids = [aid for aid in dismissed_appids if aid != appid]
        else:
            deduplicated = True
        applied_weight = 0.0

    # Update learned metadata weights when applied_weight != 0
    if applied_weight != 0.0:
        # Scale negative metadata impact conservatively so one dismissal doesn't wipe out an entire genre
        meta_scale = 0.3 if applied_weight < 0 else 1.0
        w = applied_weight * meta_scale

        for g in game.get("genres") or []:
            gk = str(g).strip().lower()
            if gk:
                genre_weights[gk] = round(_clamp(genre_weights.get(gk, 0.0) + w * 0.6, -15.0, 25.0), 3)

        for c in _extract_concepts(game):
            ck = str(c).strip().lower()
            if ck:
                concept_weights[ck] = round(_clamp(concept_weights.get(ck, 0.0) + w * 0.5, -15.0, 25.0), 3)

        for cat in _extract_categories(game):
            category_weights[cat] = round(_clamp(category_weights.get(cat, 0.0) + w * 0.4, -10.0, 15.0), 3)

        for dev in game.get("developers") or []:
            dk = str(dev).strip().lower()
            if dk:
                developer_weights[dk] = round(_clamp(developer_weights.get(dk, 0.0) + w * 0.25, -8.0, 12.0), 3)

        if applied_weight > 0:
            pos_count += 1
        else:
            neg_count += 1

    # Persist event log (skip storing noisy duplicate clicks/opens beyond first)
    if not deduplicated:
        await events_col.insert_one({
            "user_id": user.id,
            "appid": appid,
            "event_type": effective_event,
            "source": (source or "fyp")[:50],
            "weight": applied_weight,
            "timestamp": now,
        })

    updated_profile = await profiles_col.find_one_and_update(
        {"user_id": user.id},
        {
            "$set": {
                "genre_weights": genre_weights,
                "concept_weights": concept_weights,
                "category_weights": category_weights,
                "developer_weights": developer_weights,
                "dismissed_appids": dismissed_appids,
                "opened_appids": opened_appids,
                "clicked_appids": clicked_appids,
                "wishlisted_appids": wishlisted_appids,
                "total_positive_events": pos_count,
                "total_negative_events": neg_count,
                "updated_at": now_iso,
            },
            "$setOnInsert": {"recent_recommended_appids": []},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    # Bump feed_revision for meaningful preference changes
    if not deduplicated and ev in ("not_interested", "dismissed", "undo_dismiss", "wishlist_added", "favourite_added", "game_opened"):
        try:
            await get_database()["users"].update_one({"_id": user.id}, {"$inc": {"feed_revision": 1}})
        except Exception:
            pass

    return {
        "success": True,
        "appid": appid,
        "event_type": effective_event,
        "weight_applied": applied_weight,
        "deduplicated": deduplicated,
        "profile_summary": summarize_profile(updated_profile),
    }


def summarize_profile(profile: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Return a clean, user-safe summary of learned preferences."""
    if not profile:
        return {
            "top_genres": [],
            "top_categories": [],
            "dismissed_count": 0,
            "total_positive_events": 0,
            "total_negative_events": 0,
        }
    gw = profile.get("genre_weights") or {}
    cw = profile.get("category_weights") or {}
    top_genres = [
        {"genre": k.title(), "weight": round(v, 2)}
        for k, v in sorted(gw.items(), key=lambda x: x[1], reverse=True)
        if v > 0
    ][:5]
    top_cats = [
        {"category": TRACKED_CATEGORIES.get(k, k.title()), "weight": round(v, 2)}
        for k, v in sorted(cw.items(), key=lambda x: x[1], reverse=True)
        if v > 0
    ][:3]
    return {
        "top_genres": top_genres,
        "top_categories": top_cats,
        "dismissed_count": len(profile.get("dismissed_appids") or []),
        "total_positive_events": int(profile.get("total_positive_events") or 0),
        "total_negative_events": int(profile.get("total_negative_events") or 0),
    }


def score_candidate_with_feedback(
    game: dict[str, Any],
    profile: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Compute bounded adaptive feedback score and grounded explanation cues."""
    if not profile:
        return {"adaptive_score": 0.0, "top_genre": None, "top_category": None}

    gw = profile.get("genre_weights") or {}
    cw = profile.get("concept_weights") or {}
    catw = profile.get("category_weights") or {}
    dw = profile.get("developer_weights") or {}

    if not (gw or cw or catw or dw):
        return {"adaptive_score": 0.0, "top_genre": None, "top_category": None}

    genre_sum = 0.0
    best_genre = None
    best_genre_w = 0.0
    for g in game.get("genres") or []:
        gk = str(g).strip().lower()
        val = float(gw.get(gk, 0.0))
        genre_sum += val
        if val > best_genre_w:
            best_genre_w = val
            best_genre = g

    concept_sum = sum(float(cw.get(c.lower(), 0.0)) for c in _extract_concepts(game))

    cat_sum = 0.0
    best_cat = None
    best_cat_w = 0.0
    for cat in _extract_categories(game):
        val = float(catw.get(cat, 0.0))
        cat_sum += val
        if val > best_cat_w:
            best_cat_w = val
            best_cat = TRACKED_CATEGORIES.get(cat, cat.title())

    dev_sum = sum(float(dw.get(str(d).strip().lower(), 0.0)) for d in (game.get("developers") or []))

    raw = (genre_sum * 0.35) + (concept_sum * 0.25) + (cat_sum * 0.25) + (dev_sum * 0.2)
    # Bounded via tanh so adaptive feedback refines ranking without overriding hardware or core P1-P9
    bounded = 5.0 * math.tanh(raw / 6.0)

    return {
        "adaptive_score": round(bounded, 4),
        "top_genre": best_genre if best_genre_w >= 1.2 else None,
        "top_category": best_cat if best_cat_w >= 0.8 else None,
    }


async def record_feed_impressions(user: AuthenticatedUser, appids: list[int]) -> None:
    """Persist recently shown FYP App IDs so refresh can rotate recommendations."""
    if not appids or not isinstance(user, AuthenticatedUser) or not isinstance(user.id, ObjectId):
        return
    try:
        col = await get_feedback_profiles_collection()
        await col.update_one(
            {"user_id": user.id},
            {
                "$set": {"recent_recommended_appids": [int(a) for a in appids[:30]]},
                "$setOnInsert": {
                    "genre_weights": {},
                    "concept_weights": {},
                    "category_weights": {},
                    "developer_weights": {},
                    "dismissed_appids": [],
                    "opened_appids": {},
                    "clicked_appids": [],
                    "wishlisted_appids": [],
                    "total_positive_events": 0,
                    "total_negative_events": 0,
                },
            },
            upsert=True,
        )
    except Exception:
        pass
