"""Which agent a window runs (the S icon): ``auto``, the default, takes GitHub Copilot when
it is installed, else Claude Code, else none, and the icon says why (ADR 0032).

Installed means the provider's SDK imports and its CLI is found: Copilot's at
``SPECTO_COPILOT_CLI`` or ``copilot`` on PATH; Claude Code's as the legacy session finds
it (``prompt.session.system_cli``: ``SPECTO_AGENT_CLI``, ``SPECTO_CLAUDE_CLI``, then
``claude`` on PATH). The Agent SDK's bundled CLI does not count: it is a dependency of
Specto, not a Claude Code the user installed and signed in to, unless ``SPECTO_AGENT_CLI``
asks for it (``bundled``). ``--agent copilot`` or ``--agent claude`` runs that one only.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from collections.abc import Mapping

AUTO = "auto"
PROVIDERS = ("copilot", "claude")
NONE_INSTALLED = (
    "no agent: neither GitHub Copilot CLI nor Claude Code is installed "
    "(install one and sign in: copilot login, or claude /login)"
)


def _sdk(package: str) -> bool:
    try:
        return importlib.util.find_spec(package) is not None
    except (ImportError, ValueError):
        return False


def missing(provider: str, environ: Mapping[str, str] | None = None) -> str:
    """Why ``provider`` cannot run here ("" when it can)."""
    env = os.environ if environ is None else environ
    if provider == "copilot":
        if not _sdk("copilot"):
            return "the copilot SDK is not installed"
        cli = env.get("SPECTO_COPILOT_CLI", "").strip()
        if not (cli or shutil.which("copilot", path=env.get("PATH"))):
            return "GitHub Copilot CLI is not installed (install it and run copilot login)"
        return ""
    if provider == "claude":
        if not _sdk("claude_agent_sdk"):
            return "the claude SDK is not installed"
        from .session import CLI_VAR, system_cli

        if env.get(CLI_VAR, "").strip() == "bundled" or system_cli(env):
            return ""
        return "Claude Code is not installed (install it and run claude /login)"
    return f"unknown agent {provider!r}"


def choose(spec: str, environ: Mapping[str, str] | None = None) -> tuple[str, str]:
    """``(provider, unavailable)``: the provider ``spec`` runs (``auto``: Copilot, else
    Claude Code) and why it cannot ("" when it can). With neither installed, ``auto``
    names copilot, the default, with :data:`NONE_INSTALLED`."""
    if spec != AUTO:
        return spec, missing(spec, environ)
    for provider in PROVIDERS:
        if not missing(provider, environ):
            return provider, ""
    return PROVIDERS[0], NONE_INSTALLED


__all__ = ["AUTO", "NONE_INSTALLED", "PROVIDERS", "choose", "missing"]
