from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.constants import AppEnv


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────────────────────
    app_env: AppEnv = AppEnv.DEVELOPMENT
    app_debug: bool = False
    app_secret_key: str = Field(
        default="demo-secret-key-for-local-dashboard-only-32",
        min_length=32,
    )

    @property
    def is_development(self) -> bool:
        return self.app_env == AppEnv.DEVELOPMENT

    @property
    def is_production(self) -> bool:
        return self.app_env == AppEnv.PRODUCTION

    # ── Database ─────────────────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./leads.db"
    database_sync_url: str = "sqlite:///./leads.db"
    database_pool_size: int = 10
    database_max_overflow: int = 20

    # ── Redis ────────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # ── LLM Provider ─────────────────────────────────────────────────────
    # Choisir le provider: anthropic | openai | groq | ollama
    llm_provider: Literal["anthropic", "openai", "groq", "ollama"] = "groq"
    # Groq API id: openai/gpt-oss-120b, llama-3.3-70b-versatile, etc.
    llm_model: str = "openai/gpt-oss-120b"
    llm_max_tokens: int = 8192
    groq_reasoning_effort: Literal["low", "medium", "high"] = "medium"

    # ── API Keys (optionnelles selon le provider) ─────────────────────────
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    groq_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"

    # ── Pushover ─────────────────────────────────────────────────────────
    pushover_app_token: str = ""
    pushover_user_key: str = ""

    # ── SendGrid ─────────────────────────────────────────────────────────
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = "demo@localhost"
    sendgrid_from_name: str = "Machine à Lead"
    notification_email: str = "demo@localhost"

    # ── Sentry ───────────────────────────────────────────────────────────
    sentry_dsn: str = ""

    # ── Scheduler ────────────────────────────────────────────────────────
    scheduler_hour: int = Field(default=8, ge=0, le=23)
    scheduler_minute: int = Field(default=0, ge=0, le=59)
    scheduler_interval_hours: int = Field(default=1, ge=1, le=24)

    # ── Scraping ─────────────────────────────────────────────────────────
    scraper_max_concurrent: int = Field(default=5, ge=1, le=20)
    scraper_request_timeout: int = Field(default=30, ge=5, le=120)
    scraper_retry_attempts: int = Field(default=3, ge=1, le=5)
    scraper_rate_limit_delay: float = Field(default=2.0, ge=0.5, le=10.0)
    scraper_ssl_verify: bool = True
    scraper_http2: bool = False

    # ── Proxy (optional) ─────────────────────────────────────────────────
    http_proxy: str = ""
    https_proxy: str = ""

    # ── Recruitment scanning ───────────────────────────────────────────────
    recruitment_location: str = "France"
    recruitment_search_queries: str = (
        "développeur,data engineer,devops,architecte technique,DSI,"
        "ingénieur logiciel,lead tech,responsable informatique,Chef de projet IT"
    )
    recruitment_max_results_per_query: int = Field(default=10, ge=5, le=100)
    recruitment_max_pages: int = Field(default=1, ge=1, le=10)

    # ── Contact enrichment ───────────────────────────────────────────────────
    # False = site web entreprise uniquement (annonce + scrape, sans Hunter/Apollo)
    contact_enrich_use_apis: bool = False
    # Apollo + Kaspr automatique dès qu'un contact cadre est trouvé (scan / pipeline)
    pipeline_auto_apollo_kaspr: bool = False
    # Lance un scan Indeed + LinkedIn au démarrage de l'API (arrière-plan)
    auto_scan_on_startup: bool = False
    hunter_api_key: str = ""
    apollo_api_key: str = ""
    kaspr_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("KASPER_API_KEY", "KASPR_API_KEY"),
    )

    # ── Recherche web (intel entreprise / décisionnaires) ────────────────────
    web_research_enabled: bool = True
    web_research_max_queries: int = Field(default=5, ge=1, le=10)
    web_research_fetch_pages: int = Field(default=2, ge=0, le=5)

    @property
    def contact_uses_paid_apis(self) -> bool:
        return self.contact_enrich_use_apis and bool(
            self.hunter_api_key or self.apollo_api_key
        )

    # ── Feature flags ────────────────────────────────────────────────────────
    notifications_enabled: bool = False
    llm_analysis_enabled: bool = True
    recommendations_enabled: bool = False

    # ── API server ───────────────────────────────────────────────────────────
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1024, le=65535)

    @property
    def llm_enabled(self) -> bool:
        if not self.llm_analysis_enabled:
            return False
        if self.llm_provider == "ollama":
            return True
        if self.llm_provider == "anthropic":
            return bool(self.anthropic_api_key)
        if self.llm_provider == "openai":
            return bool(self.openai_api_key)
        if self.llm_provider == "groq":
            return bool(self.groq_api_key)
        return False

    @model_validator(mode="after")
    def sync_llm_model_with_provider(self) -> "Settings":
        """Évite d'appeler le mauvais provider si le modèle ne correspond pas."""
        defaults: dict[str, str] = {
            "anthropic": "anthropic/claude-sonnet-4-6",
            "openai": "openai/gpt-4o",
            "groq": "openai/gpt-oss-120b",
            "ollama": "ollama/llama3.1",
        }
        if self.llm_provider == "ollama":
            return self
        if self.llm_provider == "groq":
            if self.llm_model.startswith(("anthropic/", "openai/gpt-4")):
                object.__setattr__(self, "llm_model", defaults["groq"])
            return self
        prefix = f"{self.llm_provider}/"
        if not self.llm_model.startswith(prefix):
            object.__setattr__(self, "llm_model", defaults[self.llm_provider])
        return self

    @property
    def recruitment_queries_list(self) -> list[str]:
        return [q.strip() for q in self.recruitment_search_queries.split(",") if q.strip()]

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not (v.startswith("postgresql") or v.startswith("sqlite")):
            raise ValueError("DATABASE_URL must be PostgreSQL or SQLite")
        return v

    @property
    def proxy_config(self) -> dict[str, str] | None:
        if self.http_proxy or self.https_proxy:
            return {
                "http://": self.http_proxy or self.https_proxy,
                "https://": self.https_proxy or self.http_proxy,
            }
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
