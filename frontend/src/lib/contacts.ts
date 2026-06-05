import type { Contact, OutreachLead } from "@/types";

const SENIOR_KEYWORDS = [
  "directeur",
  "directrice",
  "director",
  "head of",
  "vp",
  "president",
  "président",
  "chief",
  "responsable",
  "manager",
  "chef de",
  "dsi",
  "drh",
  "daf",
  "ceo",
  "cto",
];

const GENERIC_NAMES = new Set([
  "contact",
  "contact entreprise",
  "contact site web",
  "standard entreprise",
  "téléphone général",
  "telephone general",
  "profil linkedin",
  "profil linkedin (site web)",
]);

function phonePriorityScore(phone: string): number {
  const t = phone.trim();
  if (!t) return 0;
  if (/\+32[\s.-]*0?[67](?:[\s.-]*\d){7,}/i.test(t.replace(/\s/g, ""))) return 120;
  const d = t.replace(/\D/g, "");
  if (d.startsWith("32") && (d.slice(2).startsWith("06") || d.slice(2).startsWith("07"))) return 120;
  if (/\+33[\s.-]*[67]\d|0033[\s.-]*[67]\d|(?<!\d)0[\s.-]*[67](?:[\s.-]*\d){8}/i.test(t.replace(/\s/g, ""))) {
    return 100;
  }
  if (d.startsWith("33") && d.length >= 11 && (d[2] === "6" || d[2] === "7")) return 100;
  if (d.startsWith("0") && d.length >= 10 && (d[1] === "6" || d[1] === "7")) return 100;
  if (/\+32[\s.-]*[467]\d/i.test(t.replace(/\s/g, ""))) return 85;
  return 0;
}

function pickPreferredPhone(...values: string[]): string {
  const split = (raw: string) =>
    raw
      .split(/[,;/|]+|\s+ou\s+|\s+or\s+/i)
      .map((p) => p.trim())
      .filter(Boolean);
  const candidates = values.flatMap((v) => (v.trim() ? split(v) : []));
  if (candidates.length === 0) return "";
  return [...candidates].sort((a, b) => phonePriorityScore(b) - phonePriorityScore(a))[0]!;
}

function isValidEmail(email: string): boolean {
  if (!email || !email.includes("@")) return false;
  const lower = email.toLowerCase();
  if (/\.(png|jpe?g|gif|svg|webp|css|js)$/.test(lower)) return false;
  const [, domain] = lower.split("@");
  return Boolean(domain && domain.includes("."));
}

function isPlaceholderName(name: string): boolean {
  return name.startsWith("[À identifier]");
}

function isGenericName(name: string): boolean {
  const cleaned = name.trim().toLowerCase();
  if (GENERIC_NAMES.has(cleaned)) return true;
  return cleaned.startsWith("contact ") || cleaned.startsWith("standard ");
}

function isSeniorTitle(title: string): boolean {
  const t = title.toLowerCase();
  if (["stagiaire", "intern", "assistant", "alternant", "apprenti"].some((k) => t.includes(k))) {
    return false;
  }
  return SENIOR_KEYWORDS.some((k) => t.includes(k));
}

const EXEC_TITLE_PATTERNS: RegExp[] = [
  /(?:co-)?founder\s+and\s+ceo/i,
  /(?:co-)?founder(?:\s*&\s*ceo)?/i,
  /chief\s+[a-z]+\s+officer/i,
  /head\s+of\s+[a-z\s]{2,40}/i,
  /directeur(?:rice)?\s+général(?:e)?/i,
  /director\s+of\s+[a-z\s]{2,40}/i,
  /\bceo\b/i,
  /\bcto\b/i,
  /\bcfo\b/i,
  /\bcoo\b/i,
  /\bpdg\b/i,
  /\bvp\b/i,
  /président(?:e)?(?:e\s+directeur(?:rice)?\s+général(?:e)?)?/i,
  /president(?:\s+and\s+ceo)?/i,
];

function toNameCase(value: string): string {
  return value
    .split(/\s+/)
    .filter(Boolean)
    .map((word) =>
      word
        .split("-")
        .map((part) => (part ? part.charAt(0).toUpperCase() + part.slice(1).toLowerCase() : part))
        .join("-")
    )
    .join(" ");
}

/** Retire puces et tirets en tête de ligne (•, ◦, ·, -, etc.). */
export function stripListMarker(text: string): string {
  return text.replace(/^[\s•◦·\-–—*]+/, "").trim();
}

const LINKEDIN_ID_TOKEN = /^(?:ACo[A-Za-z0-9_-]+|[0-9a-f]{6,12}|\d{6,})$/i;

