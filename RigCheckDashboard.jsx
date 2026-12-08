import React, { useState, useCallback, useEffect } from "react";
import { useRigs } from "./src/context/RigContext.jsx";
import RigSelector, { RigError } from "./src/RigSelector.jsx";
import { hardwareInputs, rigKey } from "./src/services/rigService.js";
import {
  Cpu,
  Gamepad2,
  Gauge,
  Loader2,
  Monitor,
  Search,
  Sparkles,
  Zap,
  Check,
  ChevronDown,
  AlertTriangle,
  Frown,
  ExternalLink,
  HardDrive,
  Heart,
  Bookmark,
  CheckCircle2,
} from "lucide-react";
import { useLibrary } from "./src/context/LibraryContext.jsx";

/* ─── Helpers ──────────────────────────────────────────────────────── */

function getComponentStatusLabel(component, data) {
  if (!data) return "N/A";
  if (component === "gpu" || component === "cpu") {
    if (data.status === "BELOW_RECOMMENDED") return "Below Recommended";
    if (data.status === "BELOW_MINIMUM") return "Below Minimum";
    return "Excellent";
  }
  if (component === "ram") {
    if (data.status === "FAIL") {
      return data.label ? data.label.replace("❌ ", "").trim() : "Need More RAM";
    }
    return "Enough";
  }
  if (component === "storage") {
    if (data.status === "FAIL") {
      if (data.detail) {
        let msg = data.detail.replace("❌ ", "").trim();
        return msg.replace(/\b[a-z]/g, (char) => char.toUpperCase());
      }
      return "Need More Free Storage";
    }
    return "Enough";
  }
  return "PASS";
}

function getComponentStatusColor(component, data) {
  if (!data) return "text-slate-400";
  if (data.status === "PASS") return "text-emerald-400";
  if (data.status === "BELOW_RECOMMENDED") return "text-amber-400";
  if (data.status === "BELOW_MINIMUM") return "text-rose-500";
  if (data.status === "FAIL") return "text-rose-500";
  return "text-slate-400";
}

/**
 * Returns true only when ALL four compatibility categories are passing (no red status).
 * Red statuses: BELOW_MINIMUM (GPU/CPU) and FAIL (RAM/Storage).
 * BELOW_RECOMMENDED (amber) is a warning but not a blocker for hardware advice.
 * Hardware Advice is only meaningful when the rig can fully run the game.
 */
function allComponentsPass(compat) {
  if (!compat) return false;
  const isRed = (data) => data && (data.status === "BELOW_MINIMUM" || data.status === "FAIL");
  return !isRed(compat.gpu) && !isRed(compat.cpu) && !isRed(compat.ram) && !isRed(compat.storage);
}

/* ─── Constants ────────────────────────────────────────────────────── */

/** Map the select value to the integer the backend expects. */
const GPU_TIER_MAP = {
  "tier-1": 1,
  "tier-2": 2,
  "tier-3": 3,
  "tier-4": 4,
  "tier-5": 5,
};

/**
 * Build a Steam CDN header image URL from an appid.
 * Used as a fallback when the API response has no header_image.
 */
function getSteamHeaderImage(appid) {
  if (appid && Number(appid) > 0) {
    return `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${appid}/header.jpg`;
  }
  return "";
}


/** Parse the hardware_advice string from the backend into a tier label + description. */
function parseHardwareAdvice(raw) {
  if (!raw) return { tier: "N/A", detail: "No hardware advice available." };
  // The backend returns e.g. "ULTRA: You can max out every setting. Enjoy the eye-candy!"
  const match = raw.match(/^([A-Z/]+):\s*(.+)$/);
  if (match) return { tier: match[1].trim(), detail: match[2].trim() };
  return { tier: "", detail: raw };
}

/** Format a number with Indian-locale commas, e.g. 4000 → "4,000" */
function fmt(n) {
  return n.toLocaleString("en-IN");
}

/**
 * Format a game's actual price_inr from the backend response.
 * Never falls back to user budget — only uses the game's own price.
 */
function formatGamePrice(priceInr) {
  if (priceInr === null || priceInr === undefined || Number.isNaN(Number(priceInr))) return "Price Unavailable";
  if (priceInr === 0) return "FREE";
  return `\u20B9${fmt(priceInr)}`;
}

/* ─── Sub-Components ───────────────────────────────────────────────── */

const emptyInputs = {
  vibeQuery: "",
  maxBudget: "",
  gpuModel: "",
  ramSize: "",
  cpuModel: "",
  freeStorage: "",
};

