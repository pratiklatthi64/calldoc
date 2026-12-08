"""Server-side Supabase client factory."""

from supabase import Client, create_client

from app.config import Settings


class SupabaseConfigError(RuntimeError):
    """Raised when required server-side Supabase credentials are missing."""


def create_server_supabase_client(settings: Settings) -> Client:
    """Create a server-side Supabase client using secret credentials.

    Never log or expose settings.supabase_secret_key.
    """
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise SupabaseConfigError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be set in environment configuration"
        )
    return create_client(settings.supabase_url, settings.supabase_secret_key)
