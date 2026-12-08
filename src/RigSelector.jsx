import React from "react";
import { useRigs } from "./context/RigContext.jsx";

export function RigError() {
  const { error, reload } = useRigs();
  return error && <p role="alert" className="my-2 text-sm text-rose-300">{error}{" "}
    <button type="button" className="underline" onClick={reload}>Reload rigs</button>
  </p>;
}

export default function RigSelector() {
  const { profiles, active_id, change, busy } = useRigs();
  if (!profiles.length) return null;
  return <label className="flex min-w-0 flex-wrap items-center gap-2 text-xs font-bold text-cyan-300">
    Active rig
    <select value={active_id} disabled={busy}
      className="max-w-full min-w-0 rounded-lg border border-cyan-400/30 bg-slate-950 px-3 py-2 text-slate-100"
      onChange={e => change("PUT", "/" + e.target.value + "/active")}>
      {profiles.map(rig => <option key={rig.profile_id} value={rig.profile_id}>{rig.name}</option>)}
    </select>
  </label>;
}
