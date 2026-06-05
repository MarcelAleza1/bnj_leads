import { formatContactName } from "@/lib/contacts";
import { useState } from "react";

const LINKEDIN_LIMIT = 300;

interface Props {
  open: boolean;
  message: string;
  profileUrl: string;
  contactName?: string;
  companyName?: string;
  jobTitle?: string;
  onMessageChange: (message: string) => void;
  onClose: () => void;
}

export default function LinkedInComposerModal({
  open,
  message,
  profileUrl,
  contactName = "",
  companyName = "",
  jobTitle = "",
  onMessageChange,
  onClose,
}: Props) {
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const chars = message.length;
  const overLimit = chars > LINKEDIN_LIMIT;
  const displayName = contactName ? formatContactName(contactName) : "Contact LinkedIn";

  const handleCopy = async () => {
    await navigator.clipboard.writeText(message);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  const handleOpenProfile = () => {
    void handleCopy();
    if (profileUrl) window.open(profileUrl, "_blank", "noopener,noreferrer");
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
      <div
        className="bg-white rounded-2xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200/80 flex flex-col max-h-[90vh]"
        role="dialog"
        aria-labelledby="linkedin-composer-title"
      >
        <div className="h-1.5 bg-gradient-to-r from-[#0A66C2] to-[#004182]" />

        <div className="px-5 pt-4 pb-3 border-b border-slate-100 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-1">
              <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-[#0A66C2] text-white text-xs font-bold">
                in
              </span>
              <p id="linkedin-composer-title" className="text-xs font-bold uppercase tracking-wide text-[#0A66C2]">
                Message LinkedIn
              </p>
            </div>
            <h2 className="font-bold text-lg text-ink leading-snug truncate">{displayName}</h2>
            {(companyName || jobTitle) && (
              <p className="text-xs text-stone mt-0.5 truncate">
                {[jobTitle, companyName].filter(Boolean).join(" · ")}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="shrink-0 w-8 h-8 rounded-lg hover:bg-slate-100 text-stone hover:text-ink text-xl leading-none flex items-center justify-center"
            aria-label="Fermer"
          >
            ×
          </button>
        </div>

        <div className="px-5 py-4 space-y-4 overflow-y-auto flex-1">
          <div className="rounded-xl border border-slate-200 bg-slate-50/50 p-3">
            <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Votre message</p>
            <textarea
              value={message}
              onChange={(e) => onMessageChange(e.target.value)}
              rows={7}
              className="w-full px-3 py-2.5 rounded-lg border border-slate-200 bg-white text-sm text-ink leading-relaxed resize-none focus:outline-none focus:ring-2 focus:ring-[#0A66C2]/30 focus:border-[#0A66C2]/50"
              placeholder="Rédigez votre message de prise de contact…"
            />
            <div className="flex items-center justify-between mt-2 text-xs">
              <span className="text-stone">Idéal pour une demande de connexion</span>
              <span className={`font-mono tabular-nums ${overLimit ? "text-red-600 font-semibold" : "text-stone"}`}>
                {chars}/{LINKEDIN_LIMIT}
              </span>
            </div>
            {overLimit && (
              <p className="text-xs text-red-600 mt-1">
                Message un peu long pour une note de connexion — raccourcissez si besoin.
              </p>
            )}
          </div>

          {profileUrl ? (
            <a
              href={profileUrl}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-2 text-xs text-[#0A66C2] hover:underline truncate"
            >
              <span className="shrink-0 w-4 h-4 rounded bg-[#0A66C2]/10 flex items-center justify-center text-[10px] font-bold">
                ↗
              </span>
              {profileUrl.replace(/^https?:\/\/(www\.)?/, "")}
            </a>
          ) : (
            <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              Aucun profil LinkedIn trouvé — copiez le message et contactez manuellement.
            </p>
          )}

          <ol className="text-xs text-stone space-y-1 list-decimal list-inside bg-[#0A66C2]/5 rounded-lg px-3 py-2.5 border border-[#0A66C2]/10">
            <li>Copiez le message</li>
            <li>Ouvrez le profil LinkedIn</li>
            <li>Collez dans « Ajouter une note »</li>
          </ol>
        </div>

        <div className="px-5 py-4 border-t border-slate-100 bg-slate-50/80 flex flex-wrap gap-2 justify-end">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className={`px-4 py-2.5 rounded-xl text-sm font-semibold border transition-all ${
              copied
                ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                : "bg-white text-ink border-slate-200 hover:bg-slate-50"
            }`}
          >
            {copied ? "Copié ✓" : "Copier le message"}
          </button>
          <button
            type="button"
            onClick={handleOpenProfile}
            disabled={!profileUrl}
            className="px-4 py-2.5 rounded-xl bg-[#0A66C2] text-white text-sm font-semibold hover:bg-[#004182] disabled:opacity-40 disabled:cursor-not-allowed shadow-sm transition-colors"
          >
            Copier + ouvrir profil
          </button>
        </div>
      </div>
    </div>
  );
}
