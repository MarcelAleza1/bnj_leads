import type { OutreachLeadList, OutreachResult, SearchResponse } from "@/types";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
  } catch {
    throw new Error(
      "API inaccessible sur http://127.0.0.1:8000 — ouvrez un 2e terminal et lancez : python main.py api"
    );
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = err.detail || err.error;
    if (res.status >= 500 && !detail) {
      throw new Error(
        "Erreur serveur ou API arrêtée — vérifiez que `python main.py api` tourne dans le dossier leads"
      );
    }
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function fetchOutreachLeads(params: {
  page?: number;
  page_size?: number;
  q?: string;
  min_score?: number;
  tech_job_only?: boolean;
  non_tech_company_only?: boolean;
  has_contact?: boolean;
  has_email?: boolean;
  source?: string;
  posted_days?: number;
  min_employees?: number;
  unique_person?: boolean;
}) {
  const qs = new URLSearchParams();
  if (params.page) qs.set("page", String(params.page));
  if (params.page_size) qs.set("page_size", String(params.page_size));
  if (params.q) qs.set("q", params.q);
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  if (params.tech_job_only) qs.set("tech_job_only", "true");
  if (params.non_tech_company_only) qs.set("non_tech_company_only", "true");
  if (params.has_contact != null) qs.set("has_contact", String(params.has_contact));
  if (params.has_email != null) qs.set("has_email", String(params.has_email));
  if (params.source) qs.set("source", params.source);
  if (params.posted_days != null) qs.set("posted_days", String(params.posted_days));
  if (params.min_employees != null) qs.set("min_employees", String(params.min_employees));
  if (params.unique_person) qs.set("unique_person", "true");
  return apiFetch<OutreachLeadList>(`/api/v1/outreach/leads?${qs.toString()}`);
}

export interface OutreachStats {
  total: number;
  with_contact: number;
  with_email: number;
  with_phone: number;
}

export interface HealthInfo {
  status: string;
  llm_enabled: boolean;
  hunter_enabled?: boolean;
  apollo_enabled?: boolean;
  kaspr_enabled?: boolean;
  apollo_kaspr_enabled?: boolean;
  contact_api_enabled?: boolean;
}

export type FilteredExcelExportParams = {
  q?: string;
  min_score?: number;
  tech_job_only?: boolean;
  non_tech_company_only?: boolean;
  has_contact?: boolean;
  has_email?: boolean;
  source?: string;
  posted_days?: number;
  min_employees?: number;
  unique_person?: boolean;
  limit?: number;
};

export function fetchOutreachStats(params: {
  q?: string;
  min_score?: number;
  tech_job_only?: boolean;
  non_tech_company_only?: boolean;
  source?: string;
  posted_days?: number;
  min_employees?: number;
}) {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  if (params.tech_job_only) qs.set("tech_job_only", "true");
  if (params.non_tech_company_only) qs.set("non_tech_company_only", "true");
  if (params.source) qs.set("source", params.source);
  if (params.posted_days != null) qs.set("posted_days", String(params.posted_days));
  if (params.min_employees != null) qs.set("min_employees", String(params.min_employees));
  return apiFetch<OutreachStats>(`/api/v1/outreach/stats?${qs.toString()}`);
}

export function runSearch(body: { source?: string; save?: boolean } = {}) {
  return apiFetch<SearchResponse>("/api/v1/search", {
    method: "POST",
    body: JSON.stringify({ save: true, ...body }),
  });
}

export interface ScanStatus {
  status: "idle" | "running" | "done" | "error";
  started_at?: string | null;
  completed_at?: string | null;
  stats?: Record<string, number | string>;
  messages?: string[];
  error?: string | null;
}
export function startAsyncSearch(source?: string) {
  return apiFetch<ScanStatus>("/api/v1/search/async", {
    method: "POST",
    body: JSON.stringify({ source: source || null, save: true }),
  });
}

export function startReEnrichContacts(limit = 100) {
  return apiFetch<ScanStatus>(`/api/v1/outreach/re-enrich?limit=${limit}`, {
    method: "POST",
  });
}

export function startReEnrichApollo(limit = 200) {
  return apiFetch<ScanStatus>(`/api/v1/outreach/re-enrich-apollo?limit=${limit}`, {
    method: "POST",
  });
}

export interface ApolloEnrichResult {
  ok: boolean;
  email: string;
  phone: string;
  email_added: boolean;
  phone_added: boolean;
  message: string;
}

export function fetchApolloContact(jobId: string, field: "email" | "phone" | "all" = "all") {
  return apiFetch<ApolloEnrichResult>(`/api/v1/outreach/leads/${jobId}/apollo?field=${field}`, {
    method: "POST",
  });
}

export function getSearchStatus() {
  return apiFetch<ScanStatus>("/api/v1/search/status");
}

export function fetchLeadIntel(jobId: string) {
  return apiFetch<LeadIntel>(`/api/v1/outreach/leads/${jobId}/intel`).then(normalizeLeadIntel);
}

const EMPTY_ANALYSIS: CompanyAnalysis = {
  employee_count: null,
  employee_count_label: "",
  founded_year: null,
  founded_label: "",
  industry: "",
  sector: "",
  headquarters: "",
  clients: [],
  major_projects: [],
  leadership_team: [],
  key_phases: [],
  key_facts: [],
  ai_narrative: "",
};

function normalizeLeadIntel(data: LeadIntel): LeadIntel {
  const a = data.company_analysis ?? ({} as Partial<CompanyAnalysis>);
  return {
    ...data,
    decision_maker_titles: data.decision_maker_titles ?? [],
    decision_makers: (data.decision_makers ?? []).map((p) => ({
      ...p,
      preferences: p.preferences ?? [],
      close_contacts: p.close_contacts ?? [],
      network_mentions: p.network_mentions ?? [],
      readable_profile: p.readable_profile ?? "",
      outreach_tip: p.outreach_tip ?? "",
      bio_summary: p.bio_summary ?? "",
      email: p.email ?? "",
      linkedin_url: p.linkedin_url ?? "",
      job_title: p.job_title ?? "",
      confidence: p.confidence ?? 0,
    })),
    key_people: data.key_people ?? [],
    source_pages: data.source_pages ?? [],
    web_sources: data.web_sources ?? [],
    intel_narrative: data.intel_narrative ?? "",
    job_brief: data.job_brief ?? "",
    company_brief: data.company_brief ?? "",
    analysis_summary: data.analysis_summary ?? "",
    company_analysis: {
      ...EMPTY_ANALYSIS,
      ...a,
      clients: a.clients ?? [],
      major_projects: a.major_projects ?? [],
      leadership_team: a.leadership_team ?? [],
      key_phases: a.key_phases ?? [],
      key_facts: a.key_facts ?? [],
      ai_narrative: a.ai_narrative ?? "",
    },
  };
}

export interface CompanyPhase {
  year: string;
  title: string;
  description: string;
}

export interface CompanyAnalysis {
  employee_count: number | null;
  employee_count_label: string;
  founded_year: number | null;
  founded_label: string;
  industry: string;
  sector: string;
  headquarters: string;
  clients: string[];
  major_projects: string[];
  leadership_team: string[];
  key_phases: CompanyPhase[];
  key_facts: string[];
  ai_narrative: string;
}

export interface DecisionMakerIntel {
  full_name: string;
  job_title: string;
  email: string;
  linkedin_url: string;
  bio_summary: string;
  preferences: string[];
  close_contacts: string[];
  network_mentions: string[];
  outreach_tip: string;
  readable_profile: string;
  confidence: number;
}

export interface LeadIntel {
  job_title: string;
  job_description: string;
  company_name: string;
  website: string;
  mission_summary: string;
  about_excerpt: string;
  analysis_summary: string;
  job_brief: string;
  company_brief: string;
  lead_score: number | null;
  decision_maker_titles: string[];
  company_analysis: CompanyAnalysis;
  decision_makers: DecisionMakerIntel[];
  key_people: { full_name: string; job_title: string; linkedin_url: string }[];
  source_pages: string[];
  web_sources: string[];
  intel_narrative: string;
}

export function prepareEmail(jobId: string, customPrompt = "") {
  return apiFetch<OutreachResult>(`/api/v1/outreach/leads/${jobId}/email`, {
    method: "POST",
    body: JSON.stringify({ custom_prompt: customPrompt }),
  });
}

export function prepareLinkedin(jobId: string, customPrompt = "") {
  return apiFetch<OutreachResult>(`/api/v1/outreach/leads/${jobId}/linkedin`, {
    method: "POST",
    body: JSON.stringify({ custom_prompt: customPrompt }),
  });
}

export function buildOutreachExportUrl(params: {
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
  limit?: number;
  enrich_apollo?: boolean;
  parse_locations?: boolean;
  rich_only?: boolean;
}) {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  if (params.tech_job_only) qs.set("tech_job_only", "true");
  if (params.non_tech_company_only) qs.set("non_tech_company_only", "true");
  if (params.source) qs.set("source", params.source);
  if (params.posted_days != null) qs.set("posted_days", String(params.posted_days));
  if (params.min_employees != null) qs.set("min_employees", String(params.min_employees));
  if (params.has_contact === true) qs.set("has_contact", "true");
  if (params.has_contact === false) qs.set("has_contact", "false");
  if (params.has_email === true) qs.set("has_email", "true");
  if (params.has_email === false) qs.set("has_email", "false");
  if (params.unique_person) qs.set("unique_person", "true");
  if (params.limit != null) qs.set("limit", String(params.limit));
  if (params.enrich_apollo === false) qs.set("enrich_apollo", "false");
  if (params.parse_locations === false) qs.set("parse_locations", "false");
  if (params.rich_only) qs.set("rich_only", "true");
  const query = qs.toString();
  return `/api/v1/outreach/export.csv${query ? `?${query}` : ""}`;
}

export function buildFilteredLeadsExportUrl(params: FilteredExcelExportParams) {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  if (params.tech_job_only) qs.set("tech_job_only", "true");
  if (params.non_tech_company_only) qs.set("non_tech_company_only", "true");
  if (params.has_contact === true) qs.set("has_contact", "true");
  if (params.has_contact === false) qs.set("has_contact", "false");
  if (params.has_email === true) qs.set("has_email", "true");
  if (params.has_email === false) qs.set("has_email", "false");
  if (params.source) qs.set("source", params.source);
  if (params.posted_days != null) qs.set("posted_days", String(params.posted_days));
  if (params.min_employees != null) qs.set("min_employees", String(params.min_employees));
  if (params.unique_person) qs.set("unique_person", "true");
  if (params.limit != null) qs.set("limit", String(params.limit));
  const query = qs.toString();
  return `/api/v1/outreach/export/sample.xlsx${query ? `?${query}` : ""}`;
}

/** @deprecated use buildFilteredLeadsExportUrl */
export const buildScreenLeadsExportUrl = buildFilteredLeadsExportUrl;
export type ScreenExcelExportParams = FilteredExcelExportParams;

export function checkHealth(): Promise<{
  status: string;
  hunter_enabled?: boolean;
  apollo_enabled?: boolean;
  contact_api_enabled?: boolean;
  llm_enabled?: boolean;
}> {
  return apiFetch("/health");
}
