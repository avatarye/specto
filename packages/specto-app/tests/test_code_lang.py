"""The code view's pure helpers (ADR 0035): a file's language, its encoding and line
endings sniffed from its first bytes, its line count, and the line-range selection key
``<item key>#L<a>-L<b>``."""

from __future__ import annotations

from pathlib import Path

import pytest

from specto_app.views.code_lang import (
    count_lines,
    language_for,
    line_key,
    parse_line_key,
    sniff,
)
from specto_core.kinds import CODE_EXTENSIONS, CODE_NAMES


@pytest.mark.parametrize(
    ("path", "lang"),
    [
        ("a/main.py", "python"),
        ("a/types.pyi", "python"),
        ("k.c", "c"),
        ("k.H", "cpp"),
        ("k.cpp", "cpp"),
        ("Prog.cs", "csharp"),
        ("lib.rs", "rust"),
        ("main.go", "go"),
        ("app.mjs", "javascript"),
        ("app.tsx", "typescript"),
        ("init.lua", "lua"),
        ("lit.frag", "glsl"),
        ("pbr.glsl", "glsl"),
        ("tonemap.hlsl", "hlsl"),
        ("Base.usf", "hlsl"),
        ("blit.wgsl", "wgsl"),
        ("run.sh", "shell"),
        ("q.sql", "sql"),
        ("c.yaml", "yaml"),
        ("pyproject.toml", "toml"),
        ("setup.cfg", "ini"),
        ("docker/Dockerfile", "dockerfile"),
        ("x.dockerfile", "dockerfile"),
        ("Makefile", "makefile"),
        ("rules.mk", "makefile"),
        ("CMakeLists.txt", "cmake"),
        ("FindFoo.cmake", "cmake"),
        ("fix.diff", "diff"),
        ("fix.patch", "diff"),
        ("world.usda", "usda"),
        ("run.log", "log"),
        ("notes.txt", "plaintext"),
        ("blob.unknown", "plaintext"),
    ],
)
def test_the_language_of_a_file_by_extension_or_name(path: str, lang: str):
    assert language_for(path) == lang


def test_every_extension_and_name_the_code_locator_knows_has_a_language():
    """No source file the code kind claims shows as plain text (the core table and the
    view's agree)."""

    def path(e: str) -> str:
        return f"x/a{e}" if e.startswith(".") and e not in CODE_NAMES else f"x/{e}"

    plain = [e for e in (*CODE_EXTENSIONS, *CODE_NAMES) if language_for(path(e)) == "plaintext"]
    assert plain == [".gitignore", ".dockerignore"]  # globs and comments: nothing to colour


def test_a_shebang_names_the_language_of_a_file_without_one():
    assert language_for("bin/tool", first_line="#!/usr/bin/env python3") == "python"
    assert language_for("bin/tool", first_line="#!/bin/bash -e") == "shell"
    assert language_for("bin/tool", first_line="#!/usr/bin/env node") == "javascript"
    assert language_for("bin/tool", first_line="hello") == "plaintext"
    # an extension wins over a shebang
    assert language_for("a.lua", first_line="#!/bin/sh") == "lua"


def test_sniff_reads_the_encoding_and_line_endings_from_the_first_bytes():
    assert sniff(b"a = 1\nb = 2\n") == {
        "encoding": "utf-8",
        "bom": False,
        "eol": "LF",
        "binary": False,
    }
    assert sniff(b"a\r\nb\r\n")["eol"] == "CRLF"
    assert sniff(b"a\rb\r")["eol"] == "CR"
    assert sniff(b"a\r\nb\nc")["eol"] == "mixed"
    assert sniff(b"one line")["eol"] is None
    assert sniff(b"\xef\xbb\xbfx = 1\n") == {
        "encoding": "utf-8",
        "bom": True,
        "eol": "LF",
        "binary": False,
    }
    assert sniff("x = 'é'\r\n".encode("utf-16-le"))["binary"] is True  # no BOM: NULs
    le = b"\xff\xfe" + "x = 'é'\r\n".encode("utf-16-le")
    assert sniff(le) == {"encoding": "utf-16le", "bom": True, "eol": "CRLF", "binary": False}
    be = b"\xfe\xff" + "x\n".encode("utf-16-be")
    assert sniff(be)["encoding"] == "utf-16be" and sniff(be)["eol"] == "LF"
    assert sniff("café\n".encode("cp1252"))["encoding"] == "windows-1252"
    # a multi-byte character cut by the end of the sample is still utf-8
    assert sniff("abcé".encode()[:-1])["encoding"] == "utf-8"
    assert sniff(b"\x00\x01\x02ELF")["binary"] is True


def test_count_lines(tmp_path: Path):
    p = tmp_path / "a.py"
    p.write_bytes(b"")
    assert count_lines(p, "LF") == 0
    p.write_bytes(b"x")
    assert count_lines(p, None) == 1
    p.write_bytes(b"x\ny\n")
    assert count_lines(p, "LF") == 2
    p.write_bytes(b"x\ny")
    assert count_lines(p, "LF") == 2
    p.write_bytes(b"x\ry\r")
    assert count_lines(p, "CR") == 2
    p.write_bytes(b"\n".join(b"line %d" % i for i in range(50_000)))
    assert count_lines(p, "LF") == 50_000


def test_line_keys_round_trip():
    assert line_key("src/main", 12, 12) == "src/main#L12"
    assert line_key("src/main", 12, 20) == "src/main#L12-L20"
    assert line_key("src/main", 20, 12) == "src/main#L12-L20"
    assert parse_line_key("src/main#L12-L20") == ("src/main", (12, 20))
    assert parse_line_key("src/main#L12-20") == ("src/main", (12, 20))
    assert parse_line_key("src/main#L7") == ("src/main", (7, 7))
    assert parse_line_key("src/main#L20-L12") == ("src/main", (12, 20))
    assert parse_line_key("src/main") == ("src/main", None)
    assert parse_line_key("stage#/World/L1") == ("stage#/World/L1", None)  # not lines
    assert parse_line_key("a#L0") == ("a#L0", None)
