"""Access-filtered, source-grounded clinic knowledge retriever (AI-05)."""

import re
from typing import Any

from pydantic import BaseModel, Field

from app.observability import traceable_span

_STOPWORDS = {"the", "is", "are", "what", "when", "where", "do", "you", "your", "a", "an", "for", "to", "in", "of"}


class KnowledgeChunk(BaseModel):
    """Mirrors public.clinic_knowledge_chunks with access & freshness metadata."""

    id: str
    clinic_id: str
    patient_id: str | None = None  # None = public clinic FAQ; set = patient-scoped
    title: str
    content: str
    is_active: bool = True
    updated_at: str = "2026-12-08T00:00:00Z"


class RetrievalResult(BaseModel):
    grounded: bool
    answer: str
    sources: list[str] = Field(default_factory=list)


def _tokenize(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    return words - _STOPWORDS


class ClinicKnowledgeRetriever:
    """Retrieves only active, access-authorized chunks and grounds answers in sources."""

    def __init__(self, chunks: list[KnowledgeChunk] | None = None) -> None:
        self._chunks: list[KnowledgeChunk] = chunks if chunks is not None else default_clinic_chunks()

    @traceable_span("calldoc.rag.search", run_type="retriever")
    def search(
        self,
        query: str,
        clinic_id: str,
        patient_id: str | None = None,
        top_k: int = 2,
    ) -> RetrievalResult:
        query_tokens = _tokenize(query)
        if not query_tokens:
            return RetrievalResult(
                grounded=False,
                answer="I do not have verified clinic information for that question. Would you like to speak with our clinic staff?",
            )

        # 1. Enforce access control & freshness BEFORE scoring
        authorized_chunks = [
            c
            for c in self._chunks
            if c.is_active
            and c.clinic_id == clinic_id
            and (c.patient_id is None or c.patient_id == patient_id)
        ]

        # 2. Score authorized chunks by token overlap
        scored: list[tuple[int, KnowledgeChunk]] = []
        for chunk in authorized_chunks:
            chunk_tokens = _tokenize(f"{chunk.title} {chunk.content}")
            overlap = len(query_tokens & chunk_tokens)
            if overlap > 0:
                scored.append((overlap, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        top_chunks = [chunk for _, chunk in scored[:top_k]]

        if not top_chunks:
            return RetrievalResult(
                grounded=False,
                answer="I do not have verified clinic information on that. Would you like me to connect you with our clinic staff?",
            )

        # 3. Return source-grounded answer (never invent facts outside chunks)
        best = top_chunks[0]
        sources = [c.title for c in top_chunks]
        return RetrievalResult(
            grounded=True,
            answer=f"{best.content} (Source: {best.title})",
            sources=sources,
        )


def default_clinic_chunks() -> list[KnowledgeChunk]:
    """Approved synthetic clinic knowledge chunks for MVP testing."""
    return [
        KnowledgeChunk(
            id="chk-hours-1",
            clinic_id="clinic-demo-1",
            title="Clinic Hours",
            content="The clinic is open Monday to Saturday from 9:00 AM to 6:00 PM.",
            is_active=True,
        ),
        KnowledgeChunk(
            id="chk-loc-1",
            clinic_id="clinic-demo-1",
            title="Clinic Location",
            content="The clinic is located at Demo Health Centre, Main Road.",
            is_active=True,
        ),
        KnowledgeChunk(
            id="chk-policy-1",
            clinic_id="clinic-demo-1",
            title="Cancellation Policy",
            content="Appointments can be cancelled or rescheduled up to 2 hours before the visit.",
            is_active=True,
        ),
    ]
