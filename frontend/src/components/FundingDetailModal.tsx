import type { FundingDetail } from "@/lib/fundingApi";

export default function FundingDetailModal({
  detail,
  loading,
  onClose,
}: {
  detail: FundingDetail | null;
  loading: boolean;
  onClose: () => void;
}) {
  if (!detail && !loading) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
      <div className="bg-parchment rounded-2xl shadow-2xl max-w-2xl w-full max-h-[90vh] overflow-hidden border border-beige flex flex-col">
        <div className="px-5 py-4 border-b border-beige flex items-start justify-between gap-3 bg-emerald-50/80">
          <div>
            <p className="text-[10px] uppercase tracking-wide text-emerald-800 font-semibold">
              Levées de fonds
            </p>
            <h2 className="font-bold text-lg text-ink">{detail?.company_name || "…"}</h2>
            <p className="text-sm text-stone">{detail?.job_title}</p>
          </div>
          <button type="button" onClick={onClose} className="text-stone hover:text-ink text-2xl leading-none">
            ×
          </button>
        </div>

        <div className="overflow-y-auto px-5 py-4 space-y-4 flex-1">
          {loading && (
            <div className="flex items-center gap-2 text-sm text-stone py-8 justify-center">
              <span className="animate-spin w-5 h-5 border-2 border-emerald-500 border-t-transparent rounded-full" />
              Recherche web + IA en cours…
            </div>
          )}

          {detail && !loading && (
            <>
              <div className="flex flex-wrap gap-2">
                {detail.recent_funding && (
                  <span className="px-2.5 py-1 rounded-full bg-emerald-600 text-white text-[10px] font-bold uppercase">
                    Levée récente
                  </span>
                )}
                {detail.last_funding_label && (
                  <span className="px-2.5 py-1 rounded-lg bg-white border border-emerald-200 text-sm font-semibold text-emerald-950">
                    {detail.last_funding_label}
                  </span>
                )}
              </div>

              {detail.funding_summary && (
                <p className="text-sm text-ink leading-relaxed bg-white/80 rounded-xl border border-emerald-100 px-4 py-3">
                  {detail.funding_summary}
                </p>
              )}

              {detail.rounds.length > 0 ? (
                <ol className="space-y-3 border-l-2 border-emerald-300 pl-4">
                  {detail.rounds.map((round, idx) => (
                    <li key={`${round.round_type}-${round.year}-${idx}`}>
                      <div className="font-semibold text-ink">
                        {round.year && <span className="text-emerald-800 mr-2">{round.year}</span>}
                        {[round.round_type, round.amount].filter(Boolean).join(" · ")}
                      </div>
                      {round.investors.length > 0 && (
                        <p className="text-xs text-stone mt-1">
                          Investisseurs : {round.investors.join(", ")}
                        </p>
                      )}
                      {round.notes && <p className="text-xs text-stone mt-0.5">{round.notes}</p>}
                      {round.source_url && (
                        <a
                          href={round.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[11px] text-emerald-700 hover:underline"
                        >
                          Source
                        </a>
                      )}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-sm text-stone italic text-center py-6">
                  Aucune levée structurée — lancez une recherche.
                </p>
              )}

              {detail.sources.length > 0 && (
                <div>
                  <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">
                    Sources web
                  </p>
                  <ul className="space-y-1">
                    {detail.sources.slice(0, 6).map((url) => (
                      <li key={url}>
                        <a
                          href={url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs text-blue-600 hover:underline truncate block"
                        >
                          {url}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
