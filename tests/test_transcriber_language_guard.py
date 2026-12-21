"""Voice transcription retries in Russian when multi mode drifts to other languages."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from telegram_bot.core.services import transcriber as tr


def _response(text: str, languages: list[str] | None) -> Any:
    alt = SimpleNamespace(transcript=text, languages=languages)
    return SimpleNamespace(results=SimpleNamespace(channels=[SimpleNamespace(alternatives=[alt])]))


class _FakeMedia:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    async def transcribe_file(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.responses.pop(0)


def _transcriber(media: _FakeMedia) -> tr.Transcriber:
    t = tr.Transcriber.__new__(tr.Transcriber)
    t._enabled = True
    t._client = SimpleNamespace(listen=SimpleNamespace(v1=SimpleNamespace(media=media)))  # type: ignore[assignment]
    return t


async def test_russian_english_mix_is_kept() -> None:
    media = _FakeMedia([_response("Перезапусти tmux в топике", ["ru", "en"])])
    assert await _transcriber(media).transcribe(b"x") == "Перезапусти tmux в топике"
    assert len(media.calls) == 1
    call = media.calls[0]
    assert call["language"] == "multi"
    assert call["request_options"]["additional_query_parameters"]["language_hint"] == ["ru", "en"]


@pytest.mark.parametrize(
    ("text", "languages"),
    [
        ("Задавай вопросы па аднаму, \u0456 я буду даваць", ["ru", "be"]),
        ("па аднаму \u0456 даваць", None),
        ("Што мы обсуждаем в этом топיке?", None),
        ("بریزه گرژیلیا", None),
    ],
)
async def test_foreign_detection_retries_in_russian(text: str, languages: list[str] | None) -> None:
    media = _FakeMedia([_response(text, languages), _response("по-русски", None)])
    assert await _transcriber(media).transcribe(b"x") == "по-русски"
    assert len(media.calls) == 2
    assert media.calls[1]["language"] == "ru"
    assert "request_options" not in media.calls[1]
