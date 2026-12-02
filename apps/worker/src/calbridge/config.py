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
    # Fallback schedule interval when enqueueing due users (seconds).
    sync_interval_seconds: int = 300
    # How often the worker scheduler/claimer wakes up.
    queue_poll_seconds: int = 15
    # Max jobs this process runs at once.
    sync_concurrency: int = 4
    # Public base URL for Google push webhooks, e.g. https://daybridge-worker.fly.dev
    worker_public_url: str = ""
    worker_id: str = ""


def get_settings() -> Settings:
    return Settings()
