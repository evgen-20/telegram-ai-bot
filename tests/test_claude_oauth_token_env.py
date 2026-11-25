from pathlib import Path

import pytest

from telegram_bot.core.services import providers


@pytest.fixture
def token_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "oauth-token"
    monkeypatch.setenv("CLAUDE_OAUTH_TOKEN_FILE", str(path))
    return path


def test_claude_process_gets_token_from_file(token_file: Path) -> None:
    token_file.write_text("sk-ant-oat01-test\n", encoding="utf-8")
    env = providers.agent_process_env(binary="/home/u/.local/bin/claude", base_env={})
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat01-test"


def test_codex_and_generic_env_never_get_token(token_file: Path) -> None:
    token_file.write_text("sk-ant-oat01-test", encoding="utf-8")
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in providers.agent_process_env(
        binary="/home/u/.local/bin/codex", base_env={}
    )
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in providers.agent_process_env(base_env={})


@pytest.mark.parametrize("content", [None, "", "  \n"])
def test_missing_or_empty_token_file_falls_back(token_file: Path, content: str | None) -> None:
    if content is not None:
        token_file.write_text(content, encoding="utf-8")
    env = providers.agent_process_env(binary="/home/u/.local/bin/claude", base_env={})
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in env


def test_service_env_token_is_not_passed_through(token_file: Path) -> None:
    env = providers.agent_process_env(
        binary="/home/u/.local/bin/codex",
        base_env={"CLAUDE_CODE_OAUTH_TOKEN": "leak", "HOME": "/home/u"},
    )
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in env
