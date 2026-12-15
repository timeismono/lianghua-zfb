from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./private_fund_manager.db"
    cookie_secure: bool = False
    session_ttl_hours: int = 8
    app_env: str = "development"


settings = Settings()
