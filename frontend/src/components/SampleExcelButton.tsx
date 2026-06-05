import { buildFilteredLeadsExportUrl, type FilteredExcelExportParams } from "@/lib/api";
import { useState } from "react";

export default function SampleExcelButton({
  filters,
  disabled,
}: {
  filters: FilteredExcelExportParams;
  disabled?: boolean;
}) {
  const [loading, setLoading] = useState(false);

  const handleDownload = async () => {
    setLoading(true);
    try {
      const res = await fetch(buildFilteredLeadsExportUrl(filters));
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Export échoué (${res.status})`);
      }
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      const date = new Date().toISOString().split("T")[0];
      a.download = `outreach_filtres_${date}.xlsx`;
      a.click();
      URL.revokeObjectURL(blobUrl);
    } catch (e) {
      alert(e instanceof Error ? e.message : "Erreur téléchargement Excel");
    } finally {
      setLoading(false);
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleDownload()}
      disabled={disabled || loading}
      title="Exporte en Excel toutes les offres correspondant aux filtres actifs (toutes pages, 23 colonnes)"
      className="px-3 py-2 text-xs font-semibold text-ink bg-white border border-beige rounded-lg hover:bg-pebble disabled:opacity-40 shadow-sm"
    >
      {loading ? "Excel…" : "Exporter Excel (filtres)"}
    </button>
  );
}
