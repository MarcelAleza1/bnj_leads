"""Découverte site web + extraction contacts cadres sans API payante."""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import unquote, urljoin, urlparse

import httpx

from agents.search.base_search_agent import BaseSearchAgent
from core.constants import ContactSource, is_senior_executive_title
from core.logging_config import get_logger
from core.schemas import ContactCreate

log = get_logger(__name__)

_INVALID_EMAIL_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
    ".woff",
    ".woff2",
)
_GENERIC_LOCALS = frozenset(
    {
        "contact",
        "info",
        "hello",
        "bonjour",
        "support",
        "sales",
        "commercial",
        "recrutement",
        "rh",
        "hr",
        "careers",
        "jobs",
        "noreply",
        "no-reply",
        "donotreply",
    }
)
_CRAWL_PATHS = (
    "/",
    "/contact",
    "/contactez-nous",
    "/nous-contacter",
    "/about",
    "/about-us",
    "/a-propos",
    "/qui-sommes-nous",
    "/equipe",
    "/notre-equipe",
    "/team",
    "/direction",
    "/leadership",
    "/management",
    "/gouvernance",
    "/mentions-legales",
    "/fr/contact",
    "/fr/equipe",
    "/fr/qui-sommes-nous",
)
_NAME_TITLE_PATTERNS = (
    re.compile(
        r"(?P<name>[A-ZÀ-Ü][a-zà-ü]+(?:\s+[A-ZÀ-Ü][a-zà-ü'-]+)+)"
        r"\s*[,–—\-|·]\s*"
        r"(?P<title>(?:Directeur|Directrice|CEO|PDG|DSI|DRH|DAF|Président|"
        r"President|Founder|Fondateur|VP|Head of|Chief|Responsable)[^<\n]{0,90})",
        re.UNICODE,
    ),
    re.compile(
        r"(?P<title>(?:Directeur|Directrice|CEO|PDG|DSI|DRH|DAF|Président|"
        r"President|Founder|Fondateur|VP|Head of|Chief|Responsable)[^<\n]{0,70})"
        r"\s*[,–—\-|·]\s*"
        r"(?P<name>[A-ZÀ-Ü][a-zà-ü]+(?:\s+[A-ZÀ-Ü][a-zà-ü'-]+)+)",
        re.UNICODE,
    ),
)
_LINKEDIN_RE = re.compile(
    r"https?://(?:[\w.]+\.)?linkedin\.com/in/[\w\-_%]+/?",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


def is_valid_email(email: str) -> bool:
    if not email or "@" not in email:
        return False
    lower = email.lower().strip()
    if any(lower.endswith(s) for s in _INVALID_EMAIL_SUFFIXES):
        return False
    local, _, domain = lower.partition("@")
    if len(local) < 2 or "." not in domain or len(domain) < 4:
        return False
    if local in _GENERIC_LOCALS and not any(
        k in domain for k in ("gmail", "yahoo", "hotmail", "outlook")
    ):
        return True
    return True


def extract_emails(text: str, *, limit: int = 15) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for match in _EMAIL_RE.finditer(text or ""):
        email = match.group(0).lower().strip(".")
        if not is_valid_email(email) or email in seen:
            continue
        seen.add(email)
        result.append(email)
        if len(result) >= limit:
            break
    return result


def extract_mailto_emails(html: str) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for match in re.finditer(r'href=["\']mailto:([^"\'?\s>]+)', html or "", re.I):
        from urllib.parse import unquote

        email = unquote(match.group(1)).strip().lower()
        if is_valid_email(email) and email not in seen:
            seen.add(email)
            result.append(email)
    return result


def _page_emails(html: str, plain: str) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for email in extract_mailto_emails(html) + extract_emails(html) + extract_emails(plain):
        if email not in seen:
            seen.add(email)
            ordered.append(email)
    return ordered


def strip_html(html: str) -> str:
    text = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html or "")
    text = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", text)
    text = re.sub(r"(?is)<noscript[^>]*>.*?</noscript>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _slug_variants(company_name: str) -> list[str]:
    base = BaseSearchAgent.normalize_company_name(company_name)
    words = [w for w in base.split() if len(w) > 2][:3]
    variants: list[str] = []
    if words:
        variants.append("".join(words))
        variants.append("-".join(words))
        if len(words) >= 2:
            variants.append(words[0])
    seen: set[str] = set()
    out: list[str] = []
    for v in variants:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out[:4]


def _normalize_site(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith("http"):
        u = f"https://{u}"
    parsed = urlparse(u)
    if not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"


async def _reachable(http_client: httpx.AsyncClient, url: str) -> bool:
    try:
        resp = await http_client.head(url, follow_redirects=True)
        if resp.status_code < 400:
            return True
        resp = await http_client.get(url, follow_redirects=True)
        return resp.status_code < 400 and len(resp.text or "") > 200
    except Exception:
        return False


async def _duckduckgo_website(
    http_client: httpx.AsyncClient, company_name: str
) -> str:
    """Recherche HTML DuckDuckGo — sans clé API."""
    query = f"{company_name} site officiel"
    try:
        resp = await http_client.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0 (compatible; LeadsBot/1.0)"},
            follow_redirects=True,
        )
        if resp.status_code != 200:
            return ""
        for match in re.finditer(
            r'uddg=([^&"]+)|href="(https?://[^"]+)"',
            resp.text,
        ):
            raw = match.group(1) or match.group(2) or ""
            if not raw or "duckduckgo.com" in raw:
                continue
            from urllib.parse import unquote

            candidate = unquote(raw)
            if candidate.startswith("http") and _looks_like_company_site(
                candidate, company_name
            ):
                return _normalize_site(candidate)
    except Exception as e:
        log.debug("website.ddg_failed", company=company_name[:40], error=str(e))
    return ""


def _looks_like_company_site(url: str, company_name: str) -> bool:
    host = urlparse(url).netloc.lower().replace("www.", "")
    if not host or any(
        b in host
        for b in (
            "linkedin.com",
            "indeed.",
            "glassdoor.",
            "facebook.com",
            "twitter.com",
            "x.com",
            "youtube.com",
            "wikipedia.org",
            "societe.com",
            "verif.com",
            "pappers.fr",
        )
    ):
        return False
    slug = re.sub(r"[^a-z0-9]", "", company_name.lower())[:8]
    return not slug or slug[:4] in re.sub(r"[^a-z0-9]", "", host)


async def discover_website(
    http_client: httpx.AsyncClient,
    company_name: str,
    hint: str = "",
) -> tuple[str, str]:
    """
    Trouve le site officiel sans API.
    Retourne (website_url, domain).
    """
    if hint:
        site = _normalize_site(hint)
        if site and await _reachable(http_client, site):
            domain = BaseSearchAgent.guess_domain("", site)
            return site, domain

    if not company_name:
        return "", ""

    for slug in _slug_variants(company_name):
        for prefix in ("https://www.", "https://"):
            for suffix in (".fr", ".com", ".io", ".eu"):
                url = f"{prefix}{slug}{suffix}"
                if await _reachable(http_client, url):
                    log.debug("website.discovered_probe", company=company_name, url=url)
                    return url, f"{slug}{suffix}"

    ddg = await _duckduckgo_website(http_client, company_name)
    if ddg:
        return ddg, BaseSearchAgent.guess_domain("", ddg)

    return "", ""


_LINKEDIN_SLUG_ID = re.compile(
    r"^(?:ACo[A-Za-z0-9_-]+|[0-9a-f]{6,12}|\d{6,})$",
    re.I,
)


def _strip_linkedin_slug_id(raw: str) -> str:
    """Retire les segments ID LinkedIn en tête ou fin de slug (ex. herve-collet-59907a66)."""
    text = raw.strip()
    if not text:
        return text

    segments = re.split(r"[\-_]+", text)
    if len(segments) >= 2:
        changed = True
        while changed and len(segments) >= 2:
            changed = False
            if _LINKEDIN_SLUG_ID.match(segments[0]):
                segments = segments[1:]
                changed = True
            if len(segments) >= 2 and _LINKEDIN_SLUG_ID.match(segments[-1]):
                segments = segments[:-1]
                changed = True
        if segments:
            return "-".join(segments)

    return text


def sanitize_contact_name(name: str) -> str:
    """Retire les tokens ID LinkedIn en tête ou fin (ex. « Hervé Collet 59907a66 »)."""
    text = (name or "").strip()
    if not text:
        return text

    dash = re.match(r"^(.+?)\s+[—–-]\s+(.+)$", text)
    if dash:
        clean = _strip_linkedin_name_tokens(dash.group(1).strip())
        return f"{clean} — {dash.group(2).strip()}" if clean else dash.group(2).strip()

    return _strip_linkedin_name_tokens(text)


def _strip_linkedin_name_tokens(text: str) -> str:
    parts = text.split()
    while len(parts) >= 2 and _LINKEDIN_SLUG_ID.match(parts[0]):
        parts = parts[1:]
    while len(parts) >= 2 and _LINKEDIN_SLUG_ID.match(parts[-1]):
        parts = parts[:-1]
    return " ".join(parts).strip()


def _format_linkedin_name(slug: str) -> str:
    """Décode un slug LinkedIn (%C3%A9…) et normalise la casse."""
    raw = unquote(slug.strip())
    if "%" in raw:
        try:
            raw = unquote(raw)
        except Exception:
            pass
    raw = _strip_linkedin_slug_id(raw)
    raw = re.sub(r"[\-_]+", " ", raw).strip()
    return " ".join(part.capitalize() for part in raw.split())


_EXEC_TITLE_PATTERNS = (
    re.compile(r"(?:co-)?founder\s+and\s+ceo", re.I),
    re.compile(r"(?:co-)?founder(?:\s*&\s*ceo)?", re.I),
    re.compile(r"chief\s+[a-z]+\s+officer", re.I),
    re.compile(r"head\s+of\s+[a-z\s]{2,40}", re.I),
    re.compile(r"directeur(?:rice)?\s+général(?:e)?", re.I),
    re.compile(r"director\s+of\s+[a-z\s]{2,40}", re.I),
    re.compile(r"\bceo\b", re.I),
    re.compile(r"\bpdg\b", re.I),
)


def _title_case_exec(phrase: str) -> str:
    small = {"and", "of", "the", "de", "du", "des", "la", "le"}
    upper = {"ceo", "cto", "cfo", "coo", "pdg", "vp", "dsi", "drh", "daf"}
    parts: list[str] = []
    for i, word in enumerate(phrase.split()):
        lw = word.lower()
        if lw in upper:
            parts.append(lw.upper())
        elif i > 0 and lw in small:
            parts.append(lw)
        else:
            parts.append(word.capitalize())
    return " ".join(parts)


def _shorten_executive_title(title: str, company_name: str = "") -> str:
    """Retire l'entreprise et tronque au titre cadre (ex. Founder and CEO)."""
    raw = (title or "").strip()
    if not raw:
        return raw

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    cn = (company_name or "").strip()
    if len(lines) > 1 and cn:
        lines = [ln for ln in lines if ln.lower() != cn.lower()]
    t = re.sub(r"\s+", " ", " ".join(lines) if lines else raw).strip()

    if cn and t.lower().startswith(cn.lower()):
        t = t[len(cn) :].strip()

    for pattern in _EXEC_TITLE_PATTERNS:
        match = pattern.search(t)
        if match:
            return _title_case_exec(match.group(0))

    chunk = re.split(r"[|·,;]", t)[0].strip()
    return chunk[:60] + ("…" if len(chunk) > 60 else "")


def _extract_executives_from_text(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern in _NAME_TITLE_PATTERNS:
        for match in pattern.finditer(text):
            name = match.group("name").strip()
            title = match.group("title").strip()
            if len(name.split()) < 2:
                continue
            if not is_senior_executive_title(title):
                continue
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            found.append((name, title))
    return found


def _extract_linkedin_profiles(html: str) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for match in _LINKEDIN_RE.finditer(html or ""):
        url = match.group(0).rstrip("/") + "/"
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def _contact_from_context(
    name: str,
    title: str,
    *,
    email: str = "",
    phone: str = "",
    linkedin: str = "",
) -> ContactCreate:
    is_dm = is_senior_executive_title(title)
    is_recruiter = any(
        k in title.lower() for k in ("rh", "recrut", "talent", "ressources humaines")
    )
    score = 45
    if email:
        score += 25
    if linkedin:
        score += 20
    if phone:
        score += 10
    if is_dm:
        score += 15
    return ContactCreate(
        full_name=name,
        job_title=_shorten_executive_title(title),
        email=email or "",
        phone=phone or "",
        linkedin_url=linkedin or "",
        is_recruiter=is_recruiter,
        is_decision_maker=is_dm,
        confidence_score=min(score, 90),
        source=ContactSource.COMPANY_WEBSITE,
    )


async def scrape_company_contacts(
    http_client: httpx.AsyncClient,
    website: str,
    *,
    target_titles: list[str] | None = None,
    max_pages: int = 10,
) -> list[ContactCreate]:
    """Parcourt le site et extrait emails, téléphones, noms de cadres, LinkedIn."""
    base = _normalize_site(website)
    if not base:
        return []

    contacts: list[ContactCreate] = []
    seen_emails: set[str] = set()
    seen_names: set[str] = set()
    pages_fetched = 0

    for path in _CRAWL_PATHS:
        if pages_fetched >= max_pages:
            break
        page_url = urljoin(base + "/", path.lstrip("/"))
        try:
            resp = await http_client.get(page_url, follow_redirects=True)
            if resp.status_code >= 400:
                continue
            html = resp.text or ""
            if len(html) < 100:
                continue
            pages_fetched += 1
            plain = strip_html(html)
            page_emails = _page_emails(html, plain)
            page_phone = BaseSearchAgent.extract_phone(plain)

            for name, title in _extract_executives_from_text(plain):
                key = name.lower()
                if key in seen_names:
                    continue
                if target_titles and not _title_matches(title, target_titles):
                    continue
                seen_names.add(key)
                exec_email = _guess_email_for_name(name, page_emails)
                contacts.append(
                    _contact_from_context(
                        name,
                        title,
                        email=exec_email,
                        phone=page_phone if exec_email else "",
                        linkedin=_linkedin_near_name(html, name),
                    )
                )

            for email in page_emails:
                if email in seen_emails:
                    continue
                seen_emails.add(email)
                contacts.append(
                    ContactCreate(
                        full_name="Contact entreprise",
                        job_title="Contact site web",
                        email=email,
                        phone=page_phone,
                        is_decision_maker=False,
                        confidence_score=50,
                        source=ContactSource.COMPANY_WEBSITE,
                    )
                )

            if page_phone and not any(c.phone == page_phone for c in contacts):
                contacts.append(
                    ContactCreate(
                        full_name="Standard entreprise",
                        job_title="Téléphone général",
                        phone=page_phone,
                        is_decision_maker=False,
                        confidence_score=40,
                        source=ContactSource.COMPANY_WEBSITE,
                    )
                )

            for linkedin in _extract_linkedin_profiles(html):
                slug_raw = linkedin.rstrip("/").split("/")[-1]
                slug = sanitize_contact_name(_format_linkedin_name(slug_raw))
                if len(slug.split()) < 2:
                    continue
                if slug.lower() in seen_names:
                    continue
                seen_names.add(slug.lower())
                contacts.append(
                    ContactCreate(
                        full_name=slug,
                        job_title="Profil LinkedIn",
                        linkedin_url=linkedin,
                        is_decision_maker=True,
                        confidence_score=55,
                        source=ContactSource.COMPANY_WEBSITE,
                    )
                )
        except Exception as e:
            log.debug("website.page_failed", url=page_url, error=str(e))
            continue

    return _rank_contacts(contacts)


def _guess_email_for_name(name: str, emails: list[str]) -> str:
    parts = name.lower().split()
    if len(parts) < 2:
        return ""
    first, last = parts[0], parts[-1]
    for email in emails:
        local = email.split("@", 1)[0]
        if first in local and last[:3] in local:
            return email
        if local.startswith(f"{first}.{last[:1]}") or local.startswith(f"{first[0]}.{last}"):
            return email
    return ""


def _linkedin_near_name(html: str, name: str) -> str:
    """LinkedIn /in/ link dans un bloc HTML proche du nom."""
    parts = name.split()
    if not parts:
        return ""
    chunk_size = 800
    lower_html = html.lower()
    needle = parts[0].lower()
    idx = lower_html.find(needle)
    while idx >= 0:
        chunk = html[max(0, idx - 200) : idx + chunk_size]
        if all(p.lower() in chunk.lower() for p in parts[:2]):
            for match in _LINKEDIN_RE.finditer(chunk):
                return match.group(0)
        idx = lower_html.find(needle, idx + 1)
    return ""


def _title_matches(title: str, targets: list[str]) -> bool:
    title_lower = title.lower()
    for target in targets:
        t = target.lower()
        if t in title_lower or title_lower in t:
            return True
        for word in t.split():
            if len(word) > 3 and word in title_lower:
                return True
    return False


def _rank_contacts(contacts: list[ContactCreate]) -> list[ContactCreate]:
    def score(c: ContactCreate) -> int:
        s = c.confidence_score
        if c.is_decision_maker:
            s += 20
        if c.email:
            s += 15
        if c.linkedin_url:
            s += 10
        if c.full_name.startswith("Contact") or c.full_name.startswith("Standard"):
            s -= 10
        return s

    return sorted(contacts, key=score, reverse=True)[:12]
