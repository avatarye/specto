"""What the code view (ADR 0036) knows about a source file before the page sees it, with
no Qt: its language (a Monaco language id, by extension, whole name or shebang), its
encoding and line endings sniffed from its first bytes, its line count, and the
line-range selection key ``<item key>#L<a>-L<b>``.

The languages the page registers itself (Monaco has no grammar for them) are
``CUSTOM_LANGUAGES``; ``web/code/languages.js`` defines each.
"""

from __future__ import annotations

import codecs
import re
from pathlib import Path

from specto_core.kinds import kind_key

#: languages Monaco does not ship, defined by the page (``web/code/languages.js``)
CUSTOM_LANGUAGES: frozenset[str] = frozenset(
    {"glsl", "hlsl", "toml", "makefile", "cmake", "diff", "usda", "log"}
)

#: extension (lower case) -> Monaco language id
LANGUAGE_BY_EXT: dict[str, str] = {
    **dict.fromkeys((".py", ".pyi", ".pyw", ".bzl"), "python"),
    ".c": "c",
    **dict.fromkeys(
        (".h", ".cc", ".cpp", ".cxx", ".c++", ".hpp", ".hh", ".hxx", ".h++", ".inl", ".ipp"),
        "cpp",
    ),
    ".metal": "cpp",
    **dict.fromkeys((".cs", ".csx"), "csharp"),
    ".rs": "rust",
    ".go": "go",
    **dict.fromkeys((".js", ".mjs", ".cjs", ".jsx"), "javascript"),
    **dict.fromkeys((".ts", ".mts", ".cts", ".tsx"), "typescript"),
    ".lua": "lua",
    **dict.fromkeys(
        (
            ".glsl",
            ".vert",
            ".frag",
            ".geom",
            ".comp",
            ".tesc",
            ".tese",
            ".rgen",
            ".rchit",
            ".rmiss",
            ".rahit",
            ".rint",
            ".rcall",
            ".mesh",
            ".task",
        ),
        "glsl",
    ),
    **dict.fromkeys((".hlsl", ".hlsli", ".fx", ".fxh", ".usf", ".ush"), "hlsl"),
    ".wgsl": "wgsl",
    **dict.fromkeys((".sh", ".bash", ".zsh", ".ksh"), "shell"),
    **dict.fromkeys((".ps1", ".psm1"), "powershell"),
    **dict.fromkeys((".bat", ".cmd"), "bat"),
    ".sql": "sql",
    **dict.fromkeys((".yaml", ".yml"), "yaml"),
    ".toml": "toml",
    **dict.fromkeys((".ini", ".cfg", ".conf", ".properties"), "ini"),
    **dict.fromkeys((".json", ".jsonc", ".json5", ".geojson"), "json"),
    **dict.fromkeys((".xml", ".xsd"), "xml"),
    ".dockerfile": "dockerfile",
    **dict.fromkeys((".mk", ".make"), "makefile"),
    ".cmake": "cmake",
    ".gradle": "java",  # Groovy: no grammar in Monaco, Java's is the nearest
    **dict.fromkeys((".tf", ".hcl"), "hcl"),
    ".proto": "protobuf",
    **dict.fromkeys((".diff", ".patch"), "diff"),
    ".usda": "usda",
    ".java": "java",
    **dict.fromkeys((".kt", ".kts"), "kotlin"),
    ".scala": "scala",
    ".swift": "swift",
    **dict.fromkeys((".m", ".mm"), "objective-c"),
    ".rb": "ruby",
    ".php": "php",
    **dict.fromkeys((".pl", ".pm"), "perl"),
    ".r": "r",
    ".jl": "julia",
    ".dart": "dart",
    **dict.fromkeys((".ex", ".exs"), "elixir"),
    ".clj": "clojure",
    ".fsx": "fsharp",
    ".vb": "vb",
    ".css": "css",
    ".scss": "scss",
    ".less": "less",
    **dict.fromkeys((".graphql", ".gql"), "graphql"),
    ".sol": "sol",
    ".tcl": "tcl",
    ".v": "verilog",
    **dict.fromkeys((".sv", ".svh"), "systemverilog"),
    # the text locator's and the other text kinds'
    ".log": "log",
    ".md": "markdown",
    ".markdown": "markdown",
    **dict.fromkeys((".html", ".htm"), "html"),
}

#: whole file name (lower case) -> Monaco language id; tried before the extension
LANGUAGE_BY_NAME: dict[str, str] = {
    "dockerfile": "dockerfile",
    "containerfile": "dockerfile",
    "makefile": "makefile",
    "gnumakefile": "makefile",
    "cmakelists.txt": "cmake",
    "jenkinsfile": "java",
    "vagrantfile": "ruby",
    "gemfile": "ruby",
    "rakefile": "ruby",
    ".gitattributes": "ini",
    ".editorconfig": "ini",
}

#: interpreter in a ``#!`` line -> Monaco language id, for a file with no known name
LANGUAGE_BY_INTERPRETER: dict[str, str] = {
    "python": "python",
    "sh": "shell",
    "bash": "shell",
    "zsh": "shell",
    "ksh": "shell",
    "dash": "shell",
    "node": "javascript",
    "deno": "typescript",
    "lua": "lua",
    "ruby": "ruby",
    "perl": "perl",
    "pwsh": "powershell",
}

