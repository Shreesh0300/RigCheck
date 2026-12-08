"""Private hardware profiles. All selections and profiles change in one owner-scoped write."""
from datetime import datetime, timezone
from functools import lru_cache
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from auth import AuthenticatedUser, require_authenticated_user, require_csrf
from cpu.cpu_tier_engine import validateCpu
from db import get_database
from gpu.gpu_tier_engine import validateGpu

router = APIRouter(prefix="/api/rigs", tags=["My Rigs"])
writes = [Depends(require_csrf)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RigInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Text
    cpu: Text
    gpu: Text
    ram_gb: int = Field(gt=0, le=2**31 - 1)
    free_storage_gb: float = Field(ge=0, allow_inf_nan=False, le=2**53 - 1)


class RigEdit(RigInput):
    expected_updated_at: str | None = None


@lru_cache(maxsize=8192)
def lookup_model(component, name):
    validate = validateCpu if component == "cpu" else validateGpu
    result = validate(name.replace("®", "").replace("™", ""), exact_only=True)
    if result["matched_name"] and (result["benchmark_score"] or 0) > 0:
        return result


def profile_state(document):
    state = document.get("hardware_profiles") or {}
    profiles = state.get("profiles", [])
    ids = [p["profile_id"] for p in profiles]
    default = state.get("default_id")
    if default not in ids:
        default = ids[0] if ids else None
    active = state.get("active_id")
    return {"profiles": profiles, "default_id": default,
            "active_id": active if active in ids else default, "revision": state.get("revision", 0)}


def active_profile(state):
    return next((p for p in state["profiles"] if p["profile_id"] == state["active_id"]), None)


def profile_fields(body):
    fields = body.model_dump(include=set(RigInput.model_fields))
    fields["warnings"] = []
    for component in ("cpu", "gpu"):
        model = lookup_model(component, fields[component])
        fields[component + "_id"] = model["matched_name"] if model else None
        if not model:
            fields["warnings"].append(f"{component.upper()} model is unrecognized. Its compatibility is unknown.")
    return fields


async def read_state(user):
    doc = await get_database()["users"].find_one({"_id": user.id}, {"hardware_profiles": 1})
    if doc is None:
        raise HTTPException(404, "User not found")
    return profile_state(doc)


def find_profile(state, profile_id):
    for profile in state["profiles"]:
        if profile["profile_id"] == profile_id:
            return profile
    raise HTTPException(404, "Rig not found")


async def mutate(user, change):
    users = get_database()["users"]
    for _ in range(16):
        state = await read_state(user)
        previous = state["revision"]
        change(state)
        state = profile_state({"hardware_profiles": state})
        state["revision"] = previous + 1
        result = await users.update_one(
            {"_id": user.id, "hardware_profiles.revision": previous or {"$exists": False}},
            {"$set": {"hardware_profiles": state}},
        )
        if result.matched_count:
            return state
    raise HTTPException(409, "Your rigs changed concurrently. Please retry.")


@router.get("")
async def list_rigs(user: AuthenticatedUser = Depends(require_authenticated_user)):
    return await read_state(user)


@router.get("/{profile_id}")
async def get_rig(profile_id: str, user=Depends(require_authenticated_user)):
    state = await read_state(user)
    return {**find_profile(state, profile_id), "is_default": profile_id == state["default_id"],
            "is_active": profile_id == state["active_id"]}


@router.post("", status_code=201, dependencies=writes)
async def create_rig(body: RigInput, user=Depends(require_authenticated_user)):
    now = datetime.now(timezone.utc).isoformat()
    profile = dict(profile_fields(body), profile_id=uuid4().hex, created_at=now, updated_at=now)
    return await mutate(user, lambda state: state["profiles"].append(profile))


@router.put("/{profile_id}", dependencies=writes)
async def update_rig(profile_id: str, body: RigEdit, user=Depends(require_authenticated_user)):
    fields = profile_fields(body)

    def edit(state):
        profile = find_profile(state, profile_id)
        if body.expected_updated_at and body.expected_updated_at != profile["updated_at"]:
            raise HTTPException(409, "This rig has changed. Reopen the editor to use its latest specifications.")
        profile.update(fields, updated_at=datetime.now(timezone.utc).isoformat())

    return await mutate(user, edit)


@router.delete("/{profile_id}", dependencies=writes)
async def delete_rig(profile_id: str, user=Depends(require_authenticated_user)):
    return await mutate(user, lambda state: state["profiles"].remove(find_profile(state, profile_id)))


async def select_rig(user, profile_id, field):
    def select(state):
        find_profile(state, profile_id)
        state[field] = profile_id

    return await mutate(user, select)


@router.put("/{profile_id}/active", dependencies=writes)
async def set_active(profile_id: str, user=Depends(require_authenticated_user)):
    return await select_rig(user, profile_id, "active_id")


@router.put("/{profile_id}/default", dependencies=writes)
async def set_default(profile_id: str, user=Depends(require_authenticated_user)):
    return await select_rig(user, profile_id, "default_id")
