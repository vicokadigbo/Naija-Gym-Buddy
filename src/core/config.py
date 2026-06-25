from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_env: str = "development"
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_anon_key: str | None = None
    llm_provider: str = "auto"
    hf_api_token: str | None = None
    hf_model_id: str = "Qwen/Qwen2.5-7B-Instruct"
    google_ai_studio_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "GOOGLE_AI_STUDIO_API_KEY",
            "GEMINI_API_KEY",
            "GOOGLE_API_KEY",
        ),
    )
    google_ai_studio_model_id: str = Field(
        default="gemini-3.5-flash",
        validation_alias=AliasChoices("GOOGLE_AI_STUDIO_MODEL_ID", "GEMINI_MODEL_ID"),
    )
    tavily_api_key: str | None = None
    memory_window_days: int = Field(default=7, ge=1, le=30)
    prompt_yaml_path: str = "src/prompts/prompt.yaml"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        populate_by_name=True,
    )

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    def require_supabase(self) -> tuple[str, str]:
        if not self.supabase_url:
            raise RuntimeError("SUPABASE_URL is required for database access.")
        if not self.supabase_service_role_key:
            raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required for database access.")
        url = self.supabase_url.rstrip("/")
        parsed_url = urlparse(url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise RuntimeError(
                "SUPABASE_URL must be a full project URL like https://PROJECT_REF.supabase.co"
            )
        if "/rest/v1" in url:
            raise RuntimeError("SUPABASE_URL should be the project URL, not the REST URL. Use https://PROJECT_REF.supabase.co")
        return url, self.supabase_service_role_key

    def require_hugging_face(self) -> tuple[str, str]:
        if not self.hf_api_token:
            raise RuntimeError("HF_API_TOKEN is required for Hugging Face LLM calls.")
        return self.hf_api_token, self.hf_model_id

    def require_llm(self) -> tuple[str, str, str]:
        provider = self.llm_provider.strip().lower().replace("-", "_")
        if provider == "auto":
            if self.hf_api_token:
                provider = "huggingface"
            elif self.google_ai_studio_api_key:
                provider = "google_ai_studio"
            else:
                raise RuntimeError("Configure HF_API_TOKEN or GOOGLE_AI_STUDIO_API_KEY for LLM calls.")

        if provider in {"huggingface", "hf"}:
            token, model_id = self.require_hugging_face()
            return "huggingface", token, model_id

        if provider in {"google_ai_studio", "google", "gemini", "ai_studio"}:
            if not self.google_ai_studio_api_key:
                raise RuntimeError(
                    "GOOGLE_AI_STUDIO_API_KEY or GEMINI_API_KEY is required for Google AI Studio LLM calls."
                )
            return "google_ai_studio", self.google_ai_studio_api_key, self.google_ai_studio_model_id

        raise RuntimeError("LLM_PROVIDER must be one of: auto, huggingface, google_ai_studio.")

    def get_prompt(self, prompt_name: str) -> str:
        path = Path(self.prompt_yaml_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        if self.is_development:
            _load_prompt_yaml.cache_clear()
        prompts = _load_prompt_yaml(str(path))
        prompt = prompts.get(prompt_name)
        if not prompt:
            raise RuntimeError(f"Prompt '{prompt_name}' was not found in {path}.")
        return prompt


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def _load_prompt_yaml(path: str) -> dict[str, str]:
    prompt_path = Path(path)
    if not prompt_path.exists():
        raise RuntimeError(f"Prompt YAML file was not found: {prompt_path}")

    prompts: dict[str, str] = {}
    current_name: str | None = None
    collecting_content = False
    content_lines: list[str] = []

    def flush_current() -> None:
        nonlocal current_name, collecting_content, content_lines
        if current_name is not None:
            content = "\n".join(content_lines).rstrip()
            if content:
                prompts[current_name] = content
        collecting_content = False
        content_lines = []

    for raw_line in prompt_path.read_text(encoding="utf-8").splitlines():
        if raw_line and not raw_line.startswith(" ") and raw_line.endswith(":"):
            flush_current()
            current_name = raw_line[:-1].strip()
            continue

        if current_name is None:
            continue

        stripped = raw_line.strip()
        if stripped in {"content: |", "content: |-"}:
            collecting_content = True
            continue

        if collecting_content:
            content_lines.append(raw_line[4:] if raw_line.startswith("    ") else raw_line)

    flush_current()
    return prompts
