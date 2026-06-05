import DecisionMakerCard from "@/components/DecisionMakerCard";
import { fetchLeadIntel, type LeadIntel } from "@/lib/api";
import { sanitizeContactName, stripListMarker } from "@/lib/contacts";
import type { OutreachLead } from "@/types";
import { useEffect, useState } from "react";

interface Props {
  lead: OutreachLead | null;
  onClose: () => void;
  onContactsSaved?: () => void;
}

function InfoCell({ label, value }: { label: string; value?: string | number | null }) {
  if (value == null || value === "") return null;
  return (
    <div className="rounded-lg border border-beige bg-white/70 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wide text-stone font-semibold">{label}</div>
      <div className="text-sm text-ink font-medium mt-0.5">{value}</div>
    </div>
  );
}

function hasCompanyAnalysis(intel: LeadIntel): boolean {
  const a = intel.company_analysis;
  if (!a) {
    return Boolean(
      intel.job_brief ||
      intel.company_brief ||
      intel.mission_summary ||
      intel.intel_narrative
    );
  }
  return Boolean(
    intel.job_brief ||
    intel.company_brief ||
    intel.mission_summary ||
    a.employee_count_label ||
    a.employee_count ||
    a.founded_label ||
    a.founded_year ||
    a.industry ||
    a.sector ||
    a.headquarters ||
    (a.clients?.length ?? 0) > 0 ||
    (a.major_projects?.length ?? 0) > 0 ||
    (a.leadership_team?.length ?? 0) > 0 ||
    (a.key_phases?.length ?? 0) > 0 ||
    (a.key_facts?.length ?? 0) > 0 ||
    intel.intel_narrative ||
    a.ai_narrative ||
    (intel.decision_maker_titles?.length ?? 0) > 0
  );
}

