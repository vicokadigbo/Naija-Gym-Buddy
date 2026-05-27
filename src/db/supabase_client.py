from functools import lru_cache

from supabase import Client, create_client

from src.core.config import get_settings


@lru_cache
def get_supabase_client() -> Client:
    url, key = get_settings().require_supabase()
    return create_client(url, key)
