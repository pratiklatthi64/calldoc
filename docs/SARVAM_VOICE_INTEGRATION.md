# Sarvam AI Voice Integration — Requirements & Checklist (`VOICE-01`)

> **Status:** `VOICE-01` Verified Against `docs.sarvam.ai` — Ready for `VOICE-02` (Mock Voice Adapter First)

## 1. Purpose

This document records the verified Sarvam AI API details, authentication requirements, language support, and testing plan before implementing the provider-neutral voice adapter (`VOICE-02`) and live integration (`VOICE-03`).

---

## 2. Verified Sarvam AI Capabilities (`docs.sarvam.ai`)

| Capability | Details |
|---|---|
| **Base URL** | `https://api.sarvam.ai` |
| **Authentication** | Header `api-subscription-key: <SARVAM_API_KEY>` (stored server-side in `.env`, never in `frontend/`) |
| **STT (Speech-to-Text)** | **Saaras v4** (`POST /speech-to-text` for REST <= 30s audio; WebSocket/Batch for streaming/longer audio) |
| **TTS (Text-to-Speech)** | **Bulbul v3 / v4 Flash** (Indian language voices, e.g., `shubh`, `ritu`, `aditya`, `priya`) |
| **Supported Languages** | `en-IN`, `hi-IN`, `bn-IN`, `ta-IN`, `te-IN`, `gu-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `pa-IN`, `od-IN` (`language_code="unknown"` for auto-detection) |

---

## 3. Selected MVP Integration Approach

1. **Provider-Neutral Voice Adapter (`VOICE-02`):**
   - Define an internal `VoiceAdapter` protocol in `agentic-ai/` (or `backend/fastapi/`):
     - `transcribe(audio_bytes: bytes, language_code: str = "en-IN") -> TranscriptionResult`
     - `synthesize(text: str, language_code: str = "en-IN") -> bytes`
2. **REST Turn-Based First (MVP):**
   - Start with turn-based REST (`<= 30s` audio clips per patient turn) before adding WebSocket streaming, keeping latency predictable and cost controlled.
3. **Mock-First Testing (`VOICE-02`):**
   - Build and test `MockVoiceAdapter` + `VoiceSessionCoordinator` against `AI-03`'s `ReceptionSessionRunner` **before** making live paid Sarvam API calls.
   - Test cases required: normal speech turn, silence/empty audio, unclear/low-confidence speech, backend/STT timeout, and mid-booking user interruption.

---

## 4. Required Secrets (Non-Secret Names Only)

- `SARVAM_API_KEY` — Server-side only (`.env` at repo root; already listed in `.env.example`).

---

## 5. Implementation Checklist (`VOICE-02` -> `VOICE-03`)

- [x] Verify Sarvam AI base URL, auth header, STT (`Saaras`), and TTS (`Bulbul`) models from official docs (`VOICE-01`).
- [ ] Build `VoiceAdapter` interface + `MockVoiceAdapter` + edge-case tests (`VOICE-02`).
- [ ] Connect `VoiceSessionCoordinator` to `ReceptionSessionRunner` (`AI-03`) and secured FastAPI tools (`VOICE-03`).
- [ ] Verify live Sarvam STT/TTS adapter with `SARVAM_API_KEY` in local `.env` (synthetic audio only).