function MatchRing({ value = 0 }) {
  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (value / 100) * circumference;

  return (
    <div className="relative grid h-24 w-24 shrink-0 place-items-center rounded-full bg-slate-950/60 shadow-[0_0_35px_rgba(34,211,238,0.3)]">
      <svg className="absolute inset-0 h-full w-full -rotate-90" viewBox="0 0 96 96">
        <circle cx="48" cy="48" r={radius} fill="none" stroke="rgba(30,41,59,0.95)" strokeWidth="7" />
        <circle
          cx="48"
          cy="48"
          r={radius}
          fill="none"
          stroke="url(#matchGrad)"
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          className="transition-all duration-700 ease-out"
        />
        <defs>
          <linearGradient id="matchGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#8b5cf6" />
            <stop offset="50%" stopColor="#38bdf8" />
            <stop offset="100%" stopColor="#22d3ee" />
          </linearGradient>
        </defs>
      </svg>
      <div className="text-center leading-none">
        <div className="text-2xl font-black text-cyan-100">{value}%</div>
        <div className="mt-0.5 text-[10px] font-bold uppercase tracking-widest text-cyan-400">Match</div>
      </div>
    </div>
  );
}

function Pill({ children }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-cyan-400/15 bg-slate-800/60 px-2.5 py-1 text-[11px] font-semibold text-slate-300">
      <Check className="h-3 w-3 text-emerald-400" />
      {children}
    </span>
  );
}

/** Inline SVG Steam logo – avoids an external dependency. */
function SteamLogo({ className = "h-4 w-4" }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 2a10 10 0 0 0-9.96 9.04l5.35 2.21a2.83 2.83 0 0 1 1.6-.49c.06 0 .11 0 .17.01l2.4-3.47v-.05a3.77 3.77 0 1 1 3.77 3.77h-.09l-3.41 2.44c0 .08.01.16.01.24a2.84 2.84 0 0 1-5.66.29L2.1 14.46A10 10 0 1 0 12 2zm-5.84 14.3l-1.71-.71a2.13 2.13 0 0 0 3.87.84 2.13 2.13 0 0 0-1.03-2.83l1.77.73a1.57 1.57 0 1 1-2.9 1.97zm9.6-5.05a2.52 2.52 0 1 0-2.52-2.52 2.52 2.52 0 0 0 2.52 2.52z" />
    </svg>
  );
}

/** "View on Steam" / "Get the Game" button for the hero card. */
function StoreButton({ url }) {
  if (!url) return null;
  const isSteam = url.includes("store.steampowered.com");
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="mt-4 inline-flex items-center gap-2 rounded-lg border border-[#66c0f4]/30 bg-gradient-to-r from-[#1b2838] to-[#2a475e] px-4 py-2.5 text-xs font-bold uppercase tracking-wide text-white shadow-lg shadow-[#1b2838]/40 transition-all duration-200 hover:-translate-y-0.5 hover:border-[#66c0f4]/60 hover:shadow-[0_8px_24px_rgba(102,192,244,0.25)]"
    >
      <SteamLogo className="h-4 w-4" />
      {isSteam ? "View on Steam" : "Get the Game"}
      <ExternalLink className="h-3 w-3 opacity-50" />
    </a>
  );
}

/** Smaller Steam link for alternative game cards. */
function AltStoreLink({ url }) {
  if (!url) return null;
  const isSteam = url.includes("store.steampowered.com");
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1.5 rounded-full border border-[#66c0f4]/20 bg-[#1b2838]/60 px-2.5 py-1 text-[10px] font-semibold text-[#66c0f4] transition hover:border-[#66c0f4]/50 hover:bg-[#2a475e]/80"
    >
      <SteamLogo className="h-3 w-3" />
      {isSteam ? "Steam" : "Store"}
    </a>
  );
}

/** Shown when there are no results yet (initial state). */
function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700/60 bg-slate-950/40 px-8 py-20 text-center">
      <div className="mb-4 grid h-14 w-14 place-items-center rounded-2xl border border-cyan-400/15 bg-cyan-400/5">
        <Sparkles className="h-6 w-6 text-cyan-400/60" />
      </div>
      <h3 className="text-base font-bold text-slate-300">Ready to Diagnose</h3>
      <p className="mt-2 max-w-sm text-xs leading-relaxed text-slate-500">
        Describe your vibe, set your hardware specs, and hit{" "}
        <span className="font-bold text-cyan-400">Run Diagnostics</span> to get personalised game
        recommendations from the RigCheck engine.
      </p>
    </div>
  );
}

/** Shown when the API returned an error or no match. */
function ErrorState({ message }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-amber-500/20 bg-amber-950/10 px-8 py-16 text-center">
      <Frown className="mb-3 h-10 w-10 text-amber-400/70" />
      <h3 className="text-base font-bold text-amber-300">No Match Found</h3>
      <p className="mt-2 max-w-md text-xs leading-relaxed text-slate-400">{message}</p>
    </div>
  );
}

/* ─── Main Dashboard ───────────────────────────────────────────────── */

