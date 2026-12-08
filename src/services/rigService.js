import { getCsrfToken } from "./libraryService.js";

export async function requestRigs(method = "GET", path = "", body) {
  const headers = {};
  if (method !== "GET") headers["X-CSRF-Token"] = getCsrfToken() || "";
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/rigs" + path, {
    method, headers, cache: "no-store", body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(Array.isArray(detail) ? detail.map(e => e.loc.at(-1) + " " + e.msg).join(". ")
      : detail || "Unable to load or save your rigs.");
  }
  return response.json();
}

export function rigKey(rig) {
  return rig ? rig.profile_id + "/" + rig.updated_at : "";
}

export function hardwareInputs(rig) {
  return { gpuModel: rig.gpu, cpuModel: rig.cpu, ramSize: rig.ram_gb, freeStorage: rig.free_storage_gb };
}
