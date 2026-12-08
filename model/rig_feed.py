"""Evidence-aware presentation of the existing component checks for personalized discovery."""
import json
import re
from functools import lru_cache

from hardware_profiles import lookup_model
from model.compatibility_engine import compute_compatibility, evaluate_benchmark, evaluate_ram, evaluate_storage, measured_tier_score
from model.steam_database import get_game_by_appid

HARDWARE_WEIGHT = 0.25
LABELS = {"comfortable": "Runs Comfortably", "playable": "Playable with Compromises",
          "below": "Below Requirements", "unknown": "Compatibility Unknown"}


def requirement_key(game, level):
    block = game.get(level) or {}
    return json.dumps({k: block[k] for k in ("cpu", "gpu", "cpu_raw", "gpu_raw", "cpu_tiers", "gpu_tiers",
                                            "ram_raw", "storage_raw", "storage_gb", "ram_gb") if block.get(k)},
                      sort_keys=True)


def capacity(block, component):
    raw = block.get(component + "_raw")
    if raw:
        if re.search(r"\d\s*[-–/]\s*\d", raw):
            return None
        matches = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(GB|MB|TB)\b", raw, re.I)
        if len(matches) == 1:
            value, unit = matches[0]
            return float(value) * {"gb": 1, "mb": 1/1024, "tb": 1024}[unit.lower()] or None
        return None
    value = block.get(component + "_gb")
    return value if isinstance(value, (int, float)) and value > 0 else None


def threshold(block, component):
    names = block.get(component) or re.split(r"\s+(?:or)\s+|[,;/|]", block.get(component + "_raw") or "", flags=re.I)
    tiers = block.get(component + "_tiers", [])
    mapped = {entry.get("name"): entry.get("tier") for entry in tiers}
    if not any(names) and tiers:
        names = [entry.get("name") or "" for entry in tiers]
    models = []
    unresolved = False
    for index, name in enumerate(names):
        name = name.strip()
        model = lookup_model(component, name) if name else None
        tier = mapped.get(name)
        if not name and index < len(tiers):
            tier = tiers[index].get("tier")
        if not model and tier:
            score = measured_tier_score(component, tier)
            if score:
                model = {"benchmark_score": score, "tier": tier}
        if model:
            models.append(model)
        else:
            unresolved = True
    if not models:
        return None, True, None
    lowest = min(models, key=lambda m: m["benchmark_score"])
    return lowest["benchmark_score"], unresolved, lowest["tier"]


@lru_cache(maxsize=4096)
def requirements(key):
    block = json.loads(key)
    return (threshold(block, "cpu"), threshold(block, "gpu"), capacity(block, "ram"), capacity(block, "storage"))


@lru_cache(maxsize=8192)
def assess(cpu, gpu, ram, storage, minimum, recommended):
    low, high = requirements(minimum), requirements(recommended)
    checks = {}
    recommended_met = True
    for i, (component, name) in enumerate((("cpu", cpu), ("gpu", gpu))):
        model = lookup_model(component, name)
        score, incomplete, _ = low[i]
        rec_score = high[i][0]
        if score and model:
            check = evaluate_benchmark(model["benchmark_score"], score, max(score, rec_score or score))
            if check["status"] != "BELOW_MINIMUM" or not incomplete:
                checks[component] = check
        recommended_met &= bool(rec_score and model and model["benchmark_score"] >= rec_score)
    for i, (component, available, evaluate) in enumerate((("ram", ram, evaluate_ram), ("storage", storage, evaluate_storage)), 2):
        if low[i]:
            checks[component] = evaluate(available, low[i])
        recommended_met &= bool(high[i] and available >= high[i])
    failures = [k.upper() for k, v in checks.items() if v["status"] in ("FAIL", "BELOW_MINIMUM")]
    if failures:
        state, reason = "below", "Below the known minimum for " + ", ".join(failures) + "."
    elif len(checks) < 4:
        state, reason = "unknown", "Insufficient benchmark or requirement data to verify this match."
    elif recommended_met:
        state, reason = "comfortable", "Meets the known recommended CPU, GPU, memory and storage requirements."
    else:
        state, reason = "playable", "Meets the known minimum. Recommended settings are unconfirmed."
    result = {"state": state, "label": LABELS[state], "reason": reason,
              "low_demand": all(t[2] in ("C", "D") for t in low[:2]) and bool(low[2] and low[2] <= 8)}
    if recommended_met and state == "comfortable":
        estimate = compute_compatibility(checks["gpu"], checks["cpu"], checks["ram"], checks["storage"])
        result.update(estimated_fps=estimate["estimated_fps"], expected_settings=estimate["expected_settings"])
    return result


def compatibility(rig, game):
    return dict(assess(rig["cpu"], rig["gpu"], rig["ram_gb"], rig["free_storage_gb"],
                       requirement_key(game, "minimum"), requirement_key(game, "recommended")))


def rank_candidates(items, rig, limit):
    pool = items[:max(120, limit * 5)]
    if not pool:
        return pool
    floor, ceiling = pool[-1]["raw_score"], pool[0]["raw_score"]
    weight = {"comfortable": 1, "playable": 0.5, "unknown": 0, "below": -1}
    for item in pool:
        fit = compatibility(rig, get_game_by_appid(item["appid"]))
        item["rig_fit"] = fit
        item["rig_key"] = rig["profile_id"] + "/" + rig["updated_at"]
        item["explanation"] += ". " + fit["reason"]
        interest = (item["raw_score"] - floor) / max(ceiling - floor, 1)
        item["hardware_score"] = (1 - HARDWARE_WEIGHT) * interest + HARDWARE_WEIGHT * weight[fit["state"]]
    return sorted(pool, key=lambda item: item["hardware_score"], reverse=True)


def sections(pool, selected, cold):
    used = {g["appid"] for g in selected}
    result = []
    def add(title, predicate):
        picks = [g for g in pool if g["appid"] not in used and predicate(g)][:6]
        if len(picks) < 2:
            return
        used.update(g["appid"] for g in picks)
        result.append({"title": title, "games": [{k: v for k, v in g.items() if k not in ("raw_score", "hardware_score")} for g in picks]})

    def relevant(g):
        return g["raw_score"] > 0 and not g["explanation"].startswith("Recommended for you.")
    add("Perfect For Your Rig", lambda g: relevant(g) and g["rig_fit"]["state"] == "comfortable")
    add("Because You Loved…", lambda g: g["explanation"].startswith(("Similar to ", "Because you enjoyed ")))
    add("Low-End Friendly", lambda g: relevant(g) and g["rig_fit"]["low_demand"] and g["rig_fit"]["state"] in ("comfortable", "playable"))
    add("Discover More Games You Can Run", lambda g: relevant(g) and g["rig_fit"]["state"] in ("comfortable", "playable"))
    if not cold:
        add("Games Worth Upgrading For", lambda g: relevant(g) and g["rig_fit"]["state"] == "below")
    return result
