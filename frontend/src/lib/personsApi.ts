import type { Company, Contact } from "@/types";

async function personsFetch<T>(path: string, init?: RequestInit): Promise<T> {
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
    throw new Error("API inaccessible — lancez `python main.py api` dans le dossier leads");
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export interface PersonLead {
  job_id: string;
  person_key: string;
  offers_count: number;
  contact: Contact | null;
  email: string;
  phone: string;
  linkedin_url: string;
  company: Company | null;
  job_title: string;
  job_url: string;
  job_location: string;
  lead_score: number | null;
  company_class: string;
  posted_date: string | null;
}

export interface PersonLeadList {
  total: number;
  page: number;
  page_size: number;
  items: PersonLead[];
}

export interface PersonStats {
  total_persons: number;
  total_offers: number;
  multi_offer_persons: number;
  with_email: number;
  with_phone: number;
  with_linkedin: number;
}

export function fetchPersonLeads(params: {
  page?: number;
  page_size?: number;
  q?: string;
  min_score?: number;
  tech_job_only?: boolean;
  non_tech_company_only?: boolean;
  has_email?: boolean;
  source?: string;
  posted_days?: number;
  min_employees?: number;
}) {
  const qs = new URLSearchParams();
  if (params.page) qs.set("page", String(params.page));
  if (params.page_size) qs.set("page_size", String(params.page_size));
  if (params.q) qs.set("q", params.q);
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  if (params.tech_job_only) qs.set("tech_job_only", "true");
  if (params.non_tech_company_only) qs.set("non_tech_company_only", "true");
  if (params.has_email === true) qs.set("has_email", "true");
  if (params.has_email === false) qs.set("has_email", "false");
  if (params.source) qs.set("source", params.source);
  if (params.posted_days != null) qs.set("posted_days", String(params.posted_days));
  if (params.min_employees != null) qs.set("min_employees", String(params.min_employees));
  return personsFetch<PersonLeadList>(`/api/v1/contacts/persons?${qs.toString()}`);
}

export function fetchPersonStats(params: {
  q?: string;
  min_score?: number;
  tech_job_only?: boolean;
  non_tech_company_only?: boolean;
  has_email?: boolean;
  source?: string;
  posted_days?: number;
  min_employees?: number;
}) {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  if (params.tech_job_only) qs.set("tech_job_only", "true");
  if (params.non_tech_company_only) qs.set("non_tech_company_only", "true");
  if (params.has_email === true) qs.set("has_email", "true");
  if (params.has_email === false) qs.set("has_email", "false");
  if (params.source) qs.set("source", params.source);
  if (params.posted_days != null) qs.set("posted_days", String(params.posted_days));
  if (params.min_employees != null) qs.set("min_employees", String(params.min_employees));
  const query = qs.toString();
  return personsFetch<PersonStats>(`/api/v1/contacts/persons/stats${query ? `?${query}` : ""}`);
}
