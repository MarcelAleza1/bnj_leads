import type { ScanStatus } from "@/lib/api";
import { useEffect, useRef, useState } from "react";

type ScanPhase = "scanning" | "done" | "error";

interface Props {
  visible: boolean;
  minimized: boolean;
  label: string;
  status: ScanStatus | null;
  onClose: () => void;
  onMinimize: (minimized: boolean) => void;
}

function progressLabel(stats: Record<string, number | string> | undefined): string {
  if (!stats) return "";
  const done = Number(stats.jobs_processed ?? 0);
  const total = Number(stats.total_jobs ?? 0);
  const phase = stats.phase;
  if (phase === "scraping") return "Collecte Indeed / LinkedIn…";
  if (phase === "saving") return "Sauvegarde en base…";
  if (phase === "apollo" || phase === "apollo_enrich" || phase === "hunter_enrich" || phase === "kaspr_enrich") {
    return `${done}/${total} offres · ${stats.emails_found ?? 0} emails · ${stats.phones_found ?? 0} tél.`;
  }
  if (total > 0) {
    return `${done}/${total} offres · ${stats.emails_found ?? 0} emails site · ${stats.contacts_found ?? 0} contacts site`;
  }
  if (stats.jobs_found != null) return `${stats.jobs_found} offres collectées`;
  if (stats.new_jobs != null) return `${stats.new_jobs} nouvelles offres en base`;
  return "";
}

export default function ScanModal({
  visible,
  minimized,
  label,
  status,
  onClose,
  onMinimize,
}: Props) {
  const [elapsed, setElapsed] = useState(0);
  const logRef = useRef<HTMLDivElement>(null);
  const startRef = useRef(Date.now());

  const taskStatus = status?.status ?? "idle";
  const phase: ScanPhase =
    taskStatus === "running" ? "scanning" : taskStatus === "error" ? "error" : taskStatus === "done" ? "done" : "scanning";
  const messages = status?.messages ?? [];
  const stats = (status?.stats ?? {}) as Record<string, number | string>;

  useEffect(() => {
    if (!visible && !minimized) return;
    if (taskStatus === "running") {
      startRef.current = Date.now();
    }
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - startRef.current) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [visible, minimized, taskStatus]);

  useEffect(() => {
    if (messages.length) {
      logRef.current?.scrollTo({ top: logRef.current?.scrollHeight ?? 0, behavior: "smooth" });
    }
  }, [messages]);

  if (!visible && !minimized) return null;

  const mm = Math.floor(elapsed / 60)
    .toString()
    .padStart(2, "0");
  const ss = (elapsed % 60).toString().padStart(2, "0");
  const progress = progressLabel(stats);
  const totalJobs = Number(stats.total_jobs ?? 0);
  const jobsProcessed = Number(stats.jobs_processed ?? 0);
  const pct = totalJobs > 0 ? Math.min(100, Math.round((jobsProcessed / totalJobs) * 100)) : null;

  const summary =
    taskStatus === "done"
      ? `Terminé — ${stats.new_jobs ?? stats.jobs_found ?? 0} offre(s) · ${stats.contacts_found ?? 0} contacts · ${stats.emails_found ?? 0} emails`
      : status?.error || "";

  if (minimized) {
    return (
      <button
        type="button"
        onClick={() => onMinimize(false)}
        className="fixed bottom-4 right-4 z-50 flex flex-col items-start gap-0.5 px-4 py-2.5 rounded-xl bg-orange-500 text-white text-xs font-bold shadow-lg hover:bg-orange-600 max-w-xs text-left"
      >
        <span className="flex items-center gap-2">
          {phase === "scanning" && (
            <span className="animate-spin w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full shrink-0" />
          )}
          {phase === "scanning" ? label : "Traitement terminé"}
        </span>
        {phase === "scanning" && (
          <span className="text-[10px] font-mono opacity-90 truncate w-full">
            {mm}:{ss}{progress ? ` · ${progress}` : ""}
          </span>
        )}
      </button>
    );
  }

  return (
    <div className="fixed bottom-4 right-4 z-50 w-full max-w-md">
      <div className="bg-parchment rounded-2xl shadow-2xl flex flex-col border border-beige overflow-hidden">
        <div className="px-4 py-3 border-b border-beige flex items-center justify-between bg-gradient-to-r from-parchment to-pebble">
          <div className="flex items-center gap-2 min-w-0">
            {phase === "scanning" && (
              <span className="animate-spin w-4 h-4 border-2 border-orange-400 border-t-transparent rounded-full shrink-0" />
            )}
            {phase === "done" && <span className="text-forest shrink-0">✓</span>}
            {phase === "error" && <span className="text-red-600 shrink-0">!</span>}
            <div className="min-w-0">
              <h2 className="font-bold text-ink text-xs truncate">
                {phase === "scanning" ? `${label}` : phase === "done" ? "Terminé" : "Erreur"}
              </h2>
              {phase === "scanning" && (
                <p className="text-[10px] text-stone font-mono truncate">
                  {mm}:{ss}{progress ? ` · ${progress}` : ""}
                </p>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            {phase === "scanning" && (
              <button
                type="button"
                onClick={() => onMinimize(true)}
                className="text-[10px] px-2 py-1 rounded border border-beige text-stone hover:bg-pebble"
              >
                Réduire
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="text-stone hover:text-ink text-lg leading-none px-2"
              title="Fermer (le traitement continue)"
            >
              ×
            </button>
          </div>
        </div>

        {phase === "scanning" && (
          <div className="px-4 py-2 bg-pebble border-b border-beige">
            {pct != null ? (
              <div className="h-1.5 bg-beige rounded-full overflow-hidden mb-1">
                <div className="h-full bg-orange-500 transition-all duration-300" style={{ width: `${pct}%` }} />
              </div>
            ) : (
              <div className="h-1.5 bg-beige rounded-full overflow-hidden mb-1 animate-pulse">
                <div className="h-full bg-orange-400/60 w-1/3" />
              </div>
            )}
            <p className="text-[10px] text-stone">Tableau mis à jour tous les 5 contacts enregistrés.</p>
          </div>
        )}

        <div
          ref={logRef}
          className="overflow-y-auto max-h-48 px-4 py-2 font-mono text-[11px] text-ink/80 space-y-0.5 bg-slate-50/80"
        >
          {messages.slice(-40).map((m, i) => (
            <div key={`${i}-${m.slice(0, 16)}`} className="leading-4 truncate" title={m}>
              {m}
            </div>
          ))}
        </div>

        {summary && phase !== "scanning" && (
          <div
            className={`px-4 py-2 border-t border-beige text-xs font-semibold ${
              phase === "error" ? "bg-red-50 text-red-700" : "bg-emerald-50 text-forest"
            }`}
          >
            {summary}
          </div>
        )}
      </div>
    </div>
  );
}
