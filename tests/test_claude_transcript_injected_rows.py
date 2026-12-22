"""Rows Claude Code injects as `user` must not split a turn."""

from __future__ import annotations

import json
from typing import Any

from telegram_bot.core.messages import t
from telegram_bot.core.tui.transcript import ClaudeTranscriptParser


def _user(content: Any, **extra: Any) -> str:
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}, **extra})


def _assistant(blocks: list[dict[str, Any]], stop: str, request: str) -> str:
    return json.dumps(
        {
            "type": "assistant",
            "requestId": request,
            "message": {"role": "assistant", "content": blocks, "stop_reason": stop},
        }
    )


def _run(rows: list[str]) -> list[tuple[str, str]]:
    parser = ClaudeTranscriptParser()
    events = []
    for row in rows:
        events.extend(parser.parse(row)[0])
    events.extend(parser.finish())
    return [(e.type, e.content) for e in events if e.type in ("turn_start", "result_message")]


def test_skill_body_injection_keeps_the_turn() -> None:
    rows = [
        _user("настрой топик"),
        _assistant(
            [{"type": "tool_use", "id": "toolu_1", "name": "Skill", "input": {}}], "tool_use", "r1"
        ),
        _user([{"type": "tool_result", "tool_use_id": "toolu_1", "content": "Launching skill"}]),
        _user(
            [{"type": "text", "text": "Base directory for this skill: /x"}],
            isMeta=True,
            sourceToolUseID="toolu_1",
        ),
        _assistant([{"type": "text", "text": "Готово"}], "end_turn", "r2"),
    ]
    assert _run(rows) == [("turn_start", ""), ("result_message", "Готово")]


def test_compact_summary_does_not_open_a_phantom_turn() -> None:
    rows = [
        _user("вопрос"),
        _assistant([{"type": "text", "text": "ответ"}], "end_turn", "r1"),
        _user(
            "This session is being continued from a previous conversation", isCompactSummary=True
        ),
        _user("следующий вопрос"),
        _assistant([{"type": "text", "text": "второй ответ"}], "end_turn", "r2"),
    ]
    results = _run(rows)
    assert ("result_message", t("ui.claude_no_text")) not in results
    assert results == [
        ("turn_start", ""),
        ("result_message", "ответ"),
        ("turn_start", ""),
        ("result_message", "второй ответ"),
    ]


def test_real_prompt_still_starts_a_turn() -> None:
    parser = ClaudeTranscriptParser()
    assert parser.is_turn_boundary(_user("привет"))
    assert not parser.is_turn_boundary(_user("summary", isCompactSummary=True))
    assert not parser.is_turn_boundary(_user([{"type": "text", "text": "skill"}], isMeta=True))
