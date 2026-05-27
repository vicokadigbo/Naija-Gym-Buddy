from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_anon_key: str | None = None
    hf_api_token: str | None = None
    hf_model_id: str = "Qwen/Qwen2.5-7B-Instruct"
    memory_window_days: int = Field(default=7, ge=1, le=30)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    def require_supabase(self) -> tuple[str, str]:
        if not self.supabase_url:
            raise RuntimeError("SUPABASE_URL is required for database access.")
        if not self.supabase_service_role_key:
            raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required for database access.")
        url = self.supabase_url.rstrip("/")
        if "/rest/v1" in url:
            raise RuntimeError("SUPABASE_URL should be the project URL, not the REST URL. Use https://PROJECT_REF.supabase.co")
        return url, self.supabase_service_role_key

    def require_hugging_face(self) -> tuple[str, str]:
        if not self.hf_api_token:
            raise RuntimeError("HF_API_TOKEN is required for Hugging Face LLM calls.")
        return self.hf_api_token, self.hf_model_id


@lru_cache
def get_settings() -> Settings:
    return Settings()
