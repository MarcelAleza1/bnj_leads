async function fundingFetch<T>(path: string, init?: RequestInit): Promise<T> {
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
    throw new Error("API inaccessible — vérifiez que `python main.py api` tourne");
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export interface FundingRound {
  year: string;
  round_type: string;
  amount: string;
  investors: string[];
  source_url: string;
  notes: string;
}

export interface FundingLead {
  job_id: string;
  job_title: string;
  company_name: string;
  company_website: string;
  location: string;
  lead_score: number | null;
  funding_summary: string;
  recent_funding: boolean;
  last_funding_label: string;
  rounds_count: number;
  researched_at: string;
}

export interface FundingLeadList {
  total: number;
  page: number;
  page_size: number;
  items: FundingLead[];
}

export interface FundingDetail {
  job_id: string;
  job_title: string;
  company_name: string;
  company_website: string;
  funding_summary: string;
  recent_funding: boolean;
  last_funding_label: string;
  rounds: FundingRound[];
  sources: string[];
  researched_at: string;
}

export interface FundingStats {
  total_companies: number;
  with_funding_data: number;
  with_recent_funding: number;
}

export interface FundingResearchResult {
  ok: boolean;
  message: string;
  detail: FundingDetail | null;
}

export function fetchFundingLeads(params: {
  page?: number;
  page_size?: number;
  q?: string;
  recent_only?: boolean;
  has_data?: boolean;
  min_score?: number;
}) {
  const qs = new URLSearchParams();
  if (params.page != null) qs.set("page", String(params.page));
  if (params.page_size != null) qs.set("page_size", String(params.page_size));
  if (params.q) qs.set("q", params.q);
  if (params.recent_only) qs.set("recent_only", "true");
  if (params.has_data === true) qs.set("has_data", "true");
  if (params.has_data === false) qs.set("has_data", "false");
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  return fundingFetch<FundingLeadList>(`/api/v1/funding/leads?${qs.toString()}`);
}

export function fetchFundingStats() {
  return fundingFetch<FundingStats>("/api/v1/funding/stats");
}

export function fetchFundingDetail(jobId: string) {
  return fundingFetch<FundingDetail>(`/api/v1/funding/leads/${jobId}`);
}

export function researchFunding(jobId: string) {
  return fundingFetch<FundingResearchResult>(`/api/v1/funding/leads/${jobId}/research`, {
    method: "POST",
  });
}

export function buildFundingExportUrl(params: {
  q?: string;
  recent_only?: boolean;
  has_data?: boolean;
  min_score?: number;
}) {
  const qs = new URLSearchParams();
  if (params.q) qs.set("q", params.q);
  if (params.recent_only) qs.set("recent_only", "true");
  if (params.has_data === true) qs.set("has_data", "true");
  if (params.has_data === false) qs.set("has_data", "false");
  if (params.min_score != null) qs.set("min_score", String(params.min_score));
  const query = qs.toString();
  return `/api/v1/funding/export.csv${query ? `?${query}` : ""}`;
}
