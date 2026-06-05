from enum import Enum


class AppEnv(str, Enum):
    DEVELOPMENT = "development"
    PRODUCTION = "production"


class EmploymentType(str, Enum):
    CDI = "CDI"
    CDD = "CDD"
    INTERIM = "INTERIM"
    FREELANCE = "FREELANCE"
    STAGE = "STAGE"
    ALTERNANCE = "ALTERNANCE"
    REMOTE = "REMOTE"
    OTHER = "OTHER"


class JobStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


class CompanySize(str, Enum):
    MICRO = "1-10"
    SMALL = "11-50"
    MEDIUM = "51-200"
    LARGE = "201-500"
    ENTERPRISE = "501-1000"
    CORPORATE = "1000+"
    UNKNOWN = "UNKNOWN"


class SourceCategory(str, Enum):
    JOB_BOARD = "JOB_BOARD"
    SOCIAL = "SOCIAL"
    COMPANY_PAGE = "COMPANY_PAGE"
    ENRICHMENT = "ENRICHMENT"
    OTHER = "OTHER"


class SourceType(str, Enum):
    NATIONAL = "NATIONAL"
    INTERNATIONAL = "INTERNATIONAL"


class ContactSource(str, Enum):
    JOB_POST = "JOB_POST"
    COMPANY_WEBSITE = "COMPANY_WEBSITE"
    HUNTER = "HUNTER"
    APOLLO = "APOLLO"
    KASPR = "KASPR"
    LINKEDIN = "LINKEDIN"
    LLM_INFERENCE = "LLM_INFERENCE"
    MANUAL = "MANUAL"
    OTHER = "OTHER"


class PriorityLevel(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class NotificationChannel(str, Enum):
    PUSHOVER = "PUSHOVER"
    EMAIL = "EMAIL"


class NotificationStatus(str, Enum):
    SENT = "SENT"
    FAILED = "FAILED"
    PENDING = "PENDING"


class SearchRunStatus(str, Enum):
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"


class RecommendationStatus(str, Enum):
    PENDING = "PENDING"
    NOTIFIED = "NOTIFIED"
    DISMISSED = "DISMISSED"


# Secteurs cibles pour le matching
INDUSTRIES = [
    "Technologie",
    "Finance & Assurance",
    "Industrie & Manufacturing",
    "Commerce & Distribution",
    "Santé",
    "Conseil & Services B2B",
    "Immobilier & Construction",
    "Énergie",
    "Télécoms",
    "Transport & Logistique",
    "Média & Communication",
    "Agroalimentaire",
    "RH & Recrutement",
    "Autre",
]

# Titres typiques de décisionnaires / hauts cadres en France
DECISION_MAKER_TITLES = [
    "CEO",
    "Directeur Général",
    "DG",
    "Président",
    "Directeur Financier",
    "DAF",
    "DRH",
    "Directeur des Ressources Humaines",
    "Directeur Commercial",
    "Directeur des Achats",
    "Directeur Marketing",
    "Directeur IT",
    "DSI",
    "Directeur des Opérations",
    "COO",
    "Fondateur",
    "Associé Gérant",
]

# Mots-clés élargis — tout haut cadre contactable (pas seulement le DG)
SENIOR_EXECUTIVE_KEYWORDS: tuple[str, ...] = (
    "directeur",
    "directrice",
    "director",
    "head of",
    "vp ",
    "vice president",
    "vice-président",
    "president",
    "président",
    "chief",
    "cfo",
    "cto",
    "cio",
    "cmo",
    "coo",
    "founder",
    "fondateur",
    "fondatrice",
    "associé",
    "associée",
    "partner",
    "gérant",
    "gerant",
    "responsable",
    "manager",
    "chef de",
    "pdg",
    "ceo",
    "daf",
    "dsi",
    "drh",
    "lead ",
    "senior ",
    "haut responsable",
)

JUNIOR_TITLE_KEYWORDS: tuple[str, ...] = (
    "stagiaire",
    "intern",
    "assistant",
    "assistante",
    "alternant",
    "alternante",
    "junior",
    "apprenti",
)


def is_senior_executive_title(title: str) -> bool:
    """True si le titre correspond à un haut cadre (pas forcément le DG)."""
    if not title or not title.strip():
        return False
    t = title.lower()
    if any(k in t for k in JUNIOR_TITLE_KEYWORDS):
        return False
    if any(dm.lower() in t for dm in DECISION_MAKER_TITLES):
        return True
    return any(k in t for k in SENIOR_EXECUTIVE_KEYWORDS)

FRENCH_REGIONS = [
    "Île-de-France",
    "Auvergne-Rhône-Alpes",
    "Provence-Alpes-Côte d'Azur",
    "Occitanie",
    "Nouvelle-Aquitaine",
    "Grand Est",
    "Hauts-de-France",
    "Normandie",
    "Bretagne",
    "Pays de la Loire",
    "Centre-Val de Loire",
    "Bourgogne-Franche-Comté",
    "Corse",
]

DEFAULT_RECRUITMENT_QUERIES = [
    "directeur",
    "CEO",
    "DRH",
    "responsable achats",
    "directeur commercial",
    "directeur marketing",
    "directeur financier",
]
