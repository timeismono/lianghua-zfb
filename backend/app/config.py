from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./private_fund_manager.db"
    cookie_secure: bool = False
    session_ttl_hours: int = 8
    app_env: str = "development"
    # Quant engine is opt-in. QUANT_ENABLED=false (default) makes every
    # /api/v1/quant/* endpoint answer 404; workers are internal-only.
    quant_enabled: bool = False
    quant_qlib_worker_url: str = "http://qlib-worker:8080/infer"
    quant_chronos_worker_url: str = "http://chronos-worker:8080/infer"
    quant_worker_timeout_seconds: float = 300.0
    quant_job_stale_seconds: int = 900
    quant_scheduler_poll_seconds: float = 5.0


settings = Settings()
