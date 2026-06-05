import ExportCsvButton from "@/components/ExportCsvButton";
import LeadDetailModal from "@/components/LeadDetailModal";
import LinkedInComposerModal from "@/components/LinkedInComposerModal";
import SampleExcelButton from "@/components/SampleExcelButton";
import { useBackgroundTask } from "@/hooks/useBackgroundTask";
import {
  checkHealth,
  fetchApolloContact,
  prepareEmail,
  prepareLinkedin,
  startReEnrichApollo,
} from "@/lib/api";
import { formatContactName, formatContactTitle } from "@/lib/contacts";
import { fetchPersonLeads, fetchPersonStats, type PersonLead } from "@/lib/personsApi";
import type { OutreachLead } from "@/types";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

const PAGE_SIZE = 10;
type DateRange = "today" | "3d" | "7d" | "all";

function postedDaysParam(range: DateRange): number | undefined {
  if (range === "today") return 0;
  if (range === "3d") return 3;
  if (range === "7d") return 7;
  return undefined;
}

function scoreBadge(score?: number | null) {
  if (score == null) return "bg-beige text-stone";
  if (score >= 80) return "bg-emerald-100 text-forest";
  if (score >= 50) return "bg-amber-100 text-amber-900";
  return "bg-beige text-stone";
}

function formatPosted(iso?: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("fr-FR", { day: "2-digit", month: "short" });
}

function isValidEmailValue(email?: string): boolean {
  return Boolean(email && email.includes("@") && email.includes("."));
}

function personToLeadStub(p: PersonLead): OutreachLead {
  const c = p.contact;
  return {
    id: p.job_id,
    title: p.job_title,
    location: p.job_location,
    url: p.job_url,
    source: "",
    posted_date: p.posted_date,
    company: p.company ?? undefined,
    contacts: c ? [c] : [],
    decision_makers: c ? [c] : [],
    recruiters: [],
    company_class: p.company_class,
    outreach_templates: { email_subject: "", email_message: "", linkedin_message: "" },
    analysis:
      p.lead_score != null
        ? {
            summary: "",
            lead_score: p.lead_score,
            priority_level: "",
            is_tech_job: false,
            is_tech_company: false,
            company_sector: p.company_class,
            score_reason: "",
          }
        : null,
  };
}

