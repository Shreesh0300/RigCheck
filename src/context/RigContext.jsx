import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { requestRigs } from "../services/rigService.js";

const RigContext = createContext(null);
export const useRigs = () => useContext(RigContext);
const empty = { profiles: [], active_id: null, default_id: null, revision: 0 };

export function RigProvider({ owner, children }) {
  const [state, setState] = useState(empty);
  const [loading, setLoading] = useState(Boolean(owner));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const channel = useRef(null);
  const pending = useRef(Promise.resolve());
  const live = useRef(true);
  const draft = useRef({});

  const accept = useCallback(next => {
    if (live.current) setState(old => next.revision >= old.revision ? next : old);
  }, []);
  const reload = useCallback(async () => {
    if (!owner) return;
    try {
      accept(await requestRigs());
      if (live.current) setError("");
    } catch (e) {
      if (live.current) setError(e.message);
    } finally {
      if (live.current) setLoading(false);
    }
  }, [owner, accept]);

  useEffect(() => {
    live.current = true;
    if (!owner) return;
    reload();
    const bus = typeof BroadcastChannel === "function" ? new BroadcastChannel("rigcheck-rigs-" + owner) : null;
    channel.current = bus;
    if (bus) bus.onmessage = reload;
    window.addEventListener("focus", reload);
    return () => {
      live.current = false;
      bus?.close();
      channel.current = null;
      window.removeEventListener("focus", reload);
    };
  }, [reload, owner]);

  function change(method, path, body) {
    setBusy(true);
    setError("");
    const job = pending.current.then(async () => {
      if (!live.current) return false;
      try {
        accept(await requestRigs(method, path, body));
        channel.current?.postMessage("changed");
        return true;
      } catch (e) {
        await reload();
        if (live.current) setError(e.message);
        return false;
      }
    });
    pending.current = job;
    job.finally(() => { if (live.current && pending.current === job) setBusy(false); });
    return job;
  }
  const active = state.profiles.find(p => p.profile_id === state.active_id);
  return <RigContext.Provider value={{ ...state, active, loading, busy, error, reload, change, draft }}>
    {children}
  </RigContext.Provider>;
}
