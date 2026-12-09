import RigCompatibility from "./RigCompatibility.jsx";
import { useRigs } from "./context/RigContext.jsx";
import { requestRigs, rigKey } from "./services/rigService.js";
import React, { useState, useEffect, useCallback, useMemo, memo } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  X,
  Play,
  Cpu,
  Monitor,
  Download,
  HardDrive,
  Gamepad2,
  ArrowRight,
  Loader2,
  Heart,
  Bookmark,
  CheckCircle2,
  Star,
} from "lucide-react";
import { loadGameDetails } from "./services/gameService.js";
import { recordFeedback } from "./services/recommendationService.js";
import { useLibrary } from "./context/LibraryContext.jsx";
import ReviewSection from "./ReviewSection.jsx";
import Hls from "hls.js";

/**
 * GameDetailModal — Cinematic game detail overlay.
 *
 * Triggered when a user clicks a game card.
 * Features:
 * - Fullscreen blur backdrop
 * - Hero artwork with title, price, tags
 * - Game description
 * - Screenshot carousel (placeholder logic)
 * - System requirements (derived from minRam and minGpuTier)
 * - RigCheck Compatibility CTA
 */

const GPU_TIERS = {
  1: "Integrated / Low (Intel UHD)",
  2: "Entry (GTX 1050 / RX 560)",
  3: "Mid (GTX 1660 / RX 5600)",
  4: "High (RTX 3070 / RX 6800)",
  5: "Ultra (RTX 4080+)",
};

const backdropVariants = {
  hidden: { opacity: 0 },
  visible: { opacity: 1, transition: { duration: 0.3 } },
  exit: { opacity: 0, transition: { duration: 0.2 } },
};

const modalVariants = {
  hidden: { opacity: 0, scale: 0.95, y: 20 },
  visible: {
    opacity: 1,
    scale: 1,
    y: 0,
    transition: { duration: 0.4, ease: [0.25, 0.46, 0.45, 0.94] },
  },
  exit: {
    opacity: 0,
    scale: 0.98,
    y: 10,
    transition: { duration: 0.2, ease: "easeIn" },
  },
};

/**
 * TrailerPlayer — Handles Steam trailer playback.
 *
 * Steam now uses adaptive streaming (HLS/DASH) instead of direct mp4/webm.
 * Priority: hls_h264 (via HLS.js) → legacy mp4/webm direct playback.
 */
function TrailerPlayer({ trailer }) {
  const videoRef = React.useRef(null);
  const hlsRef = React.useRef(null);

  React.useEffect(() => {
    const video = videoRef.current;
    if (!video || !trailer) return;

    // Determine the best available source
    const hlsUrl = trailer.hls_h264;
    const directUrl = trailer.mp4_max || trailer.webm_max || trailer.mp4_480 || trailer.webm_480;

    if (hlsUrl && Hls.isSupported()) {
      // Use HLS.js for adaptive streaming
      const hls = new Hls({
        maxBufferLength: 30,
        maxMaxBufferLength: 60,
      });
      hlsRef.current = hls;
      hls.loadSource(hlsUrl);
      hls.attachMedia(video);
    } else if (hlsUrl && video.canPlayType("application/vnd.apple.mpegurl")) {
      // Safari has native HLS support
      video.src = hlsUrl;
    } else if (directUrl) {
      // Legacy fallback — direct mp4/webm URL
      video.src = directUrl;
    }

    return () => {
      // Clean up HLS instance on unmount
      if (hlsRef.current) {
        hlsRef.current.destroy();
        hlsRef.current = null;
      }
    };
  }, [trailer]);

  return (
    <video
      ref={videoRef}
      poster={trailer?.thumbnail}
      controls
      className="h-full w-full object-cover"
      playsInline
    />
  );
}

