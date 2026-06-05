export interface Contact {
  id?: string;
  full_name: string;
  job_title: string;
  email: string;
  phone: string;
  linkedin_url: string;
  is_recruiter: boolean;
  is_decision_maker: boolean;
  confidence_score: number;
  source: string;
}

export interface Company {
  id?: string;
  name: string;
  website?: string;
  linkedin_url?: string;
  domain?: string;
  industry?: string;
  employee_count?: number | null;
}

export interface Analysis {
  summary: string;
  key_skills?: string[];
  seniority_level?: string;
  company_size_estimate?: string;
  decision_maker_titles?: string[];
  industry?: string;
  lead_score: number;
  priority_level: string;
  outreach_tips?: string;
  red_flags?: string[];
  is_tech_job: boolean;
  is_tech_company: boolean;
  company_sector: string;
  score_reason: string;
}

export interface OutreachTemplates {
  email_subject: string;
  email_message: string;
  linkedin_message: string;
}

export interface OutreachLead {
  id?: string;
  title: string;
  description?: string;
  location: string;
  url: string;
  source: string;
  posted_date?: string | null;
  first_seen_at?: string | null;
  company?: Company | null;
  contacts: Contact[];
  decision_makers: Contact[];
  recruiters: Contact[];
  analysis?: Analysis | null;
  outreach_templates: OutreachTemplates;
  company_class: "tech" | "non_tech" | "unknown" | string;
}

export interface OutreachLeadList {
  total: number;
  page: number;
  page_size: number;
  items: OutreachLead[];
}

export interface SearchStats {
  jobs_found: number;
  new_jobs: number;
  decision_makers_found: number;
  contacts_found: number;
  analyzed: number;
  errors: number;
}

export interface SearchResponse {
  saved: boolean;
  stats: SearchStats;
  leads: OutreachLead[];
}

export interface OutreachResult {
  ok: boolean;
  channel: "email" | "linkedin";
  deliveryStatus: "prepared" | "sent" | "failed";
  subject?: string;
  message: string;
  toEmail?: string | null;
  toLinkedinUrl?: string | null;
  error?: string;
}