export default function RigCheckDashboard({ onGameClick }) {
  const { active, loading, draft } = useRigs();
  if (loading) return <p className="p-8 text-slate-300" role="status">Loading your rig…</p>;
  return <DiagnosticForm key={rigKey(active)} onGameClick={onGameClick} active={active} draft={draft} />;
}

function DiagnosticForm({ onGameClick, active, draft }) {
  let library = null;
  try {
    library = useLibrary();
  } catch (e) {
    // Graceful fallback
  }

  /* ── Input State — initialised from persisted values so reopening the
     diagnostic always restores what the user last typed. ── */
  const initial = { ...emptyInputs, ...draft.current, ...(active ? hardwareInputs(active) : {}) };
  const [vibeQuery, setVibeQuery] = useState(initial.vibeQuery);
  const [maxBudget, setMaxBudget] = useState(initial.maxBudget);
  const [gpuModel, setGpuModel] = useState(initial.gpuModel);
  const [ramSize, setRamSize] = useState(initial.ramSize);
  const [cpuModel, setCpuModel] = useState(initial.cpuModel);
  const [freeStorage, setFreeStorage] = useState(initial.freeStorage);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    draft.current = { ...draft.current, vibeQuery, maxBudget };
    if (!active) Object.assign(draft.current, { gpuModel, ramSize, cpuModel, freeStorage });
  }, [draft, active, vibeQuery, maxBudget, gpuModel, ramSize, cpuModel, freeStorage]);

  /* ── Result State (populated from the backend response) ── */
  const [result, setResult] = useState(null);    // full API response object
  const [error, setError] = useState(null);       // error message string
  const resultsRef = React.useRef(null);          // reference to scroll to results

  /* ── Call the FastAPI backend ── */
  const runDiagnostics = useCallback(async () => {
    if (!vibeQuery.trim()) return;

    setIsLoading(true);
    setError(null);
    setResult(null);

    const usingSavedHardware = Boolean(
      active &&
      gpuModel.trim() === active.gpu &&
      cpuModel.trim() === active.cpu
    );
    const payload = {
      description: vibeQuery.trim(),
      ...(usingSavedHardware ? { saved_rig_search: true } : {}),
      // Coerce empty-string fields to safe numeric defaults.
      // Empty budget = no budget ceiling (send a high value).
      // Empty RAM / storage = 0 (backend treats 0 as "not evaluated").
      budget: maxBudget !== "" ? Number(maxBudget) : 999999,
      gpu_name: gpuModel.trim(),
      ram: ramSize !== "" ? Number(ramSize) : 0,
      cpu_name: cpuModel.trim() || null,
      storage_gb: freeStorage !== "" ? Number(freeStorage) : null,
    };

    try {
      // In dev, Vite proxies /recommend → http://127.0.0.1:8000/recommend
      // In production, adjust this URL to wherever the FastAPI server is hosted.
      const response = await fetch("/recommend", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || `Server error (${response.status})`);
      }

      const data = await response.json();

      // If the engine found no match it returns an empty recommended_game
      if (!data.recommended_game) {
        setError(data.description || data.message || "No games match your criteria.");
      } else {
        setResult(data);
      }
    } catch (err) {
      setError(err.message || "Could not reach the RigCheck backend.");
    } finally {
      setIsLoading(false);
      // Wait for React to render the result/error, then smoothly scroll to it
      setTimeout(() => {
        if (resultsRef.current) {
          resultsRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }, 100);
    }
  }, [vibeQuery, maxBudget, gpuModel, ramSize, cpuModel, freeStorage, active]);

  /* ── Derived values from the result ── */
  const confidence = result?.confidence ?? 0;
  const advice = result ? parseHardwareAdvice(result.hardware_advice) : null;
  const heroImage = result?.header_image || getSteamHeaderImage(result?.store_url?.match(/\/app\/(\d+)/)?.[1]);
  const alternatives = result?.alternative_games ?? [];

  return (
    <main className="min-h-screen bg-[#02040a] font-['Inter',ui-sans-serif,system-ui,sans-serif] text-slate-100">
      <div className="flex min-h-screen flex-col lg:flex-row">
        {/* ───────── LEFT PANEL (Input) ───────── */}
        <aside className="flex w-full flex-col border-b border-slate-800/70 bg-slate-950/90 px-5 py-6 shadow-[inset_-1px_0_0_rgba(148,163,184,0.06)] lg:min-h-screen lg:w-[260px] lg:border-b-0 lg:border-r lg:px-5 lg:py-7">
          {/* Logo */}
          <div className="mb-8 flex items-center gap-3">
            <div className="relative grid h-10 w-10 place-items-center rounded-xl border border-cyan-400/20 bg-cyan-400/10 shadow-[0_0_22px_rgba(34,211,238,0.15)]">
              <Gamepad2 className="h-5 w-5 text-cyan-300" />
              <Sparkles className="absolute -right-1 -top-1 h-3.5 w-3.5 rounded-full bg-violet-500 p-0.5 text-white" />
            </div>
            <div>
              <h1 className="text-lg font-black tracking-tight text-white">RigCheck AI</h1>
              <p className="text-[10px] font-semibold text-slate-500">Gaming Concierge</p>
            </div>
          </div>

          {/* Inputs */}
          <div className="space-y-6">
            {/* Vibe Query */}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-300">
                <Search className="h-3.5 w-3.5 text-cyan-400" />
                Describe your vibe...
              </label>
              <textarea
                value={vibeQuery}
                onChange={(e) => setVibeQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (!isLoading && vibeQuery.trim()) {
                      runDiagnostics();
                    }
                  }
                }}
                rows={3}
                className="w-full resize-none rounded-lg border border-slate-800 bg-slate-900/60 px-3.5 py-3 text-sm leading-relaxed text-slate-100 outline-none transition placeholder:text-slate-600 focus:border-cyan-400/60 focus:shadow-[0_0_0_3px_rgba(34,211,238,0.07)]"
                placeholder="Tell RigCheck what you want to play..."
              />
            </div>

            {/* Max Budget — plain numeric input, no slider */}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-300">
                <Zap className="h-3.5 w-3.5 text-cyan-400" />
                Max Budget
              </label>
              <div className="relative">
                <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-xs font-bold text-cyan-400">₹</span>
                <input
                  type="number"
                  value={maxBudget}
                  onChange={(e) => {
                    const v = e.target.value;
                    setMaxBudget(v === "" ? "" : Math.max(0, Number(v)));
                  }}
                  placeholder="e.g. 3500"
                  min={0}
                  className="w-full rounded-lg border border-slate-800 bg-slate-950 py-2 pl-7 pr-3 text-xs font-semibold text-slate-200 outline-none transition focus:border-cyan-400/60 focus:shadow-[0_0_0_3px_rgba(34,211,238,0.07)]"
                />
              </div>
            </div>

            {/* GPU Model */}
            <RigError />
            {active && <div className="space-y-2">
              <RigSelector />
              <button type="button" className="text-xs font-semibold text-cyan-300 underline" onClick={() => {
                setGpuModel(active.gpu); setCpuModel(active.cpu); setRamSize(active.ram_gb); setFreeStorage(active.free_storage_gb);
              }}>Restore saved specifications</button>
              {active.warnings.map(w => <p key={w} className="text-xs text-amber-300">{w}</p>)}
            </div>}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-300">
                <Gauge className="h-3.5 w-3.5 text-cyan-400" />
                Graphics Card
              </label>
              <input
                type="text"
                value={gpuModel}
                onChange={(e) => setGpuModel(e.target.value)}
                placeholder="e.g. RTX 4050"
                className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-semibold text-slate-200 outline-none transition focus:border-cyan-400/60 focus:shadow-[0_0_0_3px_rgba(34,211,238,0.07)]"
              />
            </div>

            {/* RAM Input */}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-300">
                <Cpu className="h-3.5 w-3.5 text-cyan-400" />
                Installed RAM (GB)
              </label>
              <input
                type="number"
                value={ramSize}
                onChange={(e) => {
                  const v = e.target.value;
                  setRamSize(v === "" ? "" : Number(v));
                }}
                placeholder="e.g. 16"
                className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-semibold text-slate-200 outline-none transition focus:border-cyan-400/60 focus:shadow-[0_0_0_3px_rgba(34,211,238,0.07)]"
              />
            </div>

            {/* CPU Model */}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-300">
                <Cpu className="h-3.5 w-3.5 text-cyan-400" />
                CPU Model
              </label>
              <input
                type="text"
                value={cpuModel}
                onChange={(e) => setCpuModel(e.target.value)}
                placeholder="e.g. Core i5-12400F"
                className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-semibold text-slate-200 outline-none transition focus:border-cyan-400/60 focus:shadow-[0_0_0_3px_rgba(34,211,238,0.07)]"
              />
            </div>

            {/* Free Storage Input */}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-300">
                <HardDrive className="h-3.5 w-3.5 text-cyan-400" />
                Free Storage (GB)
              </label>
              <input
                type="number"
                value={freeStorage}
                onChange={(e) => {
                  const v = e.target.value;
                  setFreeStorage(v === "" ? "" : Number(v));
                }}
                placeholder="e.g. 250"
                className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-semibold text-slate-200 outline-none transition focus:border-cyan-400/60 focus:shadow-[0_0_0_3px_rgba(34,211,238,0.07)]"
              />
            </div>
          </div>

          {/* CTA */}
          <button
            type="button"
            onClick={runDiagnostics}
            disabled={isLoading || !vibeQuery.trim()}
            className="mt-8 inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 text-sm font-black text-slate-950 shadow-[0_0_28px_rgba(6,182,212,0.5)] transition-all duration-200 hover:-translate-y-0.5 hover:bg-cyan-300 hover:shadow-[0_0_40px_rgba(34,211,238,0.7)] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60 lg:mt-auto"
          >
            {isLoading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            {isLoading ? "Finding Game..." : "Find My Game"}
          </button>
        </aside>

        {/* ───────── RIGHT PANEL (Results) ───────── */}
        <section ref={resultsRef} className="relative flex-1 overflow-y-auto bg-[#02040a] p-5 sm:p-6 lg:p-7">
          {/* Atmospheric Background Image Cutout */}
          <div className="pointer-events-none absolute inset-0 overflow-hidden flex items-center justify-center p-4 lg:p-8">
            <div className="w-full h-full max-w-[1200px]">
              {/* Top/Bottom Mask */}
              <div 
                className="w-full h-full"
                style={{
                  maskImage: 'linear-gradient(to bottom, transparent 0%, black 15%, black 85%, transparent 100%)',
                  WebkitMaskImage: 'linear-gradient(to bottom, transparent 0%, black 15%, black 85%, transparent 100%)',
                }}
              >
                {/* Left/Right Mask & Image */}
                <div 
                  className={`w-full h-full bg-[url('/empty-state-bg.png')] bg-contain bg-center bg-no-repeat transition-all duration-1000 ease-out ${
                    !result && !isLoading && !error 
                      ? 'opacity-[0.85] scale-100 mix-blend-screen brightness-110 saturate-125' 
                      : 'opacity-[0.06] scale-105 mix-blend-screen grayscale'
                  }`}
                  style={{
                    maskImage: 'linear-gradient(to right, transparent 0%, black 25%, black 90%, transparent 100%)',
                    WebkitMaskImage: 'linear-gradient(to right, transparent 0%, black 25%, black 90%, transparent 100%)',
                  }}
                />
              </div>
            </div>
          </div>

          {/* Content Layer */}
          <div className="relative z-10">
            {/* Header */}
            <div className="mb-5 flex items-center gap-2.5">
            <div className="grid h-7 w-7 place-items-center rounded-lg border border-violet-400/20 bg-violet-500/15 shadow-[0_0_18px_rgba(139,92,246,0.2)]">
              <Sparkles className="h-3.5 w-3.5 text-violet-300" />
            </div>
            <h2 className="text-sm font-black text-white"> Results</h2>
          </div>

          {/* ─── Empty / Error / Result states ─── */}
          {error && <ErrorState message={error} />}
          {isLoading && (
            <div className="flex flex-col items-center justify-center rounded-xl border border-slate-800/60 bg-slate-950/50 px-8 py-24">
              <Loader2 className="mb-4 h-10 w-10 animate-spin text-cyan-400" />
              <p className="text-sm font-bold text-slate-400">Analyzing your rig &amp; vibe...</p>
            </div>
          )}

          {result && !isLoading && (
            <>
              {/* ── Hero Result Card ── */}
              <article
                className="overflow-hidden rounded-xl border border-slate-800/80 bg-slate-950/80 shadow-2xl shadow-black/40 cursor-pointer hover:border-cyan-400/30 transition-all duration-200"
                onClick={() => {
                  if (onGameClick) {
                    onGameClick({
                      appid: result.appid,
                      title: result.recommended_game,
                      price_inr: result.price_inr,
                      header_image: result.header_image,
                      compatibility: result.compatibility,
                    });
                  }
                }}
              >
                {/* Banner Image */}
                <div
                  className="relative h-[180px] bg-cover bg-center sm:h-[200px]"
                  style={{ backgroundImage: `url(${heroImage})` }}
                >
                  <div className="absolute inset-0 bg-gradient-to-b from-black/30 via-transparent to-[#02040a]/90" />
                  <div className="absolute inset-0 bg-gradient-to-r from-[#02040a]/60 via-transparent to-[#02040a]/40" />

                  <div className="relative z-10 flex items-start justify-between p-4">
                    <span className="inline-flex items-center gap-1 rounded-full bg-cyan-400 px-2.5 py-1 text-[10px] font-black uppercase text-slate-950 shadow-[0_0_18px_rgba(34,211,238,0.5)]">
                      <Sparkles className="h-3 w-3" />
                      Top Pick
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="rounded-md bg-slate-900/70 px-2 py-1 text-[10px] font-bold text-cyan-300 backdrop-blur-sm">
                        {result.compatibility ? `${result.compatibility.estimated_fps} FPS` : "Compatibility Unknown"}
                      </span>
                      <span className="rounded-md bg-black/70 px-2.5 py-1.5 text-xs font-black text-white backdrop-blur-sm">
                        {formatGamePrice(result.price_inr)}
                      </span>
                    </div>
                  </div>
                </div>

                {/* Info */}
                <div className="px-5 pb-5 pt-4 sm:px-6">
                  <div className="flex items-start justify-between gap-6">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-3">
                        <h3 className="text-xl font-black tracking-tight text-white sm:text-2xl">
                          {result.recommended_game}
                        </h3>
                        {result.appid && library && (
                          <div
                            className="flex items-center gap-1 rounded-full border border-slate-700/60 bg-black/70 p-1 backdrop-blur-md shadow-md"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <button
                              type="button"
                              title="Favourite"
                              onClick={(e) => {
                                e.stopPropagation();
                                library.toggleStatus(result.appid, "is_favourite", {
                                  appid: result.appid,
                                  title: result.recommended_game,
                                  image: heroImage,
                                });
                              }}
                              className={`grid h-6 w-6 place-items-center rounded-full transition-all ${
                                library.getGameStatus(result.appid).is_favourite
                                  ? "bg-rose-500/20 text-rose-400 shadow-[0_0_8px_rgba(244,63,94,0.4)]"
                                  : "text-slate-400 hover:bg-white/10 hover:text-rose-400"
                              }`}
                            >
                              <Heart className={`h-3.5 w-3.5 ${library.getGameStatus(result.appid).is_favourite ? "fill-rose-500" : ""}`} />
                            </button>
                            <button
                              type="button"
                              title="Want to Play"
                              onClick={(e) => {
                                e.stopPropagation();
                                library.toggleStatus(result.appid, "want_to_play", {
                                  appid: result.appid,
                                  title: result.recommended_game,
                                  image: heroImage,
                                });
                              }}
                              className={`grid h-6 w-6 place-items-center rounded-full transition-all ${
                                library.getGameStatus(result.appid).want_to_play
                                  ? "bg-cyan-500/20 text-cyan-300 shadow-[0_0_8px_rgba(34,211,238,0.4)]"
                                  : "text-slate-400 hover:bg-white/10 hover:text-cyan-300"
                              }`}
                            >
                              <Bookmark className={`h-3.5 w-3.5 ${library.getGameStatus(result.appid).want_to_play ? "fill-cyan-400" : ""}`} />
                            </button>
                            <button
                              type="button"
                              title="Already Played"
                              onClick={(e) => {
                                e.stopPropagation();
                                library.toggleStatus(result.appid, "already_played", {
                                  appid: result.appid,
                                  title: result.recommended_game,
                                  image: heroImage,
                                });
                              }}
                              className={`grid h-6 w-6 place-items-center rounded-full transition-all ${
                                library.getGameStatus(result.appid).already_played
                                  ? "bg-emerald-500/20 text-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.4)]"
                                  : "text-slate-400 hover:bg-white/10 hover:text-emerald-400"
                              }`}
                            >
                              <CheckCircle2 className={`h-3.5 w-3.5 ${library.getGameStatus(result.appid).already_played ? "text-emerald-400 fill-emerald-500/20" : ""}`} />
                            </button>
                          </div>
                        )}
                      </div>
                      <p className="mt-2.5 text-xs leading-relaxed text-slate-400 sm:text-sm sm:leading-relaxed">
                        {result.description}
                      </p>

                      {/* Match Explanation */}
                      <div className="mt-4">
                        <p className="flex items-center gap-1.5 text-[11px] font-black text-emerald-400">
                          <Check className="h-3.5 w-3.5" />
                          Recommended based on your specific gaming interests.
                        </p>
                      </div>

                      {/* Steam store link */}
                      <StoreButton url={result.store_url} />
                    </div>

                    {/* Match Ring */}
                    <div className="hidden sm:block">
                      <MatchRing value={confidence} />
                    </div>
                  </div>

                  {/* Mobile ring */}
                  <div className="mt-5 flex justify-center sm:hidden">
                    <MatchRing value={confidence} />
                  </div>
                </div>

                {/* Compatibility Block */}
                {result.compatibility && (
                  <div className="border-t border-slate-800/60 px-5 py-4 sm:px-6 space-y-3 bg-slate-900/20">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-400">Overall Compatibility</span>
                      <span className="text-sm font-black text-cyan-400">{result.compatibility.compatibility_pct}%</span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                      <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-2">
                        <span className="block text-[10px] text-slate-500 font-bold uppercase">GPU</span>
                        <span className={`font-semibold ${getComponentStatusColor('gpu', result.compatibility.gpu)}`}>
                          {getComponentStatusLabel('gpu', result.compatibility.gpu)}
                        </span>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-2">
                        <span className="block text-[10px] text-slate-500 font-bold uppercase">CPU</span>
                        <span className={`font-semibold ${getComponentStatusColor('cpu', result.compatibility.cpu)}`}>
                          {getComponentStatusLabel('cpu', result.compatibility.cpu)}
                        </span>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-2">
                        <span className="block text-[10px] text-slate-500 font-bold uppercase">RAM</span>
                        <span className={`font-semibold ${getComponentStatusColor('ram', result.compatibility.ram)}`}>
                          {getComponentStatusLabel('ram', result.compatibility.ram)}
                        </span>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-2">
                        <span className="block text-[10px] text-slate-500 font-bold uppercase">Storage</span>
                        <span className={`font-semibold ${getComponentStatusColor('storage', result.compatibility.storage)}`}>
                          {getComponentStatusLabel('storage', result.compatibility.storage)}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-xs pt-1">
                      <span className="text-slate-400">Settings: <span className="font-bold text-white">{result.compatibility.expected_settings}</span></span>
                      <span className="text-slate-400">Est. FPS: <span className="font-bold text-white">{result.compatibility.estimated_fps} FPS</span></span>
                    </div>
                    {result.compatibility.reduction_reasons?.length > 0 && (
                      <div className="text-[11px] text-rose-400/90 leading-relaxed bg-rose-500/5 p-2 rounded-lg border border-rose-500/10">
                        <span className="font-bold block mb-0.5">Deficiency Alert:</span>
                        {result.compatibility.reduction_reasons.map((r, i) => (
                          <div key={i}>• {r}</div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Hardware Advice Banner — only shown when ALL four components pass (no red status).
                    A failing GPU, CPU, RAM, or Storage check means the rig can't fully run the game,
                    so hardware advice (which assumes sufficient specs) is not relevant. */}
                {advice && allComponentsPass(result.compatibility) && (
                  <div className="border-t border-slate-800/60 px-5 pb-5 sm:px-6">
                    <div className="mt-4 rounded-lg border border-cyan-400/20 bg-cyan-950/50 px-4 py-3.5 shadow-[0_0_20px_rgba(34,211,238,0.08)]">
                      <div className="flex items-start gap-3">
                        <Monitor className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
                        <div>
                          <p className="text-xs font-black uppercase tracking-wide text-cyan-300">
                            Hardware Advice: {advice.tier}
                          </p>
                          <p className="mt-1 text-[11px] font-medium text-cyan-100/60">
                            {advice.detail}
                          </p>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </article>

              {/* ── You Might Also Like ── */}
              {alternatives.length > 0 && (
                <div className="mt-6">
                  <h3 className="mb-3.5 text-sm font-black text-white">You Might Also Like</h3>
                  <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    {alternatives.map((game) => {
                      const img = game.header_image || getSteamHeaderImage(game.store_url?.match(/\/app\/(\d+)/)?.[1]);
                      return (
                        <article
                          key={game.appid ?? game.store_url ?? game.title}
                          className="group overflow-hidden rounded-xl border border-slate-800/80 bg-slate-950 shadow-lg shadow-black/30 transition-all duration-200 hover:-translate-y-0.5 hover:border-cyan-400/30 hover:shadow-cyan-400/5 cursor-pointer"
                          onClick={() => {
                            if (onGameClick) {
                              onGameClick({
                                appid: game.appid,
                                title: game.title,
                                price_inr: game.price_inr,
                                header_image: game.header_image,
                                compatibility: game.compatibility,
                              });
                            }
                          }}
                        >
                          {/* Banner */}
                          <div
                            className="relative h-24 bg-cover bg-center sm:h-28"
                            style={{ backgroundImage: `url(${img})` }}
                          >
                            <div className="absolute inset-0 bg-gradient-to-b from-transparent via-transparent to-[#02040a]/95" />
                            <div className="absolute inset-0 bg-gradient-to-r from-[#02040a]/30 via-transparent to-transparent" />

                            {/* Confidence badge */}
                            {game.confidence > 0 && (
                              <span className="absolute right-2 top-2 rounded-md bg-black/70 px-1.5 py-0.5 text-[10px] font-bold text-cyan-300 backdrop-blur-sm">
                                {`${game.confidence}% Match`}
                              </span>
                            )}

                            <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 p-2.5">
                              <h4 className="line-clamp-1 text-xs font-black text-white">
                                {game.title}
                              </h4>
                              {game.appid && library && (
                                <div
                                  className="flex shrink-0 items-center gap-1 rounded-full border border-slate-700/60 bg-black/75 p-0.5 backdrop-blur-md"
                                  onClick={(e) => e.stopPropagation()}
                                >
                                  <button
                                    type="button"
                                    title="Favourite"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      library.toggleStatus(game.appid, "is_favourite", {
                                        appid: game.appid,
                                        title: game.title,
                                        image: img,
                                      });
                                    }}
                                    className={`grid h-5 w-5 place-items-center rounded-full transition-all ${
                                      library.getGameStatus(game.appid).is_favourite
                                        ? "text-rose-400 bg-rose-500/20"
                                        : "text-slate-400 hover:text-rose-400"
                                    }`}
                                  >
                                    <Heart className={`h-3 w-3 ${library.getGameStatus(game.appid).is_favourite ? "fill-rose-500" : ""}`} />
                                  </button>
                                  <button
                                    type="button"
                                    title="Want to Play"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      library.toggleStatus(game.appid, "want_to_play", {
                                        appid: game.appid,
                                        title: game.title,
                                        image: img,
                                      });
                                    }}
                                    className={`grid h-5 w-5 place-items-center rounded-full transition-all ${
                                      library.getGameStatus(game.appid).want_to_play
                                        ? "text-cyan-300 bg-cyan-500/20"
                                        : "text-slate-400 hover:text-cyan-300"
                                    }`}
                                  >
                                    <Bookmark className={`h-3 w-3 ${library.getGameStatus(game.appid).want_to_play ? "fill-cyan-400" : ""}`} />
                                  </button>
                                  <button
                                    type="button"
                                    title="Already Played"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      library.toggleStatus(game.appid, "already_played", {
                                        appid: game.appid,
                                        title: game.title,
                                        image: img,
                                      });
                                    }}
                                    className={`grid h-5 w-5 place-items-center rounded-full transition-all ${
                                      library.getGameStatus(game.appid).already_played
                                        ? "text-emerald-400 bg-emerald-500/20"
                                        : "text-slate-400 hover:text-emerald-400"
                                    }`}
                                  >
                                    <CheckCircle2 className={`h-3 w-3 ${library.getGameStatus(game.appid).already_played ? "text-emerald-400 fill-emerald-500/20" : ""}`} />
                                  </button>
                                </div>
                              )}
                            </div>
                          </div>

                          {/* Compatibility Block */}
                          {game.compatibility_unknown && <p className="text-xs text-slate-400">Compatibility Unknown</p>}
                          {game.compatibility && (
                            <div className="px-3 pb-3 pt-2 border-t border-slate-900 bg-slate-900/10 space-y-2 text-[11px]">
                              <div className="flex justify-between items-center">
                                <span className="text-slate-500">Compatibility:</span>
                                <span className="font-bold text-cyan-400">{game.compatibility.compatibility_pct}%</span>
                              </div>
                              <div className="grid grid-cols-2 gap-1.5">
                                <div className="p-1.5 rounded bg-slate-950/30 border border-slate-900">
                                  <span className="block text-[9px] text-slate-600 font-bold">GPU</span>
                                  <span className={`font-medium ${getComponentStatusColor('gpu', game.compatibility.gpu)}`}>
                                    {getComponentStatusLabel('gpu', game.compatibility.gpu)}
                                  </span>
                                </div>
                                <div className="p-1.5 rounded bg-slate-950/30 border border-slate-900">
                                  <span className="block text-[9px] text-slate-600 font-bold">CPU</span>
                                  <span className={`font-medium ${getComponentStatusColor('cpu', game.compatibility.cpu)}`}>
                                    {getComponentStatusLabel('cpu', game.compatibility.cpu)}
                                  </span>
                                </div>
                                <div className="p-1.5 rounded bg-slate-950/30 border border-slate-900">
                                  <span className="block text-[9px] text-slate-600 font-bold">RAM</span>
                                  <span className={`font-medium ${getComponentStatusColor('ram', game.compatibility.ram)}`}>
                                    {getComponentStatusLabel('ram', game.compatibility.ram)}
                                  </span>
                                </div>
                                <div className="p-1.5 rounded bg-slate-950/30 border border-slate-900">
                                  <span className="block text-[9px] text-slate-600 font-bold">STORAGE</span>
                                  <span className={`font-medium ${getComponentStatusColor('storage', game.compatibility.storage)}`}>
                                    {getComponentStatusLabel('storage', game.compatibility.storage)}
                                  </span>
                                </div>
                              </div>
                              <div className="flex justify-between text-[10px] text-slate-400 pt-0.5">
                                <span>Settings: <span className="font-semibold text-white">{game.compatibility.expected_settings}</span></span>
                                <span>FPS: <span className="font-semibold text-white">{game.compatibility.estimated_fps}</span></span>
                              </div>
                            </div>
                          )}

                          {/* Tags row */}
                          {game.tags && game.tags.length > 0 && (
                            <div className="flex flex-wrap gap-1 px-3 py-2">
                              {game.tags.slice(0, 3).map((tag) => (
                                <span
                                  key={tag}
                                  className="rounded-full border border-slate-700/50 bg-slate-800/40 px-2 py-0.5 text-[9px] font-semibold text-slate-400"
                                >
                                  {tag}
                                </span>
                              ))}
                              {/* Alt store link inline with tags */}
                              <AltStoreLink url={game.store_url} />
                            </div>
                          )}

                          {/* Fallback: show store link even if no tags */}
                          {(!game.tags || game.tags.length === 0) && game.store_url && (
                            <div className="px-3 py-2">
                              <AltStoreLink url={game.store_url} />
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </div>
              )}
            </>
          )}
          </div>
        </section>
      </div>
    </main>
  );
}
