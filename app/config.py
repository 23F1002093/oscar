from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent

APP_NAME = "Oscar"
TAGLINE = "Show up without showing up"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True)

    anthropic_api_key: str = ""
    user_name: str = "Me"
    model: str = "claude-opus-5-5"

    discord_bot_token: str = ""
    discord_user_id: int | None = None
    escalation_timeout_seconds: int = 90

    recall_api_key: str = ""
    recall_region: str = "us-west-2"
    public_base_url: str = ""

    google_client_secrets_file: str = "config/google_client_secret.json"

    # Server mode: set a password and the dashboard asks for it (instead of "this computer only").
    dashboard_password: str = ""
    dashboard_password_hash: str = ""  # preferred: "pbkdf2:<iterations>:<salt hex>:<hash hex>" (see oscar-set-password)
    session_secret: str = ""       # signs the login cookie; set a long random value on the server
    session_days: int = 30

    data_dir: Path = ROOT / "data"
    rules_file: Path = ROOT / "config" / "rules.yaml"

    @property
    def bot_name(self) -> str:
        """Name shown in the meeting. Always says it's an AI and whose assistant it is."""
        return f"{APP_NAME} ({self.user_name}'s AI assistant)"


@lru_cache
def get_settings() -> Settings:
    return Settings()
