"""Which agent a window runs (the S icon): ``auto``, the default, takes GitHub Copilot when
it is installed, else Claude Code, else none, and the icon says why (ADR 0032).

Installed means the provider's SDK imports and its CLI is found: Copilot's at
``SPECTO_COPILOT_CLI`` or ``copilot`` on PATH; Claude Code's as the legacy session finds
it (``prompt.session.system_cli``: ``SPECTO_AGENT_CLI``, ``SPECTO_CLAUDE_CLI``, then
``claude`` on PATH). The Agent SDK's bundled CLI does not count: it is a dependency of
Specto, not a Claude Code the user installed and signed in to, unless ``SPECTO_AGENT_CLI``
asks for it (``bundled``). ``--agent copilot`` or ``--agent claude`` runs that one only.

A Copilot CLI newer (or older) than the protocol the pinned Copilot SDK speaks is not
installed for Specto's purposes: a short handshake finds out, once per CLI build (path,
size, mtime) and SDK version, cached in Specto's user cache (``SPECTO_CACHE_DIR``
overrides it). ``auto`` then takes Claude Code; ``--agent copilot`` shows why on the icon.
A handshake that fails for another reason (a timeout, sign-in) does not block Copilot.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.metadata
import importlib.util
import json
import logging
import os
import shutil
import threading
from collections.abc import Mapping
from pathlib import Path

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
        cli = env.get("SPECTO_COPILOT_CLI", "").strip() or shutil.which(
            "copilot", path=env.get("PATH")
        )
        if not cli:
            return "GitHub Copilot CLI is not installed (install it and run copilot login)"
        return _protocol_problem(cli, env)
    if provider == "claude":
        if not _sdk("claude_agent_sdk"):
            return "the claude SDK is not installed"
        from .session import CLI_VAR, system_cli

        if env.get(CLI_VAR, "").strip() == "bundled" or system_cli(env):
            return ""
        return "Claude Code is not installed (install it and run claude /login)"
    return f"unknown agent {provider!r}"


HANDSHAKE_TIMEOUT_S = 15.0
PROTOCOL = "protocol version mismatch"


def _handshake(cli: str) -> str | None:
    """Start the Copilot SDK's client on ``cli`` and stop it: ``""`` when they agree,
    the SDK's message on a protocol mismatch, None when the start failed otherwise."""
    result: list[str | None] = [None]

    async def run() -> None:
        from copilot import CopilotClient, RuntimeConnection

        client = CopilotClient(
            connection=RuntimeConnection.for_stdio(path=cli, args=["--disable-builtin-mcps"]),
            use_logged_in_user=True,
        )
        try:
            await asyncio.wait_for(client.start(), HANDSHAKE_TIMEOUT_S)
            result[0] = ""
        except Exception as e:
            if PROTOCOL in str(e):
                result[0] = str(e).split(". Please")[0]
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(client.stop(), 5)

    # a thread of its own: the caller may already run an event loop; the SDK logs a
    # failed start with its traceback, which is the answer here, not an error
    sdk_log = logging.getLogger("copilot.client")
    level = sdk_log.level
    sdk_log.setLevel(logging.ERROR)
    try:
        worker = threading.Thread(target=lambda: asyncio.run(run()), daemon=True)
        worker.start()
        worker.join(HANDSHAKE_TIMEOUT_S + 10)
    finally:
        sdk_log.setLevel(level)
    return result[0]


def _cache_file(env: Mapping[str, str]) -> Path:
    root = env.get("SPECTO_CACHE_DIR", "").strip() or os.environ.get("SPECTO_CACHE_DIR", "")
    if not root:
        import platformdirs

        root = platformdirs.user_cache_dir("Specto", "Specto")
    return Path(root) / "copilot-handshake.json"


def _protocol_problem(cli: str, env: Mapping[str, str]) -> str:
    """Why the Copilot CLI at ``cli`` cannot serve the pinned SDK ("" when it can)."""
    path = Path(shutil.which(cli) or cli).resolve()
    try:
        st = path.stat()
        sdk = importlib.metadata.version("github-copilot-sdk")
    except (OSError, importlib.metadata.PackageNotFoundError):
        return ""  # the session's own start reports it
    key = f"{path}|{st.st_size}|{st.st_mtime_ns}|{sdk}"
    cache = _cache_file(env)
    try:
        known = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if key not in known:
        answer = _handshake(str(path))
        if answer is None:
            return ""
        known = {key: answer}  # one entry: the CLI build this machine has now
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(known) + "\n", encoding="utf-8")
        except OSError:
            pass
    if not known[key]:
        return ""
    return (
        f"GitHub Copilot CLI at {path} does not work with Specto's Copilot SDK {sdk} "
        f"({known[key]}); --agent auto uses Claude Code instead"
    )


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
