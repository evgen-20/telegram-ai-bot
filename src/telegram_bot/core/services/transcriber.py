"""Deepgram async wrapper for voice message transcription."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from deepgram import AsyncDeepgramClient

from telegram_bot.core.config import Settings

logger = logging.getLogger(__name__)

_TRANSCRIPTION_TIMEOUT_SEC = 30
# Voice messages mix Russian speech with English tech terms, so the single-language
# model drops the terms it cannot spell in Cyrillic. `multi` enables Nova-3
# code-switching; the keyterms bias recognition toward names this bot hears daily.
_VOICE_LANGUAGE = "multi"
# `multi` auto-detects among ~55 languages and sometimes mislabels short Russian
# phrases as Belarusian, Hebrew or Persian. Hints bias detection toward the
# expected pair; anything outside it triggers a Russian-only retry.
_VOICE_LANGUAGE_HINTS = ["ru", "en"]
_FALLBACK_LANGUAGE = "ru"
# Letters that never appear in Russian or English text: non-Russian Cyrillic
# (Belarusian/Ukrainian) plus any script other than Cyrillic and Latin.
_FOREIGN_LETTERS = re.compile(
    r"[\u0456\u0457\u0454\u0491\u045E\u0406\u0407\u0404\u0490\u040E]"  # be/uk-only letters
    r"|[^\W\d_\u0000-\u024F\u0400-\u04FF]"  # letters outside Latin and Cyrillic
)
_KEYTERMS = [
    "Antigravity",
    "Gemini",
    "Claude",
    "Codex",
    "Anthropic",
    "Deepgram",
    "Telegram",
    "Tailscale",
    "tmux",
    "MCP",
    "CLI",
    "API",
    "Vertex",
    "Traefik",
    "Docker",
    "systemd",
    "GitHub",
    "OAuth",
    "VPN",
    "Jules",
]
_MEETING_TRANSCRIPTION_TIMEOUT_SEC = 600


class TranscriptionError(Exception):
    """Raised when transcription fails."""


class Transcriber:
    def __init__(self, settings: Settings) -> None:
        self._enabled = bool(settings.deepgram_api_key)
        self._client = (
            AsyncDeepgramClient(api_key=settings.deepgram_api_key) if self._enabled else None
        )

    async def transcribe(self, audio_data: bytes) -> str:
        """Transcribe audio bytes via Deepgram Nova-3.

        Returns transcript text (may be empty for non-speech audio).
        Raises TranscriptionError on API or network failures or if Deepgram is not configured.
        """
        if not self._enabled or self._client is None:
            raise TranscriptionError("Deepgram API key not configured")
        transcript, languages = await self._transcribe_voice(audio_data, multilingual=True)
        if _is_foreign(transcript, languages):
            logger.info(
                "Transcription detected unexpected languages %s, retrying with %s",
                languages,
                _FALLBACK_LANGUAGE,
            )
            transcript, _ = await self._transcribe_voice(audio_data, multilingual=False)
        logger.info("Transcription done, length=%d chars", len(transcript))
        return transcript

    async def _transcribe_voice(
        self, audio_data: bytes, *, multilingual: bool
    ) -> tuple[str, list[str]]:
        """Run one Deepgram request; return the transcript and detected languages."""
        assert self._client is not None
        extra: dict[str, Any] = (
            {
                "request_options": {
                    "additional_query_parameters": {"language_hint": _VOICE_LANGUAGE_HINTS}
                }
            }
            if multilingual
            else {}
        )
        try:
            response = await asyncio.wait_for(
                self._client.listen.v1.media.transcribe_file(
                    request=audio_data,
                    model="nova-3",
                    language=_VOICE_LANGUAGE if multilingual else _FALLBACK_LANGUAGE,
                    keyterm=_KEYTERMS,
                    smart_format=True,
                    **extra,
                ),
                timeout=_TRANSCRIPTION_TIMEOUT_SEC,
            )
        except TimeoutError:
            logger.warning("Deepgram transcription timed out after %ds", _TRANSCRIPTION_TIMEOUT_SEC)
            raise TranscriptionError("Deepgram transcription timed out") from None
        except Exception as exc:
            logger.warning("Deepgram API error: %s", exc)
            raise TranscriptionError(f"Deepgram API error: {exc}") from exc

        channels = response.results.channels
        if not channels or not channels[0].alternatives:
            logger.info("Transcription empty response (silence or corrupted audio)")
            return "", []

        alternative = channels[0].alternatives[0]
        transcript: str = alternative.transcript or ""
        languages = [str(lang) for lang in (getattr(alternative, "languages", None) or [])]
        return transcript, languages

    async def transcribe_meeting(
        self, audio_data: bytes, language: str = "ru"
    ) -> list[dict[str, Any]]:
        """Transcribe a meeting recording with speaker diarization.

        Returns a list of utterances, each with keys ``start`` (seconds),
        ``end``, ``speaker`` (int) and ``text``. May be empty for silence.
        Raises TranscriptionError on API/network failures.
        """
        if not self._enabled or self._client is None:
            raise TranscriptionError("Deepgram API key not configured")
        try:
            response = await asyncio.wait_for(
                self._client.listen.v1.media.transcribe_file(
                    request=audio_data,
                    model="nova-3",
                    language=language,
                    smart_format=True,
                    punctuate=True,
                    diarize=True,
                    utterances=True,
                ),
                timeout=_MEETING_TRANSCRIPTION_TIMEOUT_SEC,
            )
        except TimeoutError:
            logger.warning(
                "Deepgram meeting transcription timed out after %ds",
                _MEETING_TRANSCRIPTION_TIMEOUT_SEC,
            )
            raise TranscriptionError("Deepgram meeting transcription timed out") from None
        except Exception as exc:
            logger.warning("Deepgram API error (meeting): %s", exc)
            raise TranscriptionError(f"Deepgram API error: {exc}") from exc

        utterances = response.results.utterances or []
        segments: list[dict[str, Any]] = []
        for u in utterances:
            text = (u.transcript or "").strip()
            if not text:
                continue
            segments.append(
                {
                    "start": float(u.start or 0.0),
                    "end": float(u.end or 0.0),
                    "speaker": int(u.speaker) if u.speaker is not None else 0,
                    "text": text,
                }
            )
        logger.info("Meeting transcription done: %d segments", len(segments))
        return segments


def _is_foreign(transcript: str, languages: list[str]) -> bool:
    """Return True when a multilingual transcript strays outside Russian/English."""
    allowed = set(_VOICE_LANGUAGE_HINTS)
    if any(lang.split("-")[0].lower() not in allowed for lang in languages):
        return True
    return bool(_FOREIGN_LETTERS.search(transcript))