function stripLinkedInIdTokens(text: string): string {
  const parts = text.split(/\s+/).filter(Boolean);
  while (parts.length >= 2 && LINKEDIN_ID_TOKEN.test(parts[0]!)) {
    parts.shift();
  }
  while (parts.length >= 2 && LINKEDIN_ID_TOKEN.test(parts[parts.length - 1]!)) {
    parts.pop();
  }
  return parts.join(" ");
}

/** Retire les IDs LinkedIn en tête ou fin de nom (ex. « Hervé Collet 59907a66 »). */
export function sanitizeContactName(name: string): string {
  let text = stripListMarker(name.trim());
  if (!text) return text;

  const dash = text.match(/^(.+?)\s+[—–-]\s+(.+)$/);
  if (dash) {
    const clean = stripLinkedInIdTokens(dash[1]!.trim());
    return clean ? `${clean} — ${dash[2]!.trim()}` : dash[2]!.trim();
  }
  return stripLinkedInIdTokens(text);
}

/** @deprecated Utiliser sanitizeContactName */
export function stripLinkedInIdPrefix(name: string): string {
  return sanitizeContactName(name);
}

/** Décode les slugs LinkedIn (%C3%A9…) et normalise la casse (Bérénice Kouassi). */
export function formatContactName(name: string): string {
  let decoded = sanitizeContactName(name);
  if (!decoded || isPlaceholderName(decoded)) return decoded;
  try {
    if (/%[0-9A-Fa-f]{2}/.test(decoded)) {
      decoded = decodeURIComponent(decoded.replace(/\+/g, " "));
    }
  } catch {
    /* garder tel quel */
  }
  return toNameCase(decoded);
}

/** Masque l'entreprise et tronque au titre cadre (ex. « Founder and CEO »). */
export function formatContactTitle(title: string, companyName = ""): string {
  let t = title.replace(/\s+/g, " ").trim();
  if (!t) return "";

  if (companyName) {
    const cn = companyName.trim();
    if (cn) {
      const escaped = cn.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      t = t.replace(new RegExp(`^${escaped}\\s*`, "i"), "").trim();
    }
  }

  const lines = title.split(/\n+/).map((line) => line.trim()).filter(Boolean);
  if (lines.length > 1) {
    const [first, ...rest] = lines;
    if (companyName && first.toLowerCase() === companyName.trim().toLowerCase()) {
      t = rest.join(" ").replace(/\s+/g, " ").trim();
    } else if (!isSeniorTitle(first) && rest.some((line) => isSeniorTitle(line) || EXEC_TITLE_PATTERNS.some((p) => p.test(line)))) {
      t = rest.join(" ").replace(/\s+/g, " ").trim();
    }
  }

  for (const pattern of EXEC_TITLE_PATTERNS) {
    const match = t.match(pattern);
    if (match?.[0]) {
      const words = match[0].split(/\s+/);
      const upper = new Set(["ceo", "cto", "cfo", "coo", "pdg", "vp", "dsi", "drh", "daf"]);
      const small = new Set(["and", "of", "the", "de", "du", "des", "la", "le"]);
      return words
        .map((word, i) => {
          const lw = word.toLowerCase();
          if (upper.has(lw)) return lw.toUpperCase();
          if (i > 0 && small.has(lw)) return lw;
          return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
        })
        .join(" ");
    }
  }

  const firstChunk = t.split(/[|·,;]/)[0]?.trim() ?? t;
  return firstChunk.length > 60 ? `${firstChunk.slice(0, 57)}…` : firstChunk;
}

export function hasCoordinates(c: Contact): boolean {
  return Boolean(
    (c.email && isValidEmail(c.email)) || c.linkedin_url?.trim() || c.phone?.trim()
  );
}

/** Même logique que le filtre API has_contact=true */
export function isOutreachContact(c: Contact): boolean {
  const name = (c.full_name || "").trim();
  const title = (c.job_title || "").trim();
  if (isPlaceholderName(name)) return false;
  if (isGenericName(name)) return false;
  if (!hasCoordinates(c)) return false;
  if (c.is_decision_maker || isSeniorTitle(title)) return true;
  if (name.split(/\s+/).length >= 2) return true;
  return Boolean(name.length >= 3 && name[0] === name[0].toUpperCase());
}

