class LeadsBaseException(Exception):
    """Base exception for all application errors."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


# ── Scraping ──────────────────────────────────────────────────────────────────

class ScrapingError(LeadsBaseException):
    """Raised when a scraper fails to fetch or parse data."""


class RateLimitError(ScrapingError):
    """Raised when a source rate-limits our requests."""


class AuthenticationError(ScrapingError):
    """Raised when a source requires authentication we don't have."""


class SourceUnavailableError(ScrapingError):
    """Raised when a source is temporarily down."""


class ParseError(ScrapingError):
    """Raised when HTML/JSON parsing fails unexpectedly."""


# ── AI Agents ─────────────────────────────────────────────────────────────────

class AnalysisError(LeadsBaseException):
    """Raised when the LLM fails to analyze a job post."""


class RecommendationError(LeadsBaseException):
    """Raised when the recommendation agent fails."""


class EnrichmentError(LeadsBaseException):
    """Raised when contact enrichment fails."""


# ── Notifications ─────────────────────────────────────────────────────────────

class NotificationError(LeadsBaseException):
    """Raised when a notification cannot be sent."""


class PushoverError(NotificationError):
    """Raised on Pushover delivery failures."""


class EmailError(NotificationError):
    """Raised on SendGrid delivery failures."""


# ── Database ──────────────────────────────────────────────────────────────────

class DatabaseError(LeadsBaseException):
    """Raised on database operation failures."""


class DuplicateJobPostError(DatabaseError):
    """Raised when trying to insert a job post that already exists."""


# ── Config ────────────────────────────────────────────────────────────────────

class ConfigurationError(LeadsBaseException):
    """Raised when required configuration is missing or invalid."""