PLAIN = "plaintext"
_INTERP_RE = re.compile(r"^#!\s*(?:\S*/)?(?:env\s+(?:-\S+\s+)*)?([A-Za-z]+)")


def language_for(path: str, first_line: str = "") -> str:
    """The Monaco language id of ``path``: by its whole name (``Dockerfile``,
    ``CMakeLists.txt``), then its extension, then, for a file neither names, the
    interpreter in its ``#!`` ``first_line``; ``plaintext`` otherwise."""
    name = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    lang = LANGUAGE_BY_NAME.get(name) or LANGUAGE_BY_EXT.get(kind_key(name))
    if lang:
        return lang
    m = _INTERP_RE.match(first_line or "")
    if m:
        interp = re.sub(r"[\d.]+$", "", m.group(1).lower())
        return LANGUAGE_BY_INTERPRETER.get(interp, PLAIN)
    return PLAIN


#: bytes read to sniff the encoding and line endings
SNIFF_BYTES = 64 * 1024


def _decodes(data: bytes, encoding: str) -> bool:
    """``data`` decodes as ``encoding``; a character cut by the sample's end is fine."""
    try:
        codecs.getincrementaldecoder(encoding)().decode(data, final=False)
        return True
    except UnicodeDecodeError:
        return False


def sniff(head: bytes) -> dict[str, object]:
    """``{encoding, bom, eol, binary}`` from a file's first bytes. ``encoding`` is a
    WHATWG label the page's ``TextDecoder`` takes: a byte order mark decides it
    (``utf-8``, ``utf-16le``, ``utf-16be``), else UTF-8 when the bytes decode as UTF-8,
    else ``windows-1252`` (every byte decodes). ``binary``: a NUL byte without a UTF-16
    mark. ``eol``: ``LF``, ``CRLF``, ``CR``, ``mixed``, or None with no line break."""
    bom = False
    if head.startswith(b"\xef\xbb\xbf"):
        encoding, bom, text_bytes = "utf-8", True, head[3:]
    elif head.startswith(b"\xff\xfe"):
        encoding, bom, text_bytes = "utf-16le", True, head[2:]
    elif head.startswith(b"\xfe\xff"):
        encoding, bom, text_bytes = "utf-16be", True, head[2:]
    else:
        encoding = "utf-8" if _decodes(head, "utf-8") else "windows-1252"
        text_bytes = head
    binary = not bom and b"\x00" in head
    if encoding.startswith("utf-16"):
        text = text_bytes[: len(text_bytes) // 2 * 2].decode(encoding, errors="replace")
        crlf, lf, cr = text.count("\r\n"), text.count("\n"), text.count("\r")
    else:
        crlf, lf, cr = text_bytes.count(b"\r\n"), text_bytes.count(b"\n"), text_bytes.count(b"\r")
    lone_lf, lone_cr = lf - crlf, cr - crlf
    kinds = [k for k, n in (("CRLF", crlf), ("LF", lone_lf), ("CR", lone_cr)) if n]
    eol = None if not kinds else kinds[0] if len(kinds) == 1 else "mixed"
    return {"encoding": encoding, "bom": bom, "eol": eol, "binary": binary}


def count_lines(path: str | Path, eol: str | None, *, chunk: int = 1 << 20) -> int:
    """The lines of a single-byte-newline file (UTF-8, Windows-1252): its line breaks
    (CR for a CR file, LF otherwise), plus one when the last line has none; 0 for an
    empty file. Read in chunks, so a large file costs no memory."""
    sep = b"\r" if eol == "CR" else b"\n"
    n = 0
    last = b""
    with open(path, "rb") as f:
        while block := f.read(chunk):
            n += block.count(sep)
            last = block[-1:]
    if last and last != sep:
        n += 1
    return n


_LINE_KEY_RE = re.compile(r"^(?P<key>.+)#L(?P<a>[1-9]\d*)(?:-L?(?P<b>[1-9]\d*))?$")


def line_key(key: str, a: int, b: int) -> str:
    """``src/main#L12-L20`` (``#L12`` for one line): lines ``a`` to ``b`` of item
    ``key``, 1-based and inclusive, in either order."""
    a, b = min(a, b), max(a, b)
    return f"{key}#L{a}" if a == b else f"{key}#L{a}-L{b}"


def parse_line_key(value: str) -> tuple[str, tuple[int, int] | None]:
    """``("src/main", (12, 20))`` for ``src/main#L12-L20`` (or ``#L12-20``, or
    ``#L12`` as ``(12, 12)``); ``(value, None)`` for a key with no line range."""
    m = _LINE_KEY_RE.match(value)
    if m is None:
        return value, None
    a = int(m.group("a"))
    b = int(m.group("b") or a)
    return m.group("key"), (min(a, b), max(a, b))


__all__ = [
    "CUSTOM_LANGUAGES",
    "LANGUAGE_BY_EXT",
    "LANGUAGE_BY_NAME",
    "SNIFF_BYTES",
    "count_lines",
    "language_for",
    "line_key",
    "parse_line_key",
    "sniff",
]
