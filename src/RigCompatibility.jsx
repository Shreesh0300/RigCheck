import React from "react";

const colors = {
  comfortable: "text-emerald-300", playable: "text-amber-300",
  below: "text-rose-300", unknown: "text-slate-300",
};

export default function RigCompatibility({ fit, explanation }) {
  return <div className="space-y-1 px-3 py-2">
    <strong className={"text-xs " + colors[fit.state]}>{fit.label}</strong>
    <p className="text-xs leading-relaxed text-slate-400">{explanation || fit.reason}</p>
  </div>;
}
