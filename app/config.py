from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://assessment:assessment@localhost:5433/events_db"
    redis_url: str = "redis://localhost:6380"
    provider_a_api_key: str = "test-key-a"
    provider_b_api_key: str = "test-key-b"
    log_level: str = "INFO"
    env: str = "development"

    # Sync settings
    sync_cooldown_seconds: int = 3600  # 1 hour
    cache_ttl_seconds: int = 300       # 5 minutes


settings = Settings()
