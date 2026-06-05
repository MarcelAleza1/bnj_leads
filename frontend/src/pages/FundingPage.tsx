import FundingDetailModal from "@/components/FundingDetailModal";
import {
  buildFundingExportUrl,
  fetchFundingDetail,
  fetchFundingLeads,
  fetchFundingStats,
  researchFunding,
  type FundingDetail,
  type FundingLead,
  type FundingStats,
} from "@/lib/fundingApi";
import { useCallback, useEffect, useState } from "react";

const PAGE_SIZE = 15;

export default function FundingPage() {
  const [leads, setLeads] = useState<FundingLead[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [recentOnly, setRecentOnly] = useState(false);
  const [hasDataFilter, setHasDataFilter] = useState<"all" | "yes" | "no">("all");
  const [stats, setStats] = useState<FundingStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [detail, setDetail] = useState<FundingDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [pending, setPending] = useState<Record<string, boolean>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, st] = await Promise.all([
        fetchFundingLeads({
          page,
          page_size: PAGE_SIZE,
          q: query || undefined,
          recent_only: recentOnly,
          has_data: hasDataFilter === "yes" ? true : hasDataFilter === "no" ? false : undefined,
        }),
        fetchFundingStats(),
      ]);
      setLeads(list.items);
      setTotal(list.total);
      setStats(st);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur chargement");
      setLeads([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [page, query, recentOnly, hasDataFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const runResearch = async (lead: FundingLead) => {
    setPending((p) => ({ ...p, [lead.job_id]: true }));
    setDetailLoading(true);
    setDetail(null);
    try {
      const result = await researchFunding(lead.job_id);
      if (result.detail) setDetail(result.detail);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur recherche");
    } finally {
      setPending((p) => ({ ...p, [lead.job_id]: false }));
      setDetailLoading(false);
    }
  };

  const openDetail = async (lead: FundingLead) => {
    setDetailLoading(true);
    setDetail(null);
    try {
      const d = await fetchFundingDetail(lead.job_id);
      setDetail(d);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur détail");
    } finally {
      setDetailLoading(false);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const url = buildFundingExportUrl({
        q: query || undefined,
        recent_only: recentOnly,
        has_data: hasDataFilter === "yes" ? true : hasDataFilter === "no" ? false : undefined,
      });
      const res = await fetch(url);
      if (!res.ok) throw new Error("Export échoué");
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = `funding_${new Date().toISOString().split("T")[0]}.csv`;
      a.click();
      URL.revokeObjectURL(blobUrl);
    } catch (e) {
      alert(e instanceof Error ? e.message : "Erreur export");
    } finally {
      setExporting(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[10px] font-mono uppercase tracking-[0.12em] text-stone mb-1">Machine à Lead</p>
          <h1 className="text-2xl md:text-3xl font-bold text-ink tracking-tight">Levées de fonds</h1>
          <p className="text-sm text-stone mt-1 max-w-xl">
            Recherche web + IA · Seed, Série A/B · investisseurs · montants
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleExport()}
          disabled={exporting}
          className="px-3 py-2 text-xs font-semibold text-ink bg-parchment border border-beige rounded-lg hover:bg-pebble disabled:opacity-40"
        >
          {exporting ? "Export…" : "Export CSV levées"}
        </button>
      </div>

      {stats && (
        <div className="flex flex-wrap gap-2">
          <StatPill label="Entreprises" value={stats.total_companies} />
          <StatPill label="Avec levée identifiée" value={stats.with_funding_data} accent="emerald" />
          <StatPill label="Levée récente (&lt;18 mois)" value={stats.with_recent_funding} accent="gold" />
        </div>
      )}

      <div className="flex flex-wrap gap-2 items-center">
        <input
          type="search"
          placeholder="Entreprise, poste…"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setPage(1);
          }}
          className="px-3 py-2 rounded-lg border border-beige bg-white text-sm min-w-[200px]"
        />
        <select
          value={hasDataFilter}
          onChange={(e) => {
            setHasDataFilter(e.target.value as "all" | "yes" | "no");
            setPage(1);
          }}
          className="px-3 py-2 rounded-lg border border-beige bg-white text-sm"
        >
          <option value="all">Toutes</option>
          <option value="yes">Avec données levée</option>
          <option value="no">Sans recherche</option>
        </select>
        <label className="flex items-center gap-2 text-sm text-stone cursor-pointer">
          <input
            type="checkbox"
            checked={recentOnly}
            onChange={(e) => {
              setRecentOnly(e.target.checked);
              setPage(1);
            }}
          />
          Levée récente uniquement
        </label>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 text-red-700 px-4 py-3 text-sm">{error}</div>
      )}

      <div className="rounded-xl border border-beige bg-parchment overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-sm min-w-[900px]">
            <thead>
              <tr className="text-[10px] text-stone uppercase border-b border-beige bg-pebble">
                <th className="px-4 py-3 text-left font-semibold">Entreprise</th>
                <th className="px-4 py-3 text-left font-semibold">Poste</th>
                <th className="px-4 py-3 text-left font-semibold">Levée</th>
                <th className="px-4 py-3 text-left font-semibold">Tours</th>
                <th className="px-4 py-3 text-left font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading && leads.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-16 text-center text-stone">
                    Chargement…
                  </td>
                </tr>
              ) : leads.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-16 text-center text-stone">
                    Aucun résultat — lancez une recherche sur une ligne.
                  </td>
                </tr>
              ) : (
                leads.map((lead) => (
                  <tr key={lead.job_id} className="border-b border-beige/80 hover:bg-pebble/60 align-top">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-ink">{lead.company_name}</div>
                      {lead.recent_funding && (
                        <span className="inline-block mt-1 px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-[10px] font-bold">
                          Récente
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="text-ink">{lead.job_title}</div>
                      <div className="text-xs text-stone">{lead.location}</div>
                    </td>
                    <td className="px-4 py-3 text-ink">
                      {lead.funding_summary || lead.last_funding_label || "—"}
                    </td>
                    <td className="px-4 py-3">{lead.rounds_count || "—"}</td>
                    <td className="px-4 py-3 space-x-2">
                      <button
                        type="button"
                        disabled={pending[lead.job_id]}
                        onClick={() => void runResearch(lead)}
                        className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-[11px] font-bold hover:bg-emerald-700 disabled:opacity-50"
                      >
                        {pending[lead.job_id] ? "…" : "Rechercher"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void openDetail(lead)}
                        className="px-2.5 py-1 rounded-lg border border-beige bg-white text-[11px] font-semibold hover:bg-pebble"
                      >
                        Détail
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="flex items-center justify-between text-sm text-stone">
        <span>
          {total} entreprise(s) · page {page}/{totalPages}
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="px-3 py-1 rounded border border-beige disabled:opacity-40"
          >
            Préc.
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="px-3 py-1 rounded border border-beige disabled:opacity-40"
          >
            Suiv.
          </button>
        </div>
      </div>

      {(detail !== null || detailLoading) && (
        <FundingDetailModal
          detail={detail}
          loading={detailLoading}
          onClose={() => {
            setDetail(null);
            setDetailLoading(false);
          }}
        />
      )}
    </div>
  );
}

function StatPill({
  label,
  value,
  accent,
}: {
  label: string;
  value: number;
  accent?: "emerald" | "gold";
}) {
  const cls =
    accent === "emerald"
      ? "bg-emerald-50 border-emerald-200 text-emerald-900"
      : accent === "gold"
        ? "bg-amber-50 border-amber-200 text-amber-900"
        : "bg-white border-beige text-ink";
  return (
    <div className={`rounded-lg border px-3 py-2 ${cls}`}>
      <div className="text-[10px] uppercase tracking-wide opacity-80">{label}</div>
      <div className="text-lg font-bold">{value}</div>
    </div>
  );
}
