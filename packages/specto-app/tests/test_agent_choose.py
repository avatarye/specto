"""Which agent a window runs (``specto_app.prompt.choose``): ``auto`` takes GitHub Copilot
when it is installed, else Claude Code, else none with a reason; an explicit provider
runs that one only."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from specto_app.prompt import choose


def tool(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.exe" if sys.platform == "win32" else name)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def sdks(monkeypatch):
    """Both SDKs import unless a test says otherwise."""
    present = {"copilot": True, "claude_agent_sdk": True}
    monkeypatch.setattr(choose, "_sdk", lambda package: present[package])
    return present


def env_with(*folders: Path) -> dict[str, str]:
    return {"PATH": os.pathsep.join(str(f) for f in folders)}


def test_auto_takes_copilot_when_it_is_installed(tmp_path, sdks):
    env = env_with(tmp_path / "a", tmp_path / "b")
    tool(tmp_path / "a", "copilot")
    tool(tmp_path / "b", "claude")
    assert choose.choose("auto", env) == ("copilot", "")


def test_auto_falls_back_to_claude_code_without_copilot(tmp_path, sdks):
    tool(tmp_path, "claude")
    assert choose.choose("auto", env_with(tmp_path)) == ("claude", "")


def test_auto_falls_back_when_the_copilot_sdk_is_missing(tmp_path, sdks):
    tool(tmp_path, "copilot")
    tool(tmp_path, "claude")
    sdks["copilot"] = False
    assert choose.choose("auto", env_with(tmp_path)) == ("claude", "")


def test_auto_with_neither_installed_is_an_error_naming_both(tmp_path, sdks):
    provider, why = choose.choose("auto", env_with(tmp_path))
    assert provider == "copilot" and why == choose.NONE_INSTALLED
    assert "Copilot" in why and "Claude Code" in why


def test_the_bundled_claude_cli_alone_is_not_an_installed_claude_code(tmp_path, sdks):
    # the Agent SDK always ships one; it is Specto's dependency, not the user's install
    assert choose.missing("claude", env_with(tmp_path)).startswith("Claude Code is not installed")
    env = {**env_with(tmp_path), "SPECTO_AGENT_CLI": "bundled"}
    assert choose.missing("claude", env) == ""


def test_the_cli_variables_count_as_installed(tmp_path, sdks):
    env = {**env_with(tmp_path), "SPECTO_COPILOT_CLI": str(tmp_path / "my-copilot")}
    assert choose.choose("auto", env) == ("copilot", "")


def test_an_explicit_provider_never_falls_back(tmp_path, sdks):
    tool(tmp_path, "claude")
    provider, why = choose.choose("copilot", env_with(tmp_path))
    assert provider == "copilot" and "Copilot CLI is not installed" in why
    assert choose.choose("claude", env_with(tmp_path)) == ("claude", "")


def test_specto_agent_env_sets_the_default_agent(monkeypatch):
    """SPECTO_AGENT is the machine's default for --agent; the flag still wins."""
    from specto_app.main import build_parser

    monkeypatch.delenv("SPECTO_AGENT", raising=False)
    assert build_parser().parse_args([]).agent == "auto"
    monkeypatch.setenv("SPECTO_AGENT", "claude")
    assert build_parser().parse_args([]).agent == "claude"
    assert build_parser().parse_args(["--agent", "copilot"]).agent == "copilot"
    monkeypatch.setenv("SPECTO_AGENT", "  ")
    assert build_parser().parse_args([]).agent == "auto"
