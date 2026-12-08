import React, { useState } from "react";
import { ArrowLeft, Monitor, Plus } from "lucide-react";
import { useRigs } from "./context/RigContext.jsx";
import RigSelector, { RigError } from "./RigSelector.jsx";

const button = "rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-bold text-slate-200 hover:border-cyan-400 focus-visible:outline-cyan-400 disabled:opacity-50";
const primary = "rounded-xl bg-cyan-400 px-4 py-2 text-sm font-bold text-slate-950 hover:bg-cyan-300 disabled:opacity-50";
const panel = "rounded-2xl border border-slate-700/70 bg-slate-950/90 p-5 sm:p-6";
const fields = [
  ["name", "Rig name", "Gaming Laptop"], ["cpu", "CPU model", "Ryzen 5 5600H"],
  ["gpu", "GPU model", "RTX 3050 Laptop GPU"], ["ram_gb", "Installed RAM (GB)", "16"],
  ["free_storage_gb", "Available storage (GB)", "150"],
];

function RigEditor({ original, onClose }) {
  const { change, busy } = useRigs();
  const [form, setForm] = useState(() => Object.fromEntries(fields.map(([k]) => [k, original[k] ?? ""])));
  async function save(e) {
    e.preventDefault();
    const body = { ...form, ram_gb: Number(form.ram_gb), free_storage_gb: Number(form.free_storage_gb) };
    if (original.profile_id) body.expected_updated_at = original.updated_at;
    if (await change(original.profile_id ? "PUT" : "POST", original.profile_id ? "/" + original.profile_id : "", body)) onClose();
  }
  return <form onSubmit={save} className={panel + " mb-5 space-y-4"}>
    <h2 className="text-lg font-bold">{original.profile_id ? "Edit rig" : "Add a rig"}</h2>
    <div className="grid gap-4 sm:grid-cols-2">
      {fields.map(([k, label, example]) => {
        const numeric = k.endsWith("_gb");
        return <label key={k} className="space-y-1 text-sm text-slate-300"><span>{label}</span>
          <input required autoFocus={k === "name"} type={numeric ? "number" : "text"}
            min={k === "ram_gb" ? 1 : numeric ? 0 : undefined} step={k === "free_storage_gb" ? "any" : undefined}
            maxLength={numeric ? undefined : 120} value={form[k]} placeholder={example}
            onChange={e => setForm({ ...form, [k]: e.target.value })}
            className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-white focus:border-cyan-400" />
        </label>;
      })}
    </div>
    <div className="flex gap-2"><button disabled={busy} className={primary}>Save rig</button>
      <button disabled={busy} type="button" className={button} onClick={onClose}>Cancel</button></div>
  </form>;
}

export default function MyRigsPage({ onBack, isLoggedIn, onSignIn }) {
  const { profiles, active_id, default_id, loading, error, change, busy } = useRigs();
  const [editor, setEditor] = useState(null);
  const [deleting, setDeleting] = useState(null);
  return <div className="relative mx-auto min-h-screen max-w-5xl px-4 pb-20 pt-28 sm:px-8">
    <button className={button} onClick={onBack}><ArrowLeft className="mr-1 inline h-4 w-4" /> Home</button>
    <header className="my-7 flex flex-wrap items-center justify-between gap-3">
      <h1 className="flex items-center gap-3 text-3xl font-black"><Monitor className="text-cyan-400" /> My Rigs</h1>
      <RigSelector />
      {profiles.length > 0 && <button className={primary} onClick={() => setEditor({})}><Plus className="inline h-4 w-4" /> Add rig</button>}
    </header>
    <RigError />
    {editor && <RigEditor key={editor.profile_id || "new"} original={editor} onClose={() => setEditor(null)} />}
    {!isLoggedIn ? <button className={primary} onClick={onSignIn}>Sign in to manage rigs</button>
      : loading ? <p role="status">Loading your rigs…</p>
      : !profiles.length && !editor && !error && <div className={panel + " space-y-4"}>
        <p>Save your gaming setup to discover games your PC can actually run.</p>
        <button className={primary} onClick={() => setEditor({})}>Add Your First Rig</button>
      </div>}
    <div className="grid gap-4 md:grid-cols-2">{profiles.map(rig => {
      const id = rig.profile_id;
      return <article key={id} className={panel + " min-w-0 space-y-4"}>
        <div className="flex flex-wrap items-center gap-2"><h2 className="break-all text-lg font-black">{rig.name}</h2>
          {id === active_id && <span className="rounded-full bg-cyan-950 px-2 py-1 text-xs text-cyan-300">Active</span>}
          {id === default_id && <span className="rounded-full bg-violet-950 px-2 py-1 text-xs text-violet-300">Default</span>}
        </div>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
          {fields.slice(1).map(([k, label]) => <React.Fragment key={k}><dt className="text-slate-400">{label}</dt><dd className="break-words">{rig[k]}</dd></React.Fragment>)}
        </dl>
        {rig.warnings.map(w => <p key={w} className="text-xs text-amber-300">{w}</p>)}
        <div className="flex flex-wrap gap-2">
          {active_id !== id && <button disabled={busy} className={button} onClick={() => change("PUT", "/" + id + "/active")}>Use this rig</button>}
          {default_id !== id && <button disabled={busy} className={button} onClick={() => change("PUT", "/" + id + "/default")}>Set as default</button>}
          <button className={button} onClick={() => { setDeleting(null); setEditor(rig); }}>Edit</button>
          <button className={button} onClick={() => setDeleting(id)}>Delete</button>
        </div>
        {deleting === id && <div className="space-y-2" role="group" aria-label="Confirm deletion">
          <p className="text-sm">Delete {rig.name}?</p>
          <button disabled={busy} className={button + " mr-2 text-rose-300"} onClick={async () => {
            if (await change("DELETE", "/" + id)) { setDeleting(null); if (editor?.profile_id === id) setEditor(null); }
          }}>Confirm delete</button><button className={button} onClick={() => setDeleting(null)}>Keep rig</button>
        </div>}
      </article>;
    })}</div>
  </div>;
}
