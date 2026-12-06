---
status: accepted
date: 2026-11-28
---

# Source files open in a read-only code view, Monaco with a `code` data kind

Amends ADR 0023 decision 2 (plain-text kinds go to the json inspector). Builds on ADR 0014 (ports) and ADR 0020 (roles).

## Context

Code is one of the data types agents produce (DESIGN.md), but before this a `.py`, `.rs`, `.glsl` or `Dockerfile` had no data kind: a double-click opened the `text` view saying "Not supported". Plain text (`.txt`, `.yaml`, `.toml`, `.log`) opened in the json inspector, which shows it in Monaco without line selection, minimap or a language beyond YAML. Nothing let the agent and the user point at lines of a file.

Three shapes were on the table: extend the `text` view (a short string the document carries), add a highlighter to Qt Quick (a `QSyntaxHighlighter` over a `TextEdit`), or a web view on the Monaco build already vendored for the json view.

## Decision

1. **A `code` view type**, role viewer, a web view on the vendored Monaco (0.52.2), read-only (`readOnly`, `domReadOnly`, no save path anywhere). It shows the picked item of its collection (or the first) and steps through the rest, like the json view whose host it extends. Monaco gives what was asked for at no cost of ours: highlighting for 80 languages, line numbers, folding, find (Ctrl+F), go to line (Ctrl+G), the minimap, word wrap, sticky scroll and a virtualised view that scrolls a 50,000-line file at 60 fps (measured below). The footer carries step, the name, the language, encoding, line endings and line count, and three toggles: fold all, minimap (`params.minimap`) and wrap (`params.wrap`).
2. **A `code` data kind** with its own locator: `CODE_EXTENSIONS` (Python, C/C++, C#, Rust, Go, JS/TS, Lua, GLSL/HLSL/WGSL/Metal, shell, SQL, INI, XML, build files, diffs, USDA and other languages Monaco knows) and, new to locators, `names`: whole file names for files with no extension (`Dockerfile`, `Makefile`, `.gitignore`). Its kinds are `code, text`, so every view that reads text keeps reading source files. Its priority is 5, the text locator's: `.usda` stays a stage first (`usd_stage_ref` at 10), so a double-click still opens the usd view and only a code view linked to it shows its source. Screened with `@code`.
3. **The code view accepts `code` and `text`**, so by ADR 0023's narrowest-wins rule a plain-text file's dedicated view is now the code view, not the json inspector; markdown, html, json and geojson keep their narrower views. The preview renders `code` and `text` with the code view's renderer.
4. **The host decides what Monaco cannot know**: the language (by whole name, then extension, then a `#!` line; `code_lang.language_for`), the encoding sniffed from the first 64 KB (a byte order mark, else UTF-8 when it decodes, else Windows-1252; the page decodes the bytes with `TextDecoder` under that label), the line endings (`LF`, `CRLF`, `CR`, `mixed`), the line count, and a NUL byte without a UTF-16 mark refuses the file as binary. Eight languages Monaco lacks get small Monarch grammars in the page: GLSL, HLSL, TOML, Makefile, CMake, unified diff, USDA and logs.
5. **Large files are capped, not refused.** The page loads at most 16 MB (`MAX_SHOWN_BYTES`) through the items host's `?range=`; a larger file shows its head with a notice naming both sizes, and `snap` reports `truncated`. A part the items host cannot serve as a role (no extension, `.c++`) comes inline under the same cap.
6. **Lines are addressed as `<item key>#L<a>-L<b>`** (`#L<a>` for one line), the `#` sub-item convention of the usd (`#<prim path>`) and urdf (`#<link name>`) views. Lines the user selects go out on the `selection` port; a selection in with a line range shows its item and selects and reveals the lines; it is not republished (no `propagates`). The agent points the user at lines without wiring a link through `params.lines` (`"120-140"` or `"120"`), a document edit and so one undo step.
7. **`snap` is agent-first**: the path relative to the project, language, encoding, byte order mark, line endings, bytes, line count, `truncated`, the visible lines `{first, last}` and the selection as its line key, with `read_only: true`.

## Consequences

- `ViewType`, `VIEW_ROLES` (viewer) and `VIEW_PORTS` (`data`, `selection` in; `selection` out) gain `code`; `DataKind` gains `code`; `LocatorManifest` gains `names`, and `PluginRegistry.kinds_for_path`, `ext_kinds`, `aliases` and the intake's scan and screener read them (`specto_core.kinds.kind_key`: the extension, or the whole name for a file without one).
- `gestures.open_file` decides whether the preview shows a file by its first kind, so a `.usda` (now `usd_stage_ref, code, text`) still opens dedicated from a Ctrl+double-click.
- The json view's drag-out moved to `web/monaco-drag.js`, shared with the code view.
- Measured on Apple silicon, macOS 27, web views composited in software (`qt_setup.web_engine_flags`): a 50,000-line Python file in a 1500 x 1000 px code view scrolled programmatically at 3 and 200 lines a frame held every animation frame at 16.7 ms (p95 16.8 ms, none over 33 ms, 600 frames), with the web process near 26% and the app near 21% of one core.
- No new third-party library: Monaco was vendored already, the grammars are ours.

## Considered options

- Extend the `text` view: rejected; it is a string the document carries, and a file is not document state.
- Qt Quick `TextEdit` with a `QSyntaxHighlighter`: rejected; no virtualisation (a 50,000-line `TextEdit` lays out every line), and find, folding, minimap and go to line would all be ours to build. Native would avoid the web process, but the json view already pays for Monaco.
- A lighter web highlighter (highlight.js, Prism) in a plain page: rejected for the same missing features and no virtualisation.
- Keep plain text in the json inspector: rejected; the code view is a superset for text (line selection, minimap), and two Monaco views for one kind would leave the agent to choose.
- Write the user's selection into `params.lines`: rejected; a selection is navigation, not a document change, and would make every click an undo step.