export function hasOutreachContact(lead: OutreachLead): boolean {
  const seen = new Set<string>();
  for (const c of [...lead.decision_makers, ...lead.contacts]) {
    const key = `${c.full_name}|${c.email}|${c.linkedin_url}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (isOutreachContact(c)) return true;
  }
  return false;
}

function contactScore(c: Contact): number {
  let score = c.confidence_score || 0;
  if (c.email && isValidEmail(c.email)) score += 50;
  if (c.linkedin_url) score += 35;
  if (c.phone) score += 10;
  if (c.is_decision_maker || isSeniorTitle(c.job_title)) score += 25;
  if (c.is_recruiter && !c.is_decision_maker) score -= 15;
  return score;
}

/** Contacts avec au moins une coordonnée ou un nom réel (hors placeholders). */
export function listDisplayContacts(lead: OutreachLead): Contact[] {
  const seen = new Set<string>();
  const pool: Contact[] = [];
  for (const c of [...lead.decision_makers, ...lead.contacts]) {
    const key = `${c.full_name}|${c.email}|${c.linkedin_url}|${c.phone}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (isPlaceholderName(c.full_name || "") && !hasCoordinates(c)) continue;
    if (isGenericName(c.full_name || "") && !hasCoordinates(c)) continue;
    pool.push(c);
  }
  return pool.sort((a, b) => {
    const score = (x: Contact) =>
      (isOutreachContact(x) ? 100 : 0) +
      (x.email ? 30 : 0) +
      (x.linkedin_url ? 20 : 0) +
      (x.phone ? 10 : 0) +
      (x.is_decision_maker ? 15 : 0);
    return score(b) - score(a);
  });
}

/** Meilleur contact cadre avec coordonnées exploitables. */
export function pickOutreachContact(lead: OutreachLead): Contact | undefined {
  const seen = new Set<string>();
  const pool: Contact[] = [];
  for (const c of [...lead.decision_makers, ...lead.contacts]) {
    const key = `${c.full_name}|${c.email}|${c.linkedin_url}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (isOutreachContact(c)) pool.push(c);
  }
  if (pool.length === 0) return undefined;
  return [...pool].sort((a, b) => contactScore(b) - contactScore(a))[0];
}

export function isValidContactEmail(email?: string): boolean {
  return Boolean(email && isValidEmail(email));
}

function isSeniorNamedContact(c: Contact): boolean {
  const name = (c.full_name || "").trim();
  if (!name || isPlaceholderName(name) || isGenericName(name)) return false;
  return c.is_decision_maker || isSeniorTitle(c.job_title || "");
}

/** Vue fusionnée : nom cadre + email/tél même s'ils viennent de « Contact entreprise ». */
export function resolveLeadContactView(lead: OutreachLead) {
  const pool = listDisplayContacts(lead);
  const outreach = pickOutreachContact(lead);
  const seniors = pool.filter(isSeniorNamedContact);
  const nameContact = outreach || seniors[0];
  const coordPool = outreach ? [outreach, ...pool] : [...seniors, ...pool];
  const email =
    coordPool.map((c) => c.email?.trim()).find((e) => e && isValidEmail(e)) || "";
  const phone = pickPreferredPhone(...coordPool.map((c) => c.phone?.trim() || ""));
  const linkedin_url =
    coordPool.map((c) => c.linkedin_url?.trim()).find((u) => u) || "";
  return { nameContact, email, phone, linkedin_url };
}

export function canEnrichLeadContact(lead: OutreachLead): boolean {
  if (pickOutreachContact(lead)) return true;
  return listDisplayContacts(lead).some(isSeniorNamedContact);
}

/** Clé personne par entreprise (évite Glenn Jarrad × 8 offres Safran). */
export function companyPersonKey(
  lead: OutreachLead,
  view: ReturnType<typeof resolveLeadContactView>
): string | null {
  const company = (lead.company?.name || "").trim().toLowerCase();
  if (!company) return null;
  const c = view.nameContact;
  const name = c?.full_name ? formatContactName(c.full_name).trim().toLowerCase() : "";
  if (!name || isPlaceholderName(name) || isGenericName(name)) return null;
  const li = (view.linkedin_url || c?.linkedin_url || "").trim().toLowerCase();
  const em = (view.email || c?.email || "").trim().toLowerCase();
  const fingerprint = li || em || name;
  return `${company}|${name}|${fingerprint}`;
}

/** Pour chaque lead : true = afficher le nom (première occurrence entreprise+personne). */
export function primaryContactDisplayByLeadId(leads: OutreachLead[]): Record<string, boolean> {
  const seen = new Set<string>();
  const out: Record<string, boolean> = {};
  for (const lead of leads) {
    if (!lead.id) continue;
    const view = resolveLeadContactView(lead);
    const key = companyPersonKey(lead, view);
    if (!key) {
      out[lead.id] = Boolean(
        view.nameContact?.full_name && !isPlaceholderName(view.nameContact.full_name || "")
      );
      continue;
    }
    if (seen.has(key)) {
      out[lead.id] = false;
    } else {
      seen.add(key);
      out[lead.id] = true;
    }
  }
  return out;
}
