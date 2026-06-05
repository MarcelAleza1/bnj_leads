import { formatContactName, formatContactTitle, sanitizeContactName, stripListMarker } from "@/lib/contacts";
import type { DecisionMakerIntel } from "@/lib/api";

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? "")
    .join("");
}

const AVATAR_GRADIENTS = [
  "from-violet-500 to-indigo-600",
  "from-orange-500 to-rose-500",
  "from-emerald-500 to-teal-600",
  "from-blue-500 to-cyan-500",
  "from-amber-500 to-orange-600",
];

export default function DecisionMakerCard({
  person,
  companyName,
  index,
}: {
  person: DecisionMakerIntel;
  companyName: string;
  index: number;
}) {
  const gradient = AVATAR_GRADIENTS[index % AVATAR_GRADIENTS.length];
  const hasCoords = Boolean(person.email || person.linkedin_url);

  return (
    <article className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden hover:shadow-md transition-shadow">
      <div className={`h-1.5 bg-gradient-to-r ${gradient}`} />
      <div className="p-4 space-y-4">
        <div className="flex items-start gap-3">
          <div
            className={`shrink-0 w-12 h-12 rounded-xl bg-gradient-to-br ${gradient} flex items-center justify-center text-white font-bold text-sm shadow-inner`}
          >
            {initials(person.full_name)}
          </div>
          <div className="min-w-0 flex-1">
            <h4 className="font-bold text-ink leading-snug">{formatContactName(person.full_name)}</h4>
            <p className="text-xs text-stone mt-0.5 leading-relaxed">
              {formatContactTitle(person.job_title, companyName) || "Décisionnaire"}
            </p>
            {person.confidence > 0 && (
              <span className="inline-block mt-1.5 text-[10px] font-mono uppercase tracking-wide text-stone/80">
                Confiance {person.confidence}%
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {person.email ? (
            <a
              href={`mailto:${person.email}`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-emerald-50 text-emerald-800 text-xs font-semibold border border-emerald-200 hover:bg-emerald-100 transition-colors"
            >
              <span aria-hidden>✉</span>
              {person.email}
            </a>
          ) : (
            <span className="inline-flex px-3 py-1.5 rounded-full bg-slate-50 text-slate-400 text-xs border border-slate-200">
              Email non trouvé
            </span>
          )}
          {person.linkedin_url ? (
            <a
              href={person.linkedin_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#0A66C2]/10 text-[#0A66C2] text-xs font-semibold border border-[#0A66C2]/25 hover:bg-[#0A66C2]/15 transition-colors"
            >
              LinkedIn →
            </a>
          ) : (
            <span className="inline-flex px-3 py-1.5 rounded-full bg-slate-50 text-slate-400 text-xs border border-slate-200">
              LinkedIn non trouvé
            </span>
          )}
        </div>

        {person.readable_profile ? (
          <div className="rounded-xl bg-slate-50 border border-slate-100 px-3 py-2.5">
            <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-1">Profil IA</p>
            <p className="text-sm text-ink/90 leading-relaxed">{person.readable_profile}</p>
          </div>
        ) : person.bio_summary ? (
          <p className="text-sm text-ink/85 leading-relaxed border-l-2 border-slate-200 pl-3">{person.bio_summary}</p>
        ) : null}

        {(person.preferences?.length ?? 0) > 0 && (
          <div>
            <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Préférences & centres d&apos;intérêt</p>
            <div className="flex flex-wrap gap-1.5">
              {person.preferences!.map((pref) => (
                <span
                  key={pref}
                  className="px-2.5 py-1 rounded-full bg-violet-50 text-violet-900 text-xs font-medium border border-violet-100"
                >
                  {pref}
                </span>
              ))}
            </div>
          </div>
        )}

        {(person.close_contacts?.length ?? 0) > 0 && (
          <div>
            <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Entourage proche</p>
            <ul className="space-y-1.5">
              {person.close_contacts!.map((contact) => (
                <li
                  key={contact}
                  className="text-xs text-ink bg-slate-50/80 rounded-lg px-2.5 py-2 border border-slate-100"
                >
                  {sanitizeContactName(stripListMarker(contact))}
                </li>
              ))}
            </ul>
          </div>
        )}

        {(person.network_mentions?.length ?? 0) > 0 && (
          <div>
            <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">
              Réseau cité (sources publiques)
            </p>
            <ul className="space-y-1.5">
              {person.network_mentions!.map((mention) => (
                <li
                  key={mention}
                  className="text-xs text-ink bg-rose-50/60 rounded-lg px-2.5 py-2 border border-rose-100"
                >
                  {sanitizeContactName(stripListMarker(mention))}
                </li>
              ))}
            </ul>
          </div>
        )}

        {!hasCoords && !person.readable_profile && !person.bio_summary && (person.preferences?.length ?? 0) === 0 && (
          <p className="text-xs text-stone italic">Profil limité — enrichissez via le site entreprise ou ré-enrichissement.</p>
        )}
      </div>
    </article>
  );
}