function GameDetailModal({ game, onClose, onOpenDiagnostic, isLoggedIn = false }) {
  const { active } = useRigs();
  const key = rigKey(active);
  const [updatedFit, setUpdatedFit] = useState(null);
  const fit = game?.rig_key && game.rig_key === key ? game.rig_fit
    : updatedFit?.rig_key === key && updatedFit?.appid === game?.appid ? updatedFit?.rig_fit : null;
  useEffect(() => {
    if (!active || !game?.rig_key || game.rig_key === key) return;
    let current = true;
    requestRigs("GET", "/" + active.profile_id + "/games/" + game.appid)
      .then(data => { if (current) setUpdatedFit({ ...data, appid: game.appid }); })
      .catch(() => { if (current) setUpdatedFit(null); });
    return () => { current = false; };
  }, [active?.profile_id, key, game]);
  const [detailedGame, setDetailedGame] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  let library = null;
  try {
    library = useLibrary();
  } catch (e) {
    // Graceful fallback
  }

  const appid = detailedGame?.appid || detailedGame?.steamAppId || game?.appid || game?.steamAppId;
  const status = library
    ? library.getGameStatus(appid)
    : {
        appid,
        is_favourite: false,
        want_to_play: false,
        already_played: false,
        rating: null,
        review: null,
      };

  const handleToggle = useCallback(
    (key) => {
      if (library && appid) {
        library.toggleStatus(appid, key, detailedGame || game);
      }
    },
    [library, appid, detailedGame, game]
  );

  // Record adaptive feedback when user opens game details
  useEffect(() => {
    const targetAppid = game?.appid || game?.steamAppId;
    if (!isLoggedIn || !targetAppid) return;
    recordFeedback({ appid: targetAppid, event_type: "game_opened", source: "detail_modal" });
  }, [isLoggedIn, game?.appid, game?.steamAppId]);

  // Fetch full game metadata dynamically on open
  useEffect(() => {
    if (!game) {
      setDetailedGame(null);
      return;
    }

    let mounted = true;
    async function loadData() {
      setIsLoading(true);
      const detail = await loadGameDetails(game);
      if (mounted) {
        setDetailedGame(detail);
        setIsLoading(false);
      }
    }
    
    loadData();
    return () => { mounted = false; };
  }, [game]);

  // Close on Escape key
  useEffect(() => {
    if (!game) return;

    const handleKeyDown = (e) => {
      if (e.key === "Escape") onClose();
    };

    document.addEventListener("keydown", handleKeyDown);
    document.body.style.overflow = "hidden"; // Prevent background scrolling

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = "";
    };
  }, [game, onClose]);

  const handleBackdropClick = useCallback(
    (e) => {
      if (e.target === e.currentTarget) onClose();
    },
    [onClose]
  );

  // Helpers
  const getComponentStatusLabel = useCallback((component, data) => {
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
  }, []);

  const getComponentStatusColor = useCallback((component, data) => {
    if (!data) return "text-slate-400";
    if (data.status === "PASS") return "text-emerald-400";
    if (data.status === "BELOW_RECOMMENDED") return "text-amber-400";
    if (data.status === "BELOW_MINIMUM") return "text-rose-500";
    if (data.status === "FAIL") return "text-rose-500";
    return "text-slate-400";
  }, []);

  const getReasoningLine = useCallback((component, data) => {
    if (!data) return "Not evaluated.";
    if (component === "gpu") {
      if (data.status === "PASS") return "GPU exceeds recommended requirements.";
      if (data.status === "BELOW_RECOMMENDED") return "GPU meets minimum requirements but is below recommended.";
      return "GPU is below minimum requirements.";
    }
    if (component === "cpu") {
      if (data.status === "PASS") return "CPU exceeds recommended requirements.";
      if (data.status === "BELOW_RECOMMENDED") return "CPU meets minimum requirements but is below recommended.";
      return "CPU is below minimum requirements.";
    }
    if (component === "ram") {
      if (data.status === "PASS") return "System RAM is sufficient.";
      if (data.label) {
        const match = data.label.match(/Need (\d+\s*GB|\d+GB|\d+)/i);
        if (match) {
          let amt = match[1];
          if (!amt.toLowerCase().includes("gb")) amt += "GB";
          return `System RAM is below the minimum requirement by ${amt}.`;
        }
      }
      return "System RAM is below the minimum requirement.";
    }
    if (component === "storage") {
      if (data.status === "PASS") return "Storage space is sufficient.";
      if (data.label) {
        const match = data.label.match(/Need ([\d.]+\s*GB|[\d.]+GB|[\d.]+)/i);
        if (match) {
          let amt = match[1];
          if (!amt.toLowerCase().includes("gb")) amt += "GB";
          return `Storage space is below the minimum requirement by ${amt}.`;
        }
      }
      return "Storage space is below the minimum requirement.";
    }
    return "";
  }, []);

  // Derived properties
  const priceLabel = useMemo(() => {
    if (!detailedGame) return "";
    if (detailedGame.is_free) return "FREE";

    let rawPrice = detailedGame.price_inr ?? detailedGame.price;
    if (detailedGame.price && typeof detailedGame.price.final !== "undefined") {
      rawPrice = detailedGame.price.final === 0 ? 0 : detailedGame.price.final / 100;
    }
    if (rawPrice === null || rawPrice === undefined || Number.isNaN(Number(rawPrice))) return "Price Unavailable";
    if (rawPrice === 0) return "FREE";
    return `\u20B9${Number(rawPrice).toLocaleString("en-IN")}`;
  }, [detailedGame]);

  const requirements = useMemo(() => {
    if (!detailedGame) return null;
    const cpuTiersText = {
      1: "Dual-Core (Intel Pentium / AMD Athlon)",
      2: "Quad-Core (Intel Core i3 / AMD Ryzen 3)",
      3: "Six-Core (Intel Core i5 / AMD Ryzen 5)",
      4: "Eight-Core (Intel Core i7 / AMD Ryzen 7)",
      5: "Enthusiast (Intel Core i9 / AMD Ryzen 9)",
    };

    const minGpuTier = detailedGame.minimum_requirements?.gpu_tiers?.[0]?.tier || detailedGame.minGpuTier || 1;
    const recGpuTier = detailedGame.recommended_requirements?.gpu_tiers?.[0]?.tier || detailedGame.recGpuTier || Math.min(minGpuTier + 1, 5);
    const minCpuTier = detailedGame.minimum_requirements?.cpu_tiers?.[0]?.tier || detailedGame.minCpuTier || 3;
    const recCpuTier = detailedGame.recommended_requirements?.cpu_tiers?.[0]?.tier || detailedGame.recCpuTier || 4;
    
    const minRam = detailedGame.minimum_requirements?.ram_gb || detailedGame.minRam || 8;
    const storageGb = detailedGame.minimum_requirements?.storage_gb || detailedGame.requiredStorageGb || 60;

    const minCpu = cpuTiersText[minCpuTier] || "Intel Core i5 / AMD Ryzen 5";
    const recCpu = cpuTiersText[recCpuTier] || "Intel Core i7 / AMD Ryzen 7";
    const minGpu = GPU_TIERS[minGpuTier] || "Unknown";
    const recGpu = GPU_TIERS[recGpuTier] || "Unknown";
    const storage = `${storageGb} GB Available space`;

    return {
      min: {
        ram: `${minRam} GB`,
        gpu: minGpu,
        cpu: minCpu,
        storage: storage,
      },
      rec: {
        ram: `${Math.ceil(minRam * 1.5)} GB`,
        gpu: recGpu,
        cpu: recCpu,
        storage: storage,
      },
    };
  }, [detailedGame]);

  return (
    <AnimatePresence>
      {game && (
        <motion.div
          key="game-detail-backdrop"
          variants={backdropVariants}
          initial="hidden"
          animate="visible"
          exit="exit"
          onClick={handleBackdropClick}
          className="fixed inset-0 z-[100] flex items-center justify-center overflow-hidden bg-black/80 px-4 py-6 backdrop-blur-[20px] sm:px-6 sm:py-8 lg:px-12"
        >
          <motion.div
            key="game-detail-content"
            variants={modalVariants}
            initial="hidden"
            animate="visible"
            exit="exit"
            className="relative flex h-full w-full max-w-[1280px] flex-col overflow-hidden rounded-3xl border border-slate-700/50 bg-[#0a0c14] shadow-[0_0_100px_rgba(0,0,0,0.8)]"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Close button */}
            <button
              type="button"
              onClick={onClose}
              className="absolute right-5 top-5 z-50 grid h-10 w-10 place-items-center rounded-full bg-black/40 text-white backdrop-blur-md transition-colors hover:bg-white/20"
              aria-label="Close details"
            >
              <X className="h-5 w-5" />
            </button>

            {isLoading || !detailedGame ? (
              <div className="flex flex-1 items-center justify-center">
                <Loader2 className="h-10 w-10 animate-spin text-cyan-400" />
              </div>
            ) : (
            <AnimatePresence mode="wait" initial={false}>
              <motion.div
                key={detailedGame.appid || detailedGame.id || detailedGame.title}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0, transition: { duration: 0.25, ease: "easeOut" } }}
                exit={{ opacity: 0, y: -8, transition: { duration: 0.15, ease: "easeIn" } }}
                className="flex-1 overflow-y-auto overflow-x-hidden pb-20"
              >
              {/* ── HERO BANNER ── */}
              <div className="relative h-[400px] w-full shrink-0 sm:h-[500px] lg:h-[600px]">
                {/* Artwork */}
                <div className="absolute inset-0">
                  <img
                    src={detailedGame.header_image || detailedGame.image}
                    alt={detailedGame.name || detailedGame.title}
                    className="h-full w-full object-cover object-top opacity-60 mix-blend-screen"
                  />
                  {/* Gradients to fade smoothly into background */}
                  <div className="absolute inset-0 bg-gradient-to-t from-[#0a0c14] via-[#0a0c14]/40 to-transparent" />
                  <div className="absolute inset-0 bg-gradient-to-r from-[#0a0c14]/80 via-transparent to-transparent" />
                </div>

                {/* Hero Content */}
                <div className="absolute bottom-0 left-0 flex w-full flex-col justify-end px-6 pb-12 sm:px-10 sm:pb-16 lg:px-16">
                  {/* Genre badge */}
                  <span className="mb-4 inline-block w-fit rounded-full border border-cyan-400/30 bg-cyan-950/40 px-3 py-1.5 text-xs font-bold uppercase tracking-widest text-cyan-400 backdrop-blur-md">
                    {detailedGame.genres?.[0] || detailedGame.genre || "Game"}
                  </span>

                  <h1 className="mb-4 text-3xl font-black leading-tight tracking-tight text-white drop-shadow-xl sm:text-5xl lg:text-6xl">
                    {detailedGame.name || detailedGame.title}
                  </h1>

                  <div className="flex flex-wrap items-center gap-4 text-sm font-medium text-slate-300">
                    <span className="rounded-lg bg-white/10 px-3 py-1.5 font-bold text-white backdrop-blur-md">
                      {priceLabel}
                    </span>
                    {(detailedGame.tags || detailedGame.genres || []).slice(0, 4).map((tag) => (
                      <span key={tag} className="flex items-center gap-1.5">
                        <span className="h-1 w-1 rounded-full bg-slate-500" />
                        {tag}
                      </span>
                    ))}
                  </div>

                  {/* Stage 2 Library Actions Bar */}
                  <div className="mt-5 flex flex-wrap items-center gap-3">
                    {/* Favourite Button */}
                    <button
                      type="button"
                      onClick={() => handleToggle("is_favourite")}
                      className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all duration-200 ${
                        status.is_favourite
                          ? "border border-rose-500/50 bg-rose-500/20 text-rose-300 shadow-[0_0_15px_rgba(244,63,94,0.3)]"
                          : "border border-slate-700/60 bg-slate-900/80 text-slate-300 hover:border-slate-500 hover:text-white"
                      }`}
                    >
                      <Heart className={`h-4 w-4 ${status.is_favourite ? "fill-rose-500 text-rose-500" : ""}`} />
                      <span>{status.is_favourite ? "Favourited" : "Favourite"}</span>
                    </button>

                    {/* Want to Play Button */}
                    <button
                      type="button"
                      onClick={() => handleToggle("want_to_play")}
                      className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all duration-200 ${
                        status.want_to_play
                          ? "border border-cyan-400/50 bg-cyan-950/50 text-cyan-300 shadow-[0_0_15px_rgba(34,211,238,0.3)]"
                          : "border border-slate-700/60 bg-slate-900/80 text-slate-300 hover:border-slate-500 hover:text-white"
                      }`}
                    >
                      <Bookmark className={`h-4 w-4 ${status.want_to_play ? "fill-cyan-400 text-cyan-400" : ""}`} />
                      <span>{status.want_to_play ? "In Wishlist" : "Want to Play"}</span>
                    </button>

                    {/* Already Played Button */}
                    <button
                      type="button"
                      onClick={() => handleToggle("already_played")}
                      className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all duration-200 ${
                        status.already_played
                          ? "border border-emerald-500/50 bg-emerald-950/50 text-emerald-300 shadow-[0_0_15px_rgba(52,211,153,0.3)]"
                          : "border border-slate-700/60 bg-slate-900/80 text-slate-300 hover:border-slate-500 hover:text-white"
                      }`}
                    >
                      <CheckCircle2 className={`h-4 w-4 ${status.already_played ? "text-emerald-400 fill-emerald-500/20" : ""}`} />
                      <span>{status.already_played ? "Played" : "Mark as Played"}</span>
                    </button>

                    {/* Rate & Review Button Trigger */}
                    {status.already_played && (
                      <button
                        type="button"
                        onClick={() => {
                          const elem = document.getElementById("community-reviews-section");
                          if (elem) elem.scrollIntoView({ behavior: "smooth" });
                        }}
                        className="flex items-center gap-1.5 rounded-xl border border-amber-400/50 bg-amber-500/20 px-3.5 py-2.5 text-xs font-bold text-amber-300 shadow-[0_0_15px_rgba(251,191,36,0.25)] hover:bg-amber-500/30 transition-all"
                      >
                        <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                        <span>{status.rating ? `Your Rating: ${status.rating}/10` : "Rate Game"}</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>

              {/* ── TWO COLUMN LAYOUT ── */}
              <div className="mx-auto flex max-w-[1440px] flex-col gap-8 px-6 sm:px-10 lg:flex-row lg:gap-12 lg:px-16">
                
                {/* LEFT COLUMN: Info & Requirements */}
                <div className="flex-1 space-y-12 min-w-0">
                  {/* Overview */}
                  <section>
                    <h2 className="mb-4 text-xl font-bold text-white">About the Game</h2>
                    <p className="leading-relaxed text-slate-300 sm:text-lg">
                      {detailedGame.description}
                    </p>
                  </section>

                  {/* Screenshots Placeholder Carousel */}
                  <section>
                    <h2 className="mb-4 text-xl font-bold text-white">Gallery</h2>
                    <div className="flex gap-4 overflow-x-auto pb-4 snap-x snap-mandatory hide-scrollbar">
                      {detailedGame.screenshots && detailedGame.screenshots.length > 0 ? (
                        detailedGame.screenshots.slice(0, 5).map((shot, i) => {
                          const shotUrl = typeof shot === 'string' ? shot : shot.path_full;
                          return (
                          <div
                            key={`shot-${i}`}
                            className="relative aspect-video w-[280px] shrink-0 snap-center overflow-hidden rounded-xl border border-slate-800 bg-slate-900 sm:w-[400px]"
                          >
                            <img
                              src={shotUrl}
                              alt={`${detailedGame.name || detailedGame.title} screenshot ${i}`}
                              className="h-full w-full object-cover"
                            />
                          </div>
                          );
                        })
                      ) : (
                        [1, 2, 3].map((i) => (
                          <div
                            key={`shot-${i}`}
                            className="relative aspect-video w-[280px] shrink-0 snap-center overflow-hidden rounded-xl border border-slate-800 bg-slate-900 sm:w-[400px]"
                          >
                            <img
                              src={detailedGame.header_image || detailedGame.image}
                              alt={`${detailedGame.name || detailedGame.title} screenshot ${i}`}
                              className="h-full w-full object-cover"
                              style={{
                                filter: `hue-rotate(${i * 45}deg) brightness(${1 - i * 0.1}) saturate(${1 + i * 0.2})`,
                                transform: `scale(${1 + i * 0.1})`,
                              }}
                            />
                            <div className="absolute inset-0 grid place-items-center bg-black/20">
                              <Play className="h-10 w-10 text-white/50" />
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </section>

                  {/* System Requirements */}
                  <section>
                    <h2 className="mb-6 text-xl font-bold text-white">System Requirements</h2>
                    
                    <div className="grid gap-4 sm:gap-6 xl:grid-cols-2">
                      {/* Minimum */}
                      <div className="rounded-2xl border border-slate-800/60 bg-slate-900/30 p-5 sm:p-6">
                        <h3 className="mb-4 text-sm font-bold uppercase tracking-wider text-slate-400">
                          Minimum
                        </h3>
                        <ul className="space-y-4 text-sm">
                          <li className="flex gap-3 text-slate-300">
                            <Monitor className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                            <div>
                              <span className="block font-semibold text-white">Graphics</span>
                              {requirements.min.gpu}
                            </div>
                          </li>
                          <li className="flex gap-3 text-slate-300">
                            <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                            <div>
                              <span className="block font-semibold text-white">Processor</span>
                              {requirements.min.cpu}
                            </div>
                          </li>
                          <li className="flex gap-3 text-slate-300">
                            <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                            <div>
                              <span className="block font-semibold text-white">Memory</span>
                              {requirements.min.ram} RAM
                            </div>
                          </li>
                          <li className="flex gap-3 text-slate-300">
                            <HardDrive className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                            <div>
                              <span className="block font-semibold text-white">Storage</span>
                              {requirements.min.storage}
                            </div>
                          </li>
                        </ul>
                      </div>

                      {/* Recommended */}
                      <div className="rounded-2xl border border-slate-800/60 bg-slate-900/30 p-5 sm:p-6">
                        <h3 className="mb-4 text-sm font-bold uppercase tracking-wider text-slate-400">
                          Recommended
                        </h3>
                        <ul className="space-y-4 text-sm">
                          <li className="flex gap-3 text-slate-300">
                            <Monitor className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
                            <div>
                              <span className="block font-semibold text-white">Graphics</span>
                              {requirements.rec.gpu}
                            </div>
                          </li>
                          <li className="flex gap-3 text-slate-300">
                            <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
                            <div>
                              <span className="block font-semibold text-white">Processor</span>
                              {requirements.rec.cpu}
                            </div>
                          </li>
                          <li className="flex gap-3 text-slate-300">
                            <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
                            <div>
                              <span className="block font-semibold text-white">Memory</span>
                              {requirements.rec.ram} RAM
                            </div>
                          </li>
                          <li className="flex gap-3 text-slate-300">
                            <HardDrive className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
                            <div>
                              <span className="block font-semibold text-white">Storage</span>
                              {requirements.rec.storage}
                            </div>
                          </li>
                        </ul>
                      </div>
                    </div>
                  </section>

                  {/* RigCheck Detailed Analysis & Reasoning Panel */}
                  {detailedGame.compatibility && (
                    <section className="rounded-2xl border border-cyan-400/20 bg-cyan-950/5 p-5 sm:p-6 space-y-6">
                      <div className="flex items-center gap-3">
                        <Gamepad2 className="h-5 w-5 text-cyan-400" />
                        <h2 className="text-xl font-bold text-white">RigCheck Analysis</h2>
                      </div>

                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-4">
                          <span className="block text-xs text-slate-500 font-bold uppercase">Estimated FPS</span>
                          <span className="text-lg font-black text-white">{detailedGame.compatibility.estimated_fps} FPS</span>
                        </div>
                        <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-4">
                          <span className="block text-xs text-slate-500 font-bold uppercase">Expected Settings</span>
                          <span className="text-lg font-black text-white">{detailedGame.compatibility.expected_settings}</span>
                        </div>
                      </div>

                      <div className="grid gap-6 sm:grid-cols-2">
                        <div className="space-y-4">
                          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-400">GPU & CPU Analysis</h3>
                          <ul className="space-y-3 text-sm">
                            <li className="flex justify-between items-center bg-slate-950/20 p-2.5 rounded-lg border border-slate-800">
                              <span className="text-slate-300 font-medium">GPU Status</span>
                              <span className={`font-semibold ${getComponentStatusColor('gpu', detailedGame.compatibility.gpu)}`}>
                                {getComponentStatusLabel('gpu', detailedGame.compatibility.gpu)}
                              </span>
                            </li>
                            <li className="flex justify-between items-center bg-slate-950/20 p-2.5 rounded-lg border border-slate-800">
                              <span className="text-slate-300 font-medium">CPU Status</span>
                              <span className={`font-semibold ${getComponentStatusColor('cpu', detailedGame.compatibility.cpu)}`}>
                                {getComponentStatusLabel('cpu', detailedGame.compatibility.cpu)}
                              </span>
                            </li>
                          </ul>
                        </div>

                        <div className="space-y-4">
                          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-400">RAM & Storage Analysis</h3>
                          <ul className="space-y-3 text-sm">
                            <li className="flex justify-between items-center bg-slate-950/20 p-2.5 rounded-lg border border-slate-800">
                              <span className="text-slate-300 font-medium">RAM Status</span>
                              <span className={`font-semibold ${getComponentStatusColor('ram', detailedGame.compatibility.ram)}`}>
                                {getComponentStatusLabel('ram', detailedGame.compatibility.ram)}
                              </span>
                            </li>
                            <li className="flex justify-between items-center bg-slate-950/20 p-2.5 rounded-lg border border-slate-800">
                              <span className="text-slate-300 font-medium">Storage Status</span>
                              <span className={`font-semibold ${getComponentStatusColor('storage', detailedGame.compatibility.storage)}`}>
                                {getComponentStatusLabel('storage', detailedGame.compatibility.storage)}
                              </span>
                            </li>
                          </ul>
                        </div>
                      </div>

                      {/* Reasoning Panel */}
                      <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-5 space-y-3">
                        <h3 className="text-sm font-bold uppercase tracking-wider text-cyan-400">Reasoning Panel</h3>
                        <div className="space-y-2 text-sm text-slate-300 leading-relaxed">
                          <div>• {getReasoningLine('gpu', detailedGame.compatibility.gpu)}</div>
                          <div>• {getReasoningLine('cpu', detailedGame.compatibility.cpu)}</div>
                          <div>• {getReasoningLine('ram', detailedGame.compatibility.ram)}</div>
                          <div>• {getReasoningLine('storage', detailedGame.compatibility.storage)}</div>
                        </div>
                      </div>
                    </section>
                  )}

                  {/* ── Community Ratings & Public Reviews (Phase 2 Stage 2C) ── */}
                  <div id="community-reviews-section">
                    {appid && <ReviewSection appid={appid} />}
                  </div>
                </div>

                {/* RIGHT COLUMN: Sidebar (RigCheck & Store) */}
                <div className="w-full shrink-0 space-y-6 lg:w-[320px] xl:w-[340px]">
                  
                  {/* RigCheck Compatibility Card */}
                  <div className="overflow-hidden rounded-2xl border border-cyan-400/20 bg-gradient-to-b from-cyan-950/40 to-slate-900/40 p-6 shadow-xl backdrop-blur-xl">
                    <div className="mb-6 flex items-center gap-3">
                      <div className="grid h-10 w-10 place-items-center rounded-xl bg-cyan-400/10">
                        <Gamepad2 className="h-5 w-5 text-cyan-400" />
                      </div>
                      <h3 className="font-black text-white">RigCheck Analysis</h3>
                    </div>

                    {fit ? <div className="mb-6">
                      <p className="font-semibold text-cyan-300">{active.name}</p>
                      <RigCompatibility fit={fit} />
                      {fit.estimated_fps && <p className="text-xs">Estimated {fit.estimated_fps} FPS at {fit.expected_settings} settings</p>}
                    </div> : (<div className="mb-6 text-center">
                      <div className="text-sm font-medium text-slate-400">Compatibility Score</div>
                      <div className="mt-1 flex items-baseline justify-center gap-1 font-black text-slate-500">
                        <span className="text-4xl text-white">
                          {detailedGame.compatibility ? detailedGame.compatibility.compatibility_pct : "--"}
                        </span>
                        <span className="text-xl">/100</span>
                      </div>
                      <p className="mt-2 text-xs text-slate-400">
                        {detailedGame.compatibility ? "Calculated via active diagnostic" : "Run diagnostic to calculate"}
                      </p>
                    </div>)}
                    <button
                      type="button"
                      onClick={() => {
                        onClose(); // Close this modal first
                        onOpenDiagnostic(); // Then open the RigCheck tool
                      }}
                      className="group flex w-full items-center justify-center gap-2 rounded-xl bg-cyan-400 px-4 py-3.5 text-sm font-bold text-slate-950 transition-all hover:bg-cyan-300 active:scale-95"
                    >
                      {detailedGame.compatibility ? "Re-Run PC Diagnostic" : "Analyze My PC"}
                      <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
                    </button>
                  </div>

                  {/* Available On */}
                  <div className="rounded-2xl border border-slate-800/60 bg-slate-900/30 p-6">
                    <h3 className="mb-4 text-sm font-bold text-slate-400">Available On</h3>
                    <div className="space-y-3">
                      {(detailedGame.appid || detailedGame.steamAppId) && (
                        <a
                          href={`https://store.steampowered.com/app/${detailedGame.appid || detailedGame.steamAppId}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex w-full items-center justify-between rounded-xl border border-white/5 bg-white/5 px-4 py-3 text-sm font-medium text-slate-300 transition-colors hover:bg-white/10"
                        >
                          Steam
                          <Download className="h-4 w-4 opacity-50" />
                        </a>
                      )}
                    </div>
                  </div>

                  {/* Game Trailer */}
                  <div className="rounded-2xl border border-slate-800/60 bg-slate-900/30 p-6">
                    <h3 className="mb-4 text-sm font-bold text-slate-400">Game Trailer</h3>
                    <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-950 flex flex-col items-center justify-center text-slate-500">
                      {detailedGame.trailers && detailedGame.trailers.length > 0 ? (
                        <TrailerPlayer trailer={detailedGame.trailers[0]} />
                      ) : (
                        <>
                          <Play className="mb-2 h-8 w-8 opacity-20" />
                          <span className="text-xs font-medium">No trailer available.</span>
                        </>
                      )}
                    </div>
                  </div>

                </div>

              </div>
              </motion.div>
            </AnimatePresence>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export default memo(GameDetailModal);
