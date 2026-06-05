import ExportCsvButton from "@/components/ExportCsvButton";
import SampleExcelButton from "@/components/SampleExcelButton";
import LeadDetailModal from "@/components/LeadDetailModal";
import LinkedInComposerModal from "@/components/LinkedInComposerModal";
import ScanModal from "@/components/ScanModal";
import { useBackgroundTask } from "@/hooks/useBackgroundTask";
import { checkHealth, fetchApolloContact, fetchOutreachLeads, fetchOutreachStats, prepareEmail, prepareLinkedin, startAsyncSearch, startReEnrichApollo, startReEnrichContacts } from "@/lib/api";
import { canEnrichLeadContact, formatContactName, formatContactTitle, hasOutreachContact, pickOutreachContact, primaryContactDisplayByLeadId, resolveLeadContactView } from "@/lib/contacts";
import type { Contact, OutreachLead, OutreachResult } from "@/types";
import { useCallback, useEffect, useMemo, useState } from "react";

const PAGE_SIZE = 10;
type DateRange = "today" | "3d" | "7d" | "all";

function postedDaysParam(range: DateRange): number | undefined {
  if (range === "today") return 0;
  if (range === "3d") return 3;
  if (range === "7d") return 7;
  return undefined;
}

function scoreBadge(score?: number) {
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

function patchLeadContact(
  leads: OutreachLead[],
  leadId: string,
  patch: Partial<Pick<Contact, "email" | "phone">>
): OutreachLead[] {
  return leads.map((lead) => {
    if (lead.id !== leadId) return lead;
    const pick = resolveLeadContactView(lead).nameContact ?? pickOutreachContact(lead);
    if (!pick) return lead;
    const match = (c: Contact) =>
      (pick.id && c.id === pick.id) ||
      (c.full_name === pick.full_name && c.job_title === pick.job_title);
    const mapList = (list: Contact[]) => list.map((c) => (match(c) ? { ...c, ...patch } : c));
    return {
      ...lead,
      contacts: mapList(lead.contacts),
      decision_makers: mapList(lead.decision_makers),
    };
  });
}

function formatTaskProgress(stats?: Record<string, number | string>) {
  if (!stats) return "";
  const phase = stats.phase;
  const done = Number(stats.jobs_processed ?? 0);
  const total = Number(stats.total_jobs ?? 0);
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

export default function OutreachPage() {
  const [leads, setLeads] = useState<OutreachLead[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [scanModalOpen, setScanModalOpen] = useState(false);
  const [scanMinimized, setScanMinimized] = useState(false);
  const [scanLabel, setScanLabel] = useState("Scan");
  const [dbStats, setDbStats] = useState<{
    total: number;
    with_contact: number;
    with_email: number;
    with_phone: number;
  } | null>(null);
  const [contactApiEnabled, setContactApiEnabled] = useState(false);
  const [lastSync, setLastSync] = useState<Date | null>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [minScore, setMinScore] = useState<number | undefined>(undefined);
  const [techOnly, setTechOnly] = useState(false);
  const [nonTechPrio, setNonTechPrio] = useState(false);
  const [source, setSource] = useState<string>("");
  const [contactFilter, setContactFilter] = useState<"all" | "with" | "without">("all");
  const [emailFilter, setEmailFilter] = useState<"all" | "with" | "without">("all");
  const [dateRange, setDateRange] = useState<DateRange>("7d");
  const [minEmployees50, setMinEmployees50] = useState(true);
  const [uniquePerson, setUniquePerson] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [, setResults] = useState<Record<string, OutreachResult>>({});
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const [apolloPending, setApolloPending] = useState<Record<string, boolean>>({});
  const [emailComposer, setEmailComposer] = useState({ open: false, toEmail: "", subject: "", message: "" });
  const [linkedinComposer, setLinkedinComposer] = useState({
    open: false,
    url: "",
    message: "",
    contactName: "",
    companyName: "",
    jobTitle: "",
  });
  const [detailLead, setDetailLead] = useState<OutreachLead | null>(null);

  const filterParams = useMemo(
    () => ({
      q: query || undefined,
      min_score: minScore,
      tech_job_only: techOnly,
      non_tech_company_only: nonTechPrio,
      source: source || undefined,
      posted_days: postedDaysParam(dateRange),
      min_employees: minEmployees50 ? 50 : undefined,
    }),
    [query, minScore, techOnly, nonTechPrio, source, dateRange, minEmployees50]
  );

  const refreshDbStats = useCallback(async () => {
    try {
      const data = await fetchOutreachStats(filterParams);
      setDbStats(data);
      setLastSync(new Date());
    } catch {
      /* ignore */
    }
  }, [filterParams]);

  const loadLeads = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const data = await fetchOutreachLeads({
        page,
        page_size: PAGE_SIZE,
        ...filterParams,
        has_contact: contactFilter === "with" ? true : contactFilter === "without" ? false : undefined,
        has_email: emailFilter === "with" ? true : emailFilter === "without" ? false : undefined,
        unique_person: uniquePerson || undefined,
      });
      setLeads(data.items);
      setTotal(data.total);
      if (silent) setLastSync(new Date());
      return data.total;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur chargement");
      setLeads([]);
      setTotal(0);
      return 0;
    } finally {
      if (!silent) setLoading(false);
    }
  }, [page, contactFilter, emailFilter, uniquePerson, filterParams]);

  const onTaskProgress = useCallback(() => {
    void loadLeads(true);
    void refreshDbStats();
  }, [loadLeads, refreshDbStats]);

  const { running, status, markStarted, refreshStatus, setRunning } = useBackgroundTask(onTaskProgress);

  const launchScan = useCallback(async (sourceSlug?: string, label = "Scan complet") => {
    setError(null);
    setScanLabel(label);
    setScanMinimized(false);
    setScanModalOpen(true);
    markStarted();
    void loadLeads(true);
    void refreshDbStats();
    try {
      await startAsyncSearch(sourceSlug);
      void refreshStatus();
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Impossible de lancer le scan";
      if (!msg.includes("409") && !msg.toLowerCase().includes("already running")) {
        setError(msg);
        setScanModalOpen(false);
        setRunning(false);
      } else {
        void refreshStatus();
      }
    }
  }, [loadLeads, markStarted, refreshDbStats, refreshStatus, setRunning]);

  const launchReEnrich = useCallback(async () => {
    setError(null);
    setScanLabel("Ré-enrichissement contacts");
    setScanMinimized(false);
    setScanModalOpen(true);
    markStarted();
    void loadLeads(true);
    void refreshDbStats();
    try {
      await startReEnrichContacts(100);
      void refreshStatus();
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Impossible de lancer le ré-enrichissement";
      if (!msg.includes("409") && !msg.toLowerCase().includes("already running")) {
        setError(msg);
        setScanModalOpen(false);
        setRunning(false);
      } else {
        void refreshStatus();
      }
    }
  }, [loadLeads, markStarted, refreshDbStats, refreshStatus, setRunning]);

  const launchReEnrichApollo = useCallback(async () => {
    setError(null);
    setScanLabel("Apollo + Kaspr — emails & téléphones");
    setScanMinimized(false);
    setScanModalOpen(true);
    markStarted();
    void loadLeads(true);
    void refreshDbStats();
    try {
      await startReEnrichApollo(200);
      void refreshStatus();
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Impossible de lancer Apollo + Kaspr";
      if (!msg.includes("409") && !msg.toLowerCase().includes("already running")) {
        setError(msg);
        setScanModalOpen(false);
        setRunning(false);
      } else {
        void refreshStatus();
      }
    }
  }, [loadLeads, markStarted, refreshDbStats, refreshStatus, setRunning]);

  useEffect(() => {
    void checkHealth()
      .then((h) => {
        setApiOnline(true);
        setContactApiEnabled(
          Boolean(h.apollo_kaspr_enabled || h.apollo_enabled || h.kaspr_enabled)
        );
      })
      .catch(() => setApiOnline(false));
  }, []);

  useEffect(() => {
    if (running && status?.status === "running" && !scanModalOpen && !scanMinimized) {
      setScanLabel((prev) => (prev === "Scan" ? "Traitement en cours" : prev));
    }
  }, [running, status, scanModalOpen, scanMinimized]);

  useEffect(() => {
    void loadLeads();
    void refreshDbStats();
  }, [loadLeads, refreshDbStats]);

  const pageStats = useMemo(() => {
    const withContact = leads.filter((l) => hasOutreachContact(l) || canEnrichLeadContact(l)).length;
    const withEmail = leads.filter((l) => resolveLeadContactView(l).email).length;
    const withLinkedin = leads.filter((l) => resolveLeadContactView(l).linkedin_url).length;
    const withPhone = leads.filter((l) => resolveLeadContactView(l).phone).length;
    return { withContact, withEmail, withLinkedin, withPhone };
  }, [leads]);

  const showPrimaryContact = useMemo(() => primaryContactDisplayByLeadId(leads), [leads]);

  const displayTotal = dbStats?.total ?? total;
  const displayWithContact = dbStats?.with_contact ?? pageStats.withContact;
  const displayWithEmail = dbStats?.with_email ?? pageStats.withEmail;
  const displayWithPhone = dbStats?.with_phone ?? pageStats.withPhone;
  const taskProgress = formatTaskProgress(status?.stats);

  const obtainApollo = async (lead: OutreachLead, field: "email" | "phone") => {
    if (!lead.id || !contactApiEnabled || !hasOutreachContact(lead)) return;
    const key = `${lead.id}:apollo:${field}`;
    setApolloPending((p) => ({ ...p, [key]: true }));
    setError(null);
    try {
      const data = await fetchApolloContact(lead.id, field);
      setLeads((prev) =>
        patchLeadContact(prev, lead.id!, {
          email: data.email || undefined,
          phone: data.phone || undefined,
        })
      );
      void refreshDbStats();
      if (!data.ok && !data.email_added && !data.phone_added && data.message) {
        setError(data.message);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur Apollo/Kaspr");
    } finally {
      setApolloPending((p) => ({ ...p, [key]: false }));
    }
  };

  const callOutreach = async (lead: OutreachLead, channel: "email" | "linkedin") => {
    if (!lead.id) return;
    const key = `${lead.id}:${channel}`;
    setPending((p) => ({ ...p, [key]: true }));
    const contact = resolveLeadContactView(lead);
    try {
      const data = channel === "email" ? await prepareEmail(lead.id) : await prepareLinkedin(lead.id);
      const result: OutreachResult = {
        ok: true,
        channel,
        deliveryStatus: data.deliveryStatus,
        subject: data.subject,
        message: data.message,
        toEmail: data.toEmail,
        toLinkedinUrl: data.toLinkedinUrl,
      };
      setResults((prev) => ({ ...prev, [key]: result }));
      if (channel === "email") {
        setEmailComposer({
          open: true,
          toEmail: result.toEmail || contact.email || "",
          subject: result.subject || lead.outreach_templates.email_subject,
          message: result.message || lead.outreach_templates.email_message,
        });
      } else {
        setLinkedinComposer({
          open: true,
          url: result.toLinkedinUrl || contact.linkedin_url || "",
          message: result.message || lead.outreach_templates.linkedin_message,
          contactName: contact.nameContact?.full_name || "",
          companyName: lead.company?.name || "",
          jobTitle: lead.title || "",
        });
      }
    } catch {
      const fallback: OutreachResult = {
        ok: true,
        channel,
        deliveryStatus: "prepared",
        subject: lead.outreach_templates.email_subject,
        message:
          channel === "email"
            ? lead.outreach_templates.email_message
            : lead.outreach_templates.linkedin_message,
        toEmail: contact.email || "",
        toLinkedinUrl: contact.linkedin_url,
      };
      setResults((prev) => ({ ...prev, [key]: fallback }));
      if (channel === "email") {
        setEmailComposer({
          open: true,
          toEmail: contact.email || "",
          subject: fallback.subject || "",
          message: fallback.message,
        });
      } else {
        setLinkedinComposer({
          open: true,
          url: contact.linkedin_url || "",
          message: fallback.message,
          contactName: contact.nameContact?.full_name || "",
          companyName: lead.company?.name || "",
          jobTitle: lead.title || "",
        });
      }
    } finally {
      setPending((p) => ({ ...p, [key]: false }));
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  if (loading && leads.length === 0 && !scanModalOpen) {
    return (
      <div className="flex flex-col items-center justify-center py-24 gap-3">
        <span className="animate-spin w-8 h-8 border-2 border-onyx border-t-transparent rounded-full" />
        <p className="text-sm text-stone">Chargement des leads…</p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[10px] font-mono uppercase tracking-[0.12em] text-stone mb-1">Machine à Lead</p>
          <h1 className="text-2xl md:text-3xl font-bold text-ink tracking-tight">Leads tech · hauts cadres</h1>
          <p className="text-sm text-stone mt-1 max-w-xl">
            Contact cadre (directeur, responsable, VP…) · email · LinkedIn · téléphone
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ExportCsvButton
            filters={{
              ...filterParams,
              has_email:
                emailFilter === "with" ? true : emailFilter === "without" ? false : undefined,
            }}
          />
          <ExportCsvButton
            variant="rich"
            filters={filterParams}
            disabled={running}
          />
          <SampleExcelButton
            disabled={running}
            filters={{
              ...filterParams,
              has_contact:
                contactFilter === "with" ? true : contactFilter === "without" ? false : undefined,
              has_email:
                emailFilter === "with" ? true : emailFilter === "without" ? false : undefined,
              unique_person: uniquePerson || undefined,
            }}
          />
          <button
            type="button"
            disabled={running || !contactApiEnabled}
            title={
              contactApiEnabled
                ? "Apollo puis Kaspr — uniquement les offres qui ont déjà un contact cadre"
                : "Configurez APOLLO_API_KEY et/ou KASPER_API_KEY dans .env"
            }
            onClick={() => void launchReEnrichApollo()}
            className="px-4 py-2 rounded-lg bg-indigo-600 text-white text-xs font-bold hover:bg-indigo-700 disabled:opacity-40 shadow-sm"
          >
            Apollo + Kaspr
          </button>
          <button
            type="button"
            disabled={running}
            onClick={() => void launchReEnrich()}
            className="px-4 py-2 rounded-lg bg-pebble border border-beige text-ink text-xs font-bold hover:bg-beige disabled:opacity-50 shadow-sm"
            title="Scrape le site entreprise pour trouver contacts (sans Hunter)"
          >
            Chercher contacts (site web)
          </button>
          <button
            type="button"
            disabled={running}
            onClick={() => void launchScan("linkedin_jobs", "Scan LinkedIn")}
            className="px-4 py-2 rounded-lg bg-onyx text-parchment text-xs font-bold hover:bg-ink disabled:opacity-50 shadow-sm"
          >
            Scan LinkedIn
          </button>
          <button
            type="button"
            disabled={running}
            onClick={() => void launchScan(undefined, "Scan complet")}
            className="px-4 py-2 rounded-lg bg-orange-500 text-white text-xs font-bold hover:bg-orange-600 disabled:opacity-50 shadow-sm flex items-center gap-2"
          >
            Scan tout
          </button>
        </div>
      </div>

      {apiOnline === false && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 text-amber-900 px-4 py-3 text-sm">
          <strong>API non démarrée.</strong> Lancez{" "}
          <code className="bg-white/80 px-1 rounded">python main.py api</code> dans le dossier leads.
        </div>
      )}

      {running && (
        <div className="rounded-xl border border-orange-200 bg-orange-50 text-orange-900 px-4 py-3 text-sm flex flex-wrap items-center justify-between gap-2">
          <span>
            <strong>Traitement en arrière-plan</strong>
            {taskProgress ? ` — ${taskProgress}` : " — le tableau se met à jour automatiquement"}
            {lastSync && (
              <span className="text-orange-800/80 font-mono text-xs ml-2">
                · MAJ {lastSync.toLocaleTimeString("fr-FR")}
              </span>
            )}
          </span>
          {!scanModalOpen && (
            <button
              type="button"
              onClick={() => {
                setScanModalOpen(true);
                setScanMinimized(false);
              }}
              className="text-xs font-bold underline"
            >
              Voir la progression
            </button>
          )}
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

      {displayWithContact > 0 && contactApiEnabled && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 text-emerald-900 px-4 py-3 text-sm">
          <strong>{displayWithContact} offre(s) avec contact.</strong> Utilisez{" "}
          <button
            type="button"
            disabled={running}
            onClick={() => void launchReEnrichApollo()}
            className="font-bold underline disabled:opacity-50"
          >
            Apollo + Kaspr
          </button>{" "}
          pour compléter emails et téléphones (Apollo, puis Kaspr si besoin).
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 text-red-700 px-4 py-3 text-sm">{error}</div>
      )}

      <div className="flex flex-wrap gap-2">
        <StatBadge label="Offres (filtres)" value={displayTotal} accent="blue" />
        <StatBadge label="Avec contact" value={displayWithContact} accent="green" />
        <StatBadge label="Avec email" value={displayWithEmail} accent="slate" />
        <StatBadge label="Avec téléphone" value={displayWithPhone} accent="green" />
        <StatBadge label="LinkedIn (page)" value={pageStats.withLinkedin} accent="purple" />
      </div>

      <div className="bg-parchment border border-beige rounded-xl p-3 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[10px] uppercase tracking-wide text-stone font-semibold mr-1">Publication</span>
          <Pill active={dateRange === "today"} onClick={() => { setDateRange("today"); setPage(1); }}>Auj.</Pill>
          <Pill active={dateRange === "3d"} onClick={() => { setDateRange("3d"); setPage(1); }}>3j</Pill>
          <Pill active={dateRange === "7d"} onClick={() => { setDateRange("7d"); setPage(1); }}>Semaine</Pill>
          <Pill active={dateRange === "all"} onClick={() => { setDateRange("all"); setPage(1); }}>Tout</Pill>
          <span className="w-px h-5 bg-beige mx-1 hidden sm:block" />
          <Pill active={!minScore} onClick={() => setMinScore(undefined)}>Tous scores</Pill>
          <Pill active={minScore === 70} onClick={() => setMinScore(70)}>70+</Pill>
          <Pill active={minScore === 80} onClick={() => setMinScore(80)}>80+</Pill>
          <Pill active={techOnly} onClick={() => setTechOnly((v) => !v)}>Postes tech</Pill>
          <Pill active={nonTechPrio} onClick={() => setNonTechPrio((v) => !v)}>Non-tech prio</Pill>
          <span className="w-px h-5 bg-beige mx-1 hidden sm:block" />
          <Pill active={minEmployees50} onClick={() => { setMinEmployees50((v) => !v); setPage(1); }}>50+ employés</Pill>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Pill active={source === "linkedin_jobs"} onClick={() => setSource(source === "linkedin_jobs" ? "" : "linkedin_jobs")}>LinkedIn</Pill>
          <Pill active={source === "indeed_france"} onClick={() => setSource(source === "indeed_france" ? "" : "indeed_france")}>Indeed</Pill>
          <span className="w-px h-5 bg-beige mx-1" />
          <Pill active={contactFilter === "all"} onClick={() => { setContactFilter("all"); setPage(1); }}>Tout</Pill>
          <Pill active={contactFilter === "with"} onClick={() => { setContactFilter("with"); setPage(1); }}>Avec contact</Pill>
          <Pill active={contactFilter === "without"} onClick={() => { setContactFilter("without"); setPage(1); }}>Sans contact</Pill>
          <span className="w-px h-5 bg-beige mx-1" />
          <Pill active={emailFilter === "all"} onClick={() => { setEmailFilter("all"); setPage(1); }}>Email : tout</Pill>
          <Pill active={emailFilter === "with"} onClick={() => { setEmailFilter("with"); setPage(1); }}>Avec email</Pill>
          <Pill active={emailFilter === "without"} onClick={() => { setEmailFilter("without"); setPage(1); }}>Sans email</Pill>
          <span className="w-px h-5 bg-beige mx-1" />
          <Pill
            active={uniquePerson}
            onClick={() => { setUniquePerson((v) => !v); setPage(1); }}
            title="Une ligne par personne (plusieurs offres du même cadre fusionnées)"
          >
            Par personne
          </Pill>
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
                <th className="px-4 py-3 text-left font-semibold">Poste</th>
                <th className="px-4 py-3 text-left font-semibold">Entreprise</th>
                <th className="px-4 py-3 text-left font-semibold">Score</th>
                <th className="px-4 py-3 text-left font-semibold">
                  Contact cadre
                  <span className="block normal-case text-[9px] text-stone/80 font-normal">Nom · fonction</span>
                </th>
                <th className="px-4 py-3 text-left font-semibold">Email</th>
                <th className="px-4 py-3 text-left font-semibold">LinkedIn</th>
                <th className="px-4 py-3 text-left font-semibold">Téléphone</th>
                <th className="px-4 py-3 text-left font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {leads.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-16 text-center text-stone">
                    Aucune offre pour ces filtres. Lancez un <strong>Scan tout</strong>,{" "}
                    <strong>Chercher contacts (site web)</strong> ou filtrez <strong>Avec contact</strong>.
                  </td>
                </tr>
              ) : (
                leads.map((lead) => {
                  const view = resolveLeadContactView(lead);
                  const c = view.nameContact;
                  const showPerson = lead.id ? showPrimaryContact[lead.id] !== false : true;
                  const contactTitle = c && showPerson ? formatContactTitle(c.job_title, lead.company?.name) : "";
                  const showObtainEmail = showPerson && !view.email && hasOutreachContact(lead) && contactApiEnabled;
                  const showObtainPhone = showPerson && !view.phone && hasOutreachContact(lead) && contactApiEnabled;
                  const score = lead.analysis?.lead_score;
                  const emailKey = `${lead.id}:email`;
                  const linkedinKey = `${lead.id}:linkedin`;
                  return (
                    <tr key={lead.id || lead.url} className="border-b border-beige/80 hover:bg-pebble/60 align-top transition-colors">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-ink">{lead.title}</div>
                        <div className="text-xs text-stone mt-0.5">{lead.location}</div>
                        <div className="text-[10px] text-stone/70 mt-1">Publié {formatPosted(lead.posted_date || lead.first_seen_at)}</div>
                        <button
                          type="button"
                          onClick={() => setDetailLead(lead)}
                          className="text-xs text-orange-600 hover:underline font-semibold mt-1 block"
                        >
                          Voir plus →
                        </button>
                        <a href={lead.url} target="_blank" rel="noreferrer" className="text-xs text-blue-600 hover:underline mt-0.5 block">
                          Offre →
                        </a>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium">{lead.company?.name || "—"}</div>
                        {lead.company?.employee_count != null && lead.company.employee_count > 0 && (
                          <div className="text-xs text-stone mt-0.5">
                            ~{lead.company.employee_count.toLocaleString("fr-FR")} employés
                          </div>
                        )}
                        {lead.company_class === "non_tech" && (
                          <span className="inline-block mt-1.5 px-2 py-0.5 rounded-full bg-emerald-100 text-forest text-[10px] font-bold uppercase">
                            Non-tech · prio
                          </span>
                        )}
                        {lead.company_class === "tech" && (
                          <span className="inline-block mt-1.5 px-2 py-0.5 rounded-full bg-beige text-stone text-[10px] font-bold uppercase">
                            Tech
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`px-2.5 py-1 rounded-lg text-xs font-bold ${scoreBadge(score)}`}>
                          {score ?? "—"}/100
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {!showPerson ? (
                          <span className="text-stone/60 italic text-xs">—</span>
                        ) : c?.full_name && !c.full_name.startsWith("[À identifier]") ? (
                          <>
                            <div className="font-medium">{formatContactName(c.full_name)}</div>
                            {contactTitle && <div className="text-xs text-stone">{contactTitle}</div>}
                          </>
                        ) : (
                          <span className="text-stone italic text-xs">Pas trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {!showPerson ? (
                          <span className="text-stone/60 italic">—</span>
                        ) : isValidEmailValue(view.email) ? (
                          <span className="font-mono text-ink">{view.email}</span>
                        ) : showObtainEmail ? (
                          <button
                            type="button"
                            disabled={!lead.id || apolloPending[`${lead.id}:apollo:email`]}
                            onClick={() => void obtainApollo(lead, "email")}
                            className="px-2.5 py-1 rounded-lg bg-indigo-600 text-white text-[11px] font-bold hover:bg-indigo-700 disabled:opacity-50"
                          >
                            {apolloPending[`${lead.id}:apollo:email`] ? "…" : "Obtenir"}
                          </button>
                        ) : (
                          <span className="text-stone italic">Non trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {!showPerson ? (
                          <span className="text-stone/60 italic">—</span>
                        ) : view.linkedin_url ? (
                          <a href={view.linkedin_url} target="_blank" rel="noreferrer" className="text-blue-600 hover:underline font-semibold">
                            Ouvrir profil
                          </a>
                        ) : (
                          <span className="text-stone italic">Non trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {!showPerson ? (
                          <span className="text-stone/60 italic">—</span>
                        ) : view.phone ? (
                          <span className="font-mono text-ink">{view.phone}</span>
                        ) : showObtainPhone ? (
                          <button
                            type="button"
                            disabled={!lead.id || apolloPending[`${lead.id}:apollo:phone`]}
                            onClick={() => void obtainApollo(lead, "phone")}
                            className="px-2.5 py-1 rounded-lg bg-indigo-600 text-white text-[11px] font-bold hover:bg-indigo-700 disabled:opacity-50"
                          >
                            {apolloPending[`${lead.id}:apollo:phone`] ? "…" : "Obtenir"}
                          </button>
                        ) : (
                          <span className="text-stone italic">Non trouvé</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-col gap-1.5">
                          <button
                            type="button"
                            disabled={!lead.id || pending[emailKey]}
                            onClick={() => void callOutreach(lead, "email")}
                            className="px-2.5 py-1.5 rounded-lg bg-onyx text-parchment text-xs font-semibold disabled:opacity-40"
                          >
                            {pending[emailKey] ? "…" : "Email"}
                          </button>
                          <button
                            type="button"
                            disabled={!lead.id || pending[linkedinKey]}
                            onClick={() => void callOutreach(lead, "linkedin")}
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
          <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="px-4 py-1.5 rounded-lg border border-beige text-sm disabled:opacity-40 bg-parchment">
            Précédent
          </button>
          <span className="text-sm text-stone font-mono">Page {page} / {totalPages}</span>
          <button type="button" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)} className="px-4 py-1.5 rounded-lg border border-beige text-sm disabled:opacity-40 bg-parchment">
            Suivant
          </button>
        </div>
      )}

      <LeadDetailModal
        lead={detailLead}
        onClose={() => setDetailLead(null)}
        onContactsSaved={() => void loadLeads(true)}
      />

      <ScanModal
        visible={scanModalOpen}
        label={scanLabel}
        minimized={scanMinimized && running}
        status={status}
        onMinimize={setScanMinimized}
        onClose={() => {
          if (running) {
            setScanModalOpen(false);
            setScanMinimized(true);
          } else {
            setScanModalOpen(false);
            setScanMinimized(false);
          }
        }}
      />

      {emailComposer.open && (
        <Modal title="Composer email" onClose={() => setEmailComposer({ open: false, toEmail: "", subject: "", message: "" })}>
          <Field label="À" value={emailComposer.toEmail} onChange={(v) => setEmailComposer((s) => ({ ...s, toEmail: v }))} />
          <Field label="Sujet" value={emailComposer.subject} onChange={(v) => setEmailComposer((s) => ({ ...s, subject: v }))} />
          <textarea value={emailComposer.message} onChange={(e) => setEmailComposer((s) => ({ ...s, message: e.target.value }))} rows={8} className="w-full mt-3 px-3 py-2 border border-beige rounded-lg text-sm bg-pebble" />
          <div className="flex gap-2 mt-4">
            <button type="button" onClick={() => { const to = encodeURIComponent(emailComposer.toEmail); const subject = encodeURIComponent(emailComposer.subject); const body = encodeURIComponent(emailComposer.message); window.location.href = `mailto:${to}?subject=${subject}&body=${body}`; }} className="px-4 py-2 rounded-lg bg-onyx text-parchment text-sm font-semibold">
              Ouvrir mail
            </button>
            <button type="button" onClick={() => void navigator.clipboard.writeText(emailComposer.message)} className="px-4 py-2 rounded-lg border border-beige text-sm">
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

function Pill({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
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

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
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
      <input value={value} onChange={(e) => onChange(e.target.value)} className="w-full mt-1 px-3 py-2 border border-beige rounded-lg bg-pebble" />
    </label>
  );
}
