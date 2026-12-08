"""Unit and optional live integration tests for the DB repository layer (API-03)."""

import os
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.db.client import SupabaseConfigError, create_server_supabase_client
from app.db.repositories import ClinicRepository


class _FakeQuery:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self._data = data

    def select(self, *_args: Any) -> "_FakeQuery":
        return self

    def insert(self, payload: dict[str, Any]) -> "_FakeQuery":
        self._data = [{"id": "00000000-0000-0000-0000-000000000001", **payload}]
        return self

    def delete(self) -> "_FakeQuery":
        return self

    def eq(self, *_args: Any) -> "_FakeQuery":
        return self

    def limit(self, *_args: Any) -> "_FakeQuery":
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=self._data)


class _FakeSupabaseClient:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self._rows = rows or []

    def table(self, _name: str) -> _FakeQuery:
        return _FakeQuery(self._rows)


def test_missing_supabase_credentials_raises_without_leaking_secrets() -> None:
    cfg = Settings(supabase_url=None, supabase_secret_key=None, _env_file=None)
    with pytest.raises(SupabaseConfigError) as exc_info:
        create_server_supabase_client(cfg)
    assert "SUPABASE_URL" in str(exc_info.value)
    assert "eyJ" not in str(exc_info.value)


def test_clinic_repository_list_and_create_with_fake_client() -> None:
    repo = ClinicRepository(_FakeSupabaseClient())  # type: ignore[arg-type]
    created = repo.create_clinic(name="Demo Clinic", phone_number="+910000000000")
    assert created["name"] == "Demo Clinic"
    assert created["timezone"] == "Asia/Kolkata"

    repo_with_row = ClinicRepository(_FakeSupabaseClient([created]))  # type: ignore[arg-type]
    clinics = repo_with_row.list_clinics()
    assert len(clinics) == 1
    assert clinics[0]["phone_number"] == "+910000000000"


_HAS_LIVE_SUPABASE = bool(
    os.getenv("SUPABASE_URL")
    and os.getenv("SUPABASE_SECRET_KEY")
    and "<your-" not in os.getenv("SUPABASE_URL", "")
)


@pytest.mark.skipif(
    not _HAS_LIVE_SUPABASE,
    reason="Live Supabase credentials not set in environment; skipping live DB check",
)
def test_live_supabase_clinic_roundtrip() -> None:
    cfg = Settings()
    client = create_server_supabase_client(cfg)
    repo = ClinicRepository(client)

    created = repo.create_clinic(
        name="API-03 Integration Test Clinic",
        phone_number="+910000009999",
    )
    try:
        clinics = repo.list_clinics(limit=20)
        assert any(c["id"] == created["id"] for c in clinics)
    finally:
        repo.delete_clinic(created["id"])