export default function LeadDetailModal({ lead, onClose, onContactsSaved }: Props) {
  const [intel, setIntel] = useState<LeadIntel | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!lead?.id) return;
    setIntel(null);
    setError(null);
    setLoading(true);
    void fetchLeadIntel(lead.id)
      .then((data) => {
        setIntel(data);
        onContactsSaved?.();
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Erreur chargement"))
      .finally(() => setLoading(false));
  }, [lead?.id]);

  if (!lead) return null;

  const analysis = intel?.company_analysis;
  const employeeLabel =
    analysis?.employee_count_label ||
    (analysis?.employee_count ? `~${analysis.employee_count.toLocaleString("fr-FR")} collaborateurs` : null);
  const foundedLabel =
    analysis?.founded_label || (analysis?.founded_year ? String(analysis.founded_year) : null);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
      <div className="bg-parchment rounded-2xl shadow-2xl max-w-3xl w-full max-h-[90vh] overflow-hidden border border-beige flex flex-col">
        <div className="px-5 py-4 border-b border-beige flex items-start justify-between gap-3 bg-pebble/50">
          <div className="min-w-0">
            <p className="text-[10px] uppercase tracking-wide text-stone font-semibold">Détail lead</p>
            <h2 className="font-bold text-lg text-ink leading-snug">{lead.title}</h2>
            <p className="text-sm text-stone mt-0.5">{lead.company?.name || "—"}</p>
          </div>
          <button type="button" onClick={onClose} className="text-stone hover:text-ink text-2xl leading-none shrink-0">
            ×
          </button>
        </div>

        <div className="overflow-y-auto px-5 py-4 space-y-5 flex-1">
          {loading && (
            <div className="flex items-center gap-2 text-sm text-stone py-8 justify-center">
              <span className="animate-spin w-5 h-5 border-2 border-orange-400 border-t-transparent rounded-full" />
              Analyse web + Groq en cours… (30–60 s)
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 text-red-700 px-3 py-2 text-sm">{error}</div>
          )}

          {intel && !loading && (
            <>
              <section>
                <h3 className="text-xs font-bold uppercase tracking-wide text-stone mb-2">Description de l&apos;offre</h3>
                <p className="text-sm text-ink/90 whitespace-pre-wrap leading-relaxed">
                  {intel.job_description?.trim() || lead.description?.trim() || "Description non disponible."}
                </p>
              </section>

              <section className="rounded-xl border border-orange-200 bg-orange-50/40 p-4 space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-orange-900">Analyse IA — entreprise</h3>
                  {intel.lead_score != null && (
                    <span className="shrink-0 px-2.5 py-1 rounded-lg bg-white border border-orange-200 text-xs font-bold text-orange-900">
                      Score {intel.lead_score}/100
                    </span>
                  )}
                </div>

                {intel.website && (
                  <a
                    href={intel.website.startsWith("http") ? intel.website : `https://${intel.website}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-blue-600 hover:underline block truncate"
                  >
                    {intel.website}
                  </a>
                )}

                {!hasCompanyAnalysis(intel) ? (
                  <p className="text-sm text-stone italic">
                    Profil entreprise non disponible — site inaccessible ou contenu insuffisant.
                  </p>
                ) : (
                  <>
                    {(intel.job_brief || intel.company_brief) && (
                      <div className="rounded-xl bg-white/90 border border-orange-100 px-4 py-3 space-y-3">
                        {intel.job_brief && (
                          <div>
                            <p className="text-[10px] uppercase tracking-wide text-orange-800 font-semibold mb-1">
                              Le poste
                            </p>
                            <p className="text-sm text-ink leading-relaxed">{intel.job_brief}</p>
                          </div>
                        )}
                        {intel.company_brief && (
                          <div>
                            <p className="text-[10px] uppercase tracking-wide text-orange-800 font-semibold mb-1">
                              L&apos;entreprise
                            </p>
                            <p className="text-sm text-ink leading-relaxed">{intel.company_brief}</p>
                          </div>
                        )}
                      </div>
                    )}

                    <div className="grid grid-cols-2 gap-2">
                      <InfoCell label="Collaborateurs" value={employeeLabel} />
                      <InfoCell label="Création" value={foundedLabel} />
                      <InfoCell label="Secteur" value={analysis?.industry} />
                      <InfoCell label="Segment" value={analysis?.sector} />
                      <InfoCell label="Siège" value={analysis?.headquarters} />
                    </div>

                    {(analysis?.leadership_team?.length ?? 0) > 0 && (
                      <div>
                        <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Direction & boss</p>
                        <ul className="space-y-1.5">
                          {analysis!.leadership_team!.map((leader) => (
                            <li key={leader} className="text-sm text-ink bg-white/80 rounded-lg px-3 py-2 border border-beige">
                              {sanitizeContactName(stripListMarker(leader))}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {(analysis?.major_projects?.length ?? 0) > 0 && (
                      <div>
                        <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Projets majeurs</p>
                        <ul className="list-disc list-inside text-sm text-ink space-y-1">
                          {analysis!.major_projects!.map((project) => (
                            <li key={project}>{project}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {(analysis?.clients?.length ?? 0) > 0 && (
                      <div>
                        <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Clients & références</p>
                        <div className="flex flex-wrap gap-1.5">
                          {analysis!.clients!.map((client) => (
                            <span
                              key={client}
                              className="px-2 py-0.5 rounded-md bg-white text-ink text-xs border border-beige"
                            >
                              {client}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {(analysis?.key_phases?.length ?? 0) > 0 && (
                      <div>
                        <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Grandes phases</p>
                        <ol className="space-y-2 border-l-2 border-orange-200 pl-3">
                          {analysis!.key_phases!.map((phase) => (
                            <li key={`${phase.year}-${phase.title}`} className="text-sm">
                              <div className="font-semibold text-ink">
                                {phase.year && <span className="text-orange-800 mr-2">{phase.year}</span>}
                                {phase.title}
                              </div>
                              {phase.description && phase.description !== phase.title && (
                                <p className="text-xs text-stone mt-0.5 leading-relaxed">{phase.description}</p>
                              )}
                            </li>
                          ))}
                        </ol>
                      </div>
                    )}

                    {(analysis?.key_facts?.length ?? 0) > 0 && (
                      <div>
                        <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Informations clés</p>
                        <ul className="list-disc list-inside text-sm text-ink space-y-1">
                          {analysis!.key_facts!.map((fact) => (
                            <li key={fact}>{fact}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {(intel.decision_maker_titles?.length ?? 0) > 0 && (
                      <div>
                        <p className="text-[10px] uppercase tracking-wide text-stone font-semibold mb-2">Cibles suggérées</p>
                        <div className="flex flex-wrap gap-1.5">
                          {intel.decision_maker_titles!.map((t) => (
                            <span
                              key={t}
                              className="px-2 py-0.5 rounded-md bg-orange-100 text-orange-900 text-xs font-semibold border border-orange-200"
                            >
                              {t}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                )}
              </section>

              <section className="space-y-3">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wide text-stone mb-1">Décisionnaires</h3>
                  <p className="text-xs text-stone">
                    Site web, recherche en ligne publique et synthèse Groq.
                  </p>
                </div>
                {(intel.decision_makers?.length ?? 0) === 0 ? (
                  <p className="text-sm text-stone italic rounded-xl border border-dashed border-beige px-4 py-6 text-center">
                    Aucun décisionnaire identifié — lancez un ré-enrichissement ou vérifiez le site entreprise.
                  </p>
                ) : (
                  <div className="grid gap-4">
                    {intel.decision_makers!.map((person, i) => (
                      <DecisionMakerCard
                        key={`${person.full_name}-${person.job_title}`}
                        person={person}
                        companyName={intel.company_name}
                        index={i}
                      />
                    ))}
                  </div>
                )}
              </section>
            </>
          )}
        </div>

        <div className="px-5 py-3 border-t border-beige bg-pebble/30 flex justify-end">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-lg bg-onyx text-parchment text-sm font-semibold">
            Fermer
          </button>
        </div>
      </div>
    </div>
  );
}
