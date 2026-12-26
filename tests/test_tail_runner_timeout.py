"""The 6h tail timeout must not close a Claude turn that is still running."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from telegram_bot.core.services import tail_runner as tr
from telegram_bot.core.services.cc_events import StreamEvent


@dataclass
class _State:
    session_name: str = "cc-test"
    session_id: str | None = None
    offset: int = 0
    provider: str = "claude"


def _write_mid_turn(path: Path) -> None:
    rows: list[dict[str, Any]] = [
        {"type": "user", "message": {"role": "user", "content": "долгая задача"}},
        {
            "type": "assistant",
            "requestId": "r1",
            "message": {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}],
                "stop_reason": "tool_use",
            },
        },
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


async def _run(path: Path, *, alive: bool) -> list[StreamEvent]:
    events: list[StreamEvent] = []
    runner = tr.TailRunner(
        channel_key=(1, 2),
        state=_State(),
        output_path=path,
        on_event=events.append,
        cancel_event=asyncio.Event(),
        save_state=lambda: None,
        tmux_alive=lambda _name: alive,
        existence_deadline=time.monotonic() + 5,
    )
    await asyncio.wait_for(runner.run(), timeout=10)
    return events


async def test_timeout_mid_turn_posts_no_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "t.jsonl"
    _write_mid_turn(path)
    monkeypatch.setattr(tr, "TAIL_TIMEOUT", 0.3)
    events = await _run(path, alive=True)
    assert not [e for e in events if e.type == "result_message"]


async def test_tmux_death_mid_turn_still_closes_the_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "t.jsonl"
    _write_mid_turn(path)
    events = await _run(path, alive=False)
    assert [e for e in events if e.type == "result_message"]


async def test_diagnostic_notice_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "t.jsonl"
    _write_mid_turn(path)
    with caplog.at_level("WARNING", logger=tr.__name__):
        await _run(path, alive=False)
    assert "diagnostic notice channel=(1, 2)" in caplog.text
