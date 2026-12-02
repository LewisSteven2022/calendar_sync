from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    worker_secret: str = "dev-worker-secret"
    app_encryption_key: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    host: str = "0.0.0.0"
    port: int = 8080
    # Background loop interval for checking Apple/Google for new or changed events.
    sync_interval_seconds: int = 1800


def get_settings() -> Settings:
    return Settings()