export default function PersonsPage() {
  const [items, setItems] = useState<PersonLead[]>([]);
  const [total, setTotal] = useState(0);
  const [stats, setStats] = useState<Awaited<ReturnType<typeof fetchPersonStats>> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [contactApiEnabled, setContactApiEnabled] = useState(false);
  const [apolloPending, setApolloPending] = useState<Record<string, boolean>>({});
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [minScore, setMinScore] = useState<number | undefined>(undefined);
  const [techOnly, setTechOnly] = useState(false);
  const [nonTechPrio, setNonTechPrio] = useState(false);
  const [source, setSource] = useState("");
  const [emailFilter, setEmailFilter] = useState<"all" | "with" | "without">("all");
  const [dateRange, setDateRange] = useState<DateRange>("all");
  const [minEmployees50, setMinEmployees50] = useState(false);
  const [detailLead, setDetailLead] = useState<OutreachLead | null>(null);
  const [emailComposer, setEmailComposer] = useState({ open: false, toEmail: "", subject: "", message: "" });
  const [linkedinComposer, setLinkedinComposer] = useState({
    open: false,
    url: "",
    message: "",
    contactName: "",
    companyName: "",
    jobTitle: "",
  });

  const filterParams = useMemo(
    () => ({
      q: query || undefined,
      min_score: minScore,
      tech_job_only: techOnly,
      non_tech_company_only: nonTechPrio,
      source: source || undefined,
      posted_days: postedDaysParam(dateRange),
      min_employees: minEmployees50 ? 50 : undefined,
      has_email: emailFilter === "with" ? true : emailFilter === "without" ? false : undefined,
    }),
    [query, minScore, techOnly, nonTechPrio, source, dateRange, minEmployees50, emailFilter]
  );

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const [list, st] = await Promise.all([
        fetchPersonLeads({ page, page_size: PAGE_SIZE, ...filterParams }),
        fetchPersonStats(filterParams),
      ]);
      setItems(list.items);
      setTotal(list.total);
      setStats(st);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur chargement");
      setItems([]);
      setTotal(0);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [page, filterParams]);

  const onTaskProgress = useCallback(() => {
    void load(true);
  }, [load]);

  const { running, status, markStarted, refreshStatus, setRunning } = useBackgroundTask(onTaskProgress);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void checkHealth()
      .then((h) => {
        setApiOnline(true);
        setContactApiEnabled(Boolean(h.apollo_kaspr_enabled || h.apollo_enabled || h.kaspr_enabled));
      })
      .catch(() => setApiOnline(false));
  }, []);

  const launchReEnrichApollo = async () => {
    setError(null);
    markStarted();
    void load(true);
    try {
      await startReEnrichApollo(200);
      void refreshStatus();
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Impossible de lancer Apollo + Kaspr";
      if (!msg.includes("409") && !msg.toLowerCase().includes("already running")) {
        setError(msg);
        setRunning(false);
      } else {
        void refreshStatus();
      }
    }
  };

  const obtainApollo = async (person: PersonLead, field: "email" | "phone") => {
    const key = `${person.job_id}:apollo:${field}`;
    setApolloPending((p) => ({ ...p, [key]: true }));
    setError(null);
    try {
      const data = await fetchApolloContact(person.job_id, field);
      setItems((prev) =>
        prev.map((row) =>
          row.job_id === person.job_id
            ? { ...row, email: data.email || row.email, phone: data.phone || row.phone }
            : row
        )
      );
      void load(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur Apollo/Kaspr");
    } finally {
      setApolloPending((p) => ({ ...p, [key]: false }));
    }
  };

  const callOutreach = async (person: PersonLead, channel: "email" | "linkedin") => {
    const key = `${person.job_id}:${channel}`;
    setPending((p) => ({ ...p, [key]: true }));
    setError(null);
    const c = person.contact;
    try {
      const data = channel === "email" ? await prepareEmail(person.job_id) : await prepareLinkedin(person.job_id);
      if (channel === "email") {
        setEmailComposer({
          open: true,
          toEmail: data.toEmail || person.email || "",
          subject: data.subject || "",
          message: data.message || "",
        });
      } else {
        setLinkedinComposer({
          open: true,
          url: data.toLinkedinUrl || person.linkedin_url || "",
          message: data.message || "",
          contactName: c?.full_name ? formatContactName(c.full_name) : "",
          companyName: person.company?.name || "",
          jobTitle: person.job_title,
        });
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur outreach");
    } finally {
      setPending((p) => ({ ...p, [key]: false }));
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const displayTotal = stats?.total_persons ?? total;
  const displayWithEmail = stats?.with_email ?? 0;
  const displayWithPhone = stats?.with_phone ?? 0;
  const pageWithLinkedin = items.filter((p) => p.linkedin_url).length;

  if (loading && items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-24 gap-3">
        <span className="animate-spin w-8 h-8 border-2 border-onyx border-t-transparent rounded-full" />
        <p className="text-sm text-stone">Chargement des contacts…</p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[10px] font-mono uppercase tracking-[0.12em] text-stone mb-1">Machine à Lead</p>
          <h1 className="text-2xl md:text-3xl font-bold text-ink tracking-tight">Contacts · par personne</h1>
          <p className="text-sm text-stone mt-1 max-w-xl">
            Cadres uniques en base — une ligne par personne · email · LinkedIn · téléphone
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ExportCsvButton
            filters={{
              ...filterParams,
              has_contact: true,
              unique_person: true,
            }}
          />
          <SampleExcelButton
            disabled={running}
            filters={{
              ...filterParams,
              has_contact: true,
              unique_person: true,
            }}
          />
          <button
            type="button"
            disabled={running || !contactApiEnabled}
            title={
              contactApiEnabled
                ? "Apollo puis Kaspr — compléter emails et téléphones"
                : "Configurez APOLLO_API_KEY et/ou KASPER_API_KEY dans .env"
            }
            onClick={() => void launchReEnrichApollo()}
            className="px-4 py-2 rounded-lg bg-indigo-600 text-white text-xs font-bold hover:bg-indigo-700 disabled:opacity-40 shadow-sm"
          >
            Apollo + Kaspr
          </button>
        </div>
      </div>

      {apiOnline === false && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 text-amber-900 px-4 py-3 text-sm">
          <strong>API non démarrée.</strong> Lancez{" "}
          <code className="bg-white/80 px-1 rounded">python main.py api</code> dans le dossier leads.
        </div>
      )}

      {!contactApiEnabled && apiOnline && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 text-indigo-900 px-4 py-3 text-sm">
          <strong>Apollo/Kaspr non actif.</strong> Ajoutez{" "}
          <code className="bg-white/80 px-1 rounded">APOLLO_API_KEY</code> et/ou{" "}
          <code className="bg-white/80 px-1 rounded">KASPER_API_KEY</code> dans{" "}
          <code className="bg-white/80 px-1 rounded">.env</code> puis redémarrez l&apos;API.
        </div>
      )}

      {running && (
        <div className="rounded-xl border border-orange-200 bg-orange-50 text-orange-900 px-4 py-3 text-sm">
          <strong>Pipeline en cours</strong>
          {status?.stats?.phase === "apollo_enrich"
            ? " — Apollo + Kaspr (emails & téléphones)…"
            : status?.stats?.phase === "scraping"
              ? " — collecte Indeed / LinkedIn…"
              : status?.stats?.contacts_found
                ? ` — ${status.stats.contacts_found} contact(s) enregistré(s) en base`
                : " — enrichissement automatique…"}
        </div>
      )}

      {displayTotal > 0 && contactApiEnabled && !running && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 text-emerald-900 px-4 py-3 text-sm">
          <strong>{displayTotal} personne(s) avec contact.</strong> Utilisez{" "}
          <button
            type="button"
            disabled={running}
            onClick={() => void launchReEnrichApollo()}
            className="font-bold underline disabled:opacity-50"
          >
            Apollo + Kaspr
          </button>{" "}
          pour compléter emails et téléphones.
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 text-red-700 px-4 py-3 text-sm">{error}</div>
      )}

      <div className="flex flex-wrap gap-2">
        <StatBadge label="Personnes" value={displayTotal} accent="blue" />
        <StatBadge label="Avec email" value={displayWithEmail} accent="slate" />
        <StatBadge label="Avec téléphone" value={displayWithPhone} accent="green" />
        <StatBadge label="LinkedIn (page)" value={pageWithLinkedin} accent="purple" />
        {stats && stats.multi_offer_persons > 0 && (
          <StatBadge label="Multi-offres" value={stats.multi_offer_persons} accent="green" />
        )}
      </div>

      <div className="bg-parchment border border-beige rounded-xl p-3 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[10px] uppercase tracking-wide text-stone font-semibold mr-1">Publication</span>
          <Pill active={dateRange === "today"} onClick={() => { setDateRange("today"); setPage(1); }}>Auj.</Pill>
          <Pill active={dateRange === "3d"} onClick={() => { setDateRange("3d"); setPage(1); }}>3j</Pill>
          <Pill active={dateRange === "7d"} onClick={() => { setDateRange("7d"); setPage(1); }}>Semaine</Pill>
          <Pill active={dateRange === "all"} onClick={() => { setDateRange("all"); setPage(1); }}>Tout</Pill>
          <span className="w-px h-5 bg-beige mx-1 hidden sm:block" />
          <Pill active={!minScore} onClick={() => { setMinScore(undefined); setPage(1); }}>Tous scores</Pill>
          <Pill active={minScore === 70} onClick={() => { setMinScore(70); setPage(1); }}>70+</Pill>
          <Pill active={minScore === 80} onClick={() => { setMinScore(80); setPage(1); }}>80+</Pill>
          <Pill active={techOnly} onClick={() => { setTechOnly((v) => !v); setPage(1); }}>Postes tech</Pill>
          <Pill active={nonTechPrio} onClick={() => { setNonTechPrio((v) => !v); setPage(1); }}>Non-tech prio</Pill>
          <span className="w-px h-5 bg-beige mx-1 hidden sm:block" />
          <Pill active={minEmployees50} onClick={() => { setMinEmployees50((v) => !v); setPage(1); }}>50+ employés</Pill>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Pill active={source === "linkedin_jobs"} onClick={() => { setSource(source === "linkedin_jobs" ? "" : "linkedin_jobs"); setPage(1); }}>LinkedIn</Pill>
          <Pill active={source === "indeed_france"} onClick={() => { setSource(source === "indeed_france" ? "" : "indeed_france"); setPage(1); }}>Indeed</Pill>
          <span className="w-px h-5 bg-beige mx-1" />
          <Pill active={emailFilter === "all"} onClick={() => { setEmailFilter("all"); setPage(1); }}>Email : tout</Pill>
          <Pill active={emailFilter === "with"} onClick={() => { setEmailFilter("with"); setPage(1); }}>Avec email</Pill>
          <Pill active={emailFilter === "without"} onClick={() => { setEmailFilter("without"); setPage(1); }}>Sans email</Pill>
        </div>
        <input
          value={query}
          onChange={(e) => { setQuery(e.target.value); setPage(1); }}
          placeholder="Rechercher entreprise, poste, contact…"
          className="w-full px-4 py-2.5 rounded-lg border border-beige bg-pebble text-sm outline-none focus:ring-2 focus:ring-goldenrod/40 focus:border-goldenrod/60"
        />
      </div>

      <div className="rounded-xl border border-beige bg-parchment overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-sm min-w-[1280px]">
            <thead>
              <tr className="text-[10px] text-stone uppercase border-b border-beige bg-pebble">
                <th className="px-4 py-3 text-left font-semibold">Poste (exemple)</th>
                <th className="px-4 py-3 text-left font-semibold">Entreprise</th>
                <th className="px-4 py-3 text-left font-semibold">Score</th>
                <th className="px-4 py-3 text-left font-semibold">
                  Contact cadre
                  <span className="block normal-case text-[9px] text-stone/80 font-normal">Nom · fonction</span>
                </th>
                <th className="px-4 py-3 text-left font-semibold">Email</th>
                <th className="px-4 py-3 text-left font-semibold">LinkedIn</th>
                <th className="px-4 py-3 text-left font-semibold">Téléphone</th>
                <th className="px-4 py-3 text-left font-semibold">Offres</th>
                <th className="px-4 py-3 text-left font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-16 text-center text-stone">
                    Aucune personne pour ces filtres. Lancez un scan depuis{" "}
                    <a href="/outreach" className="text-orange-600 font-semibold hover:underline">Leads</a>.
                  </td>
                </tr>
              ) : (
                items.map((p) => {
                  const c = p.contact;
                  const contactTitle = c ? formatContactTitle(c.job_title, p.company?.name) : "";
                  const emailKey = `${p.job_id}:email`;
                  const linkedinKey = `${p.job_id}:linkedin`;
                  const showObtainEmail = !p.email && contactApiEnabled;
                  const showObtainPhone = !p.phone && contactApiEnabled;
                  return (
                    <tr key={p.job_id} className="border-b border-beige/80 hover:bg-pebble/60 align-top transition-colors">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-ink">{p.job_title}</div>
                        <div className="text-xs text-stone mt-0.5">{p.job_location || "—"}</div>
                        <div className="text-[10px] text-stone/70 mt-1">Publié {formatPosted(p.posted_date)}</div>
                        <button
                          type="button"
                          onClick={() => setDetailLead(personToLeadStub(p))}
                          className="text-xs text-orange-600 hover:underline font-semibold mt-1 block"
                        >
                          Voir plus →
                        </button>
                        <a href={p.job_url} target="_blank" rel="noreferrer" className="text-xs text-blue-600 hover:underline mt-0.5 block">
                          Offre →
                        </a>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium">{p.company?.name || "—"}</div>
                        {p.company?.employee_count != null && p.company.employee_count > 0 && (
                          <div className="text-xs text-stone mt-0.5">
                            ~{p.company.employee_count.toLocaleString("fr-FR")} employés
                          </div>
                        )}
                        {p.company_class === "non_tech" && (
                          <span className="inline-block mt-1.5 px-2 py-0.5 rounded-full bg-emerald-100 text-forest text-[10px] font-bold uppercase">
                            Non-tech · prio
                          </span>
                        )}
                        {p.company_class === "tech" && (
                          <span className="inline-block mt-1.5 px-2 py-0.5 rounded-full bg-beige text-stone text-[10px] font-bold uppercase">
                            Tech
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`px-2.5 py-1 rounded-lg text-xs font-bold ${scoreBadge(p.lead_score)}`}>
                          {p.lead_score ?? "—"}/100
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {c?.full_name && !c.full_name.startsWith("[À identifier]") ? (
                          <>
                            <div className="font-medium">{formatContactName(c.full_name)}</div>
                            {contactTitle && <div className="text-xs text-stone">{contactTitle}</div>}
                          </>
                        ) : (
                          <span className="text-stone italic text-xs">Pas trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {isValidEmailValue(p.email) ? (
                          <span className="font-mono text-ink">{p.email}</span>
                        ) : showObtainEmail ? (
                          <button
                            type="button"
                            disabled={apolloPending[`${p.job_id}:apollo:email`]}
                            onClick={() => void obtainApollo(p, "email")}
                            className="px-2.5 py-1 rounded-lg bg-indigo-600 text-white text-[11px] font-bold hover:bg-indigo-700 disabled:opacity-50"
                          >
                            {apolloPending[`${p.job_id}:apollo:email`] ? "…" : "Obtenir"}
                          </button>
                        ) : (
                          <span className="text-stone italic">Non trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {p.linkedin_url ? (
                          <a href={p.linkedin_url} target="_blank" rel="noreferrer" className="text-blue-600 hover:underline font-semibold">
                            Ouvrir profil
                          </a>
                        ) : (
                          <span className="text-stone italic">Non trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {p.phone ? (
                          <span className="font-mono text-ink">{p.phone}</span>
                        ) : showObtainPhone ? (
                          <button
                            type="button"
                            disabled={apolloPending[`${p.job_id}:apollo:phone`]}
                            onClick={() => void obtainApollo(p, "phone")}
                            className="px-2.5 py-1 rounded-lg bg-indigo-600 text-white text-[11px] font-bold hover:bg-indigo-700 disabled:opacity-50"
                          >
                            {apolloPending[`${p.job_id}:apollo:phone`] ? "…" : "Obtenir"}
                          </button>
                        ) : (
                          <span className="text-stone italic">Non trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`px-2.5 py-1 rounded-lg text-xs font-bold ${
                            p.offers_count > 1 ? "bg-amber-100 text-amber-900" : "bg-beige text-stone"
                          }`}
                        >
                          {p.offers_count}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-col gap-1.5">
                          <button
                            type="button"
                            disabled={pending[emailKey]}
                            onClick={() => void callOutreach(p, "email")}
                            className="px-2.5 py-1.5 rounded-lg bg-onyx text-parchment text-xs font-semibold disabled:opacity-40"
                          >
                            {pending[emailKey] ? "…" : "Email"}
                          </button>
                          <button
                            type="button"
                            disabled={pending[linkedinKey]}
                            onClick={() => void callOutreach(p, "linkedin")}
                            className="px-2.5 py-1.5 rounded-lg bg-pebble border border-beige text-ink text-xs font-semibold disabled:opacity-40"
                          >
                            {pending[linkedinKey] ? "…" : "LinkedIn"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="px-4 py-1.5 rounded-lg border border-beige text-sm disabled:opacity-40 bg-parchment"
          >
            Précédent
          </button>
          <span className="text-sm text-stone font-mono">Page {page} / {totalPages}</span>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="px-4 py-1.5 rounded-lg border border-beige text-sm disabled:opacity-40 bg-parchment"
          >
            Suivant
          </button>
        </div>
      )}

      <LeadDetailModal lead={detailLead} onClose={() => setDetailLead(null)} onContactsSaved={() => void load(true)} />

      {emailComposer.open && (
        <Modal title="Composer email" onClose={() => setEmailComposer({ open: false, toEmail: "", subject: "", message: "" })}>
          <Field label="À" value={emailComposer.toEmail} onChange={(v) => setEmailComposer((s) => ({ ...s, toEmail: v }))} />
          <Field label="Sujet" value={emailComposer.subject} onChange={(v) => setEmailComposer((s) => ({ ...s, subject: v }))} />
          <textarea
            value={emailComposer.message}
            onChange={(e) => setEmailComposer((s) => ({ ...s, message: e.target.value }))}
            rows={8}
            className="w-full mt-3 px-3 py-2 border border-beige rounded-lg text-sm bg-pebble"
          />
          <div className="flex gap-2 mt-4">
            <button
              type="button"
              onClick={() => {
                const to = encodeURIComponent(emailComposer.toEmail);
                const subject = encodeURIComponent(emailComposer.subject);
                const body = encodeURIComponent(emailComposer.message);
                window.location.href = `mailto:${to}?subject=${subject}&body=${body}`;
              }}
              className="px-4 py-2 rounded-lg bg-onyx text-parchment text-sm font-semibold"
            >
              Ouvrir mail
            </button>
            <button
              type="button"
              onClick={() => void navigator.clipboard.writeText(emailComposer.message)}
              className="px-4 py-2 rounded-lg border border-beige text-sm"
            >
              Copier
            </button>
          </div>
        </Modal>
      )}

      <LinkedInComposerModal
        open={linkedinComposer.open}
        message={linkedinComposer.message}
        profileUrl={linkedinComposer.url}
        contactName={linkedinComposer.contactName}
        companyName={linkedinComposer.companyName}
        jobTitle={linkedinComposer.jobTitle}
        onMessageChange={(message) => setLinkedinComposer((s) => ({ ...s, message }))}
        onClose={() =>
          setLinkedinComposer({
            open: false,
            url: "",
            message: "",
            contactName: "",
            companyName: "",
            jobTitle: "",
          })
        }
      />
    </div>
  );
}

function StatBadge({ label, value, accent }: { label: string; value: number; accent: "blue" | "green" | "slate" | "purple" }) {
  const colors = {
    blue: "bg-blue-50 text-blue-800 border-blue-100",
    green: "bg-emerald-50 text-forest border-emerald-100",
    slate: "bg-pebble text-ink border-beige",
    purple: "bg-violet-50 text-violet-800 border-violet-100",
  };
  return (
    <div className={`px-4 py-2 rounded-xl border min-w-[88px] text-center ${colors[accent]}`}>
      <div className="text-xl font-bold tabular-nums">{value}</div>
      <div className="text-[10px] uppercase tracking-wide opacity-80">{label}</div>
    </div>
  );
}

function Pill({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
        active ? "bg-onyx text-parchment shadow-sm" : "bg-pebble text-stone hover:bg-beige/80 hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 backdrop-blur-sm p-4">
      <div className="bg-parchment rounded-2xl shadow-2xl max-w-lg w-full p-5 border border-beige">
        <div className="flex justify-between items-center mb-3">
          <h2 className="font-bold text-lg text-ink">{title}</h2>
          <button type="button" onClick={onClose} className="text-stone hover:text-ink text-xl">×</button>
        </div>
        {children}
      </div>
    </div>
  );
}

function Field({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="block text-sm mt-2">
      <span className="text-stone text-xs uppercase tracking-wide">{label}</span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full mt-1 px-3 py-2 border border-beige rounded-lg bg-pebble"
      />
    </label>
  );
}
