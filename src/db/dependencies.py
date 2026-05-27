from src.core.config import get_settings
from src.db.repository import SupabaseRepository
from src.db.supabase_client import get_supabase_client


def get_repository() -> SupabaseRepository:
    settings = get_settings()
    return SupabaseRepository(get_supabase_client(), settings.memory_window_days)
