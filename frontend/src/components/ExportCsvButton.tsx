import { buildOutreachExportUrl } from "@/lib/api";
import { useState } from "react";

export type ExportFilterParams = {
  q?: string;
  min_score?: number;
  tech_job_only?: boolean;
  non_tech_company_only?: boolean;
  source?: string;
  posted_days?: number;
  min_employees?: number;
  has_email?: boolean;
  has_contact?: boolean;
  unique_person?: boolean;
  rich_only?: boolean;
};

export default function ExportCsvButton({
  filters,
  disabled,
  variant = "default",
}: {
  filters: ExportFilterParams;
  disabled?: boolean;
  variant?: "default" | "rich";
}) {
  const [loading, setLoading] = useState(false);
  const rich = variant === "rich";

  const handleExport = async () => {
    setLoading(true);
    try {
      const url = buildOutreachExportUrl({
        ...filters,
        rich_only: rich ? true : filters.rich_only,
      });
      const res = await fetch(url);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Export failed (${res.status})`);
      }
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      const date = new Date().toISOString().split("T")[0];
      a.download = rich ? `outreach_complets_${date}.csv` : `outreach_contacts_${date}.csv`;
      a.click();
      URL.revokeObjectURL(blobUrl);
    } catch (e) {
      alert(e instanceof Error ? e.message : "Erreur export CSV");
    } finally {
      setLoading(false);
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleExport()}
      disabled={disabled || loading}
      title={
        rich
          ? "Exporte uniquement les leads complets : téléphone, email, nom, LinkedIn, synthèses…"
          : "Exporte les contacts (Hunter email + localisation IA + synthèses voir plus)"
      }
      className={
        rich
          ? "px-3 py-2 text-xs font-bold text-white bg-emerald-700 border border-emerald-800 rounded-lg hover:bg-emerald-800 disabled:opacity-40 shadow-sm"
          : "px-3 py-2 text-xs font-semibold text-ink bg-parchment border border-beige rounded-lg hover:bg-pebble disabled:opacity-40 shadow-sm"
      }
    >
      {loading
        ? rich
          ? "Enrichissement + export…"
          : "Hunter + export…"
        : rich
          ? "Export CSV complets (tél.)"
          : "Export CSV contacts"}
    </button>
  );
}
