// @ts-check
/// <reference path="../../types/specto.d.ts" />
/* The code view (ADR 0036): one source file, read-only, in Monaco, with syntax
 * highlighting, line numbers, folding, find (Ctrl+F), go to line (Ctrl+G), the minimap
 * and word wrap. Python sends `item` {key, url, role, name, file, language, encoding,
 * eol, lines, bytes, truncated, binary, select} (or {key, url: null, reason}); a file
 * the items host cannot serve comes inline as `text`. The page fetches the bytes from
 * specto://items/... (the host's ?range= caps a large file) and decodes them with the
 * encoding the host sniffed. `select` [a, b] selects and reveals those lines, as does a
 * `reveal` {select} notification (the agent's params.lines).
 *
 * Lines the user selects go to Python as `select {from, to}` (1-based, inclusive; null
 * when the selection collapses to a caret), which sends them out on the view's
 * selection port as <key>#L<a>-L<b>. The page writes `wrap` and `minimap`, the footer's
 * toggles, as user submits through setParams. Nothing is ever written to the file.
 *
 * The footer: step < >, the file's name, its language, encoding, line endings and line
 * count; fold-all, minimap and wrap. PageUp / PageDown scroll the editor; Alt+PageUp /
 * Alt+PageDown step through the collection. */
(function () {
  "use strict";
  const $ = function (id) { return /** @type {HTMLElement} */ (document.getElementById(id)); };
  /** @type {any} */
  let editor = null;
  /** @type {any} */
  let model = null;
  /** @type {any} */
  let monacoNs = null;
  /** @type {{wrap: boolean, minimap: boolean}} */
  let params = { wrap: false, minimap: true };
  /** @type {any} */
  let current = null;
  let folded = false;
  let fetchSeq = 0;
  let reportTimer = 0;
  let selectTimer = 0;
  /** @type {string} the last lines sent as `select` ("" for none) */
  let sentLines = "";
  const LANGUAGE_NAMES = {
    plaintext: "Plain text", python: "Python", c: "C", cpp: "C++", csharp: "C#", rust: "Rust",
    go: "Go", javascript: "JavaScript", typescript: "TypeScript", lua: "Lua", glsl: "GLSL",
    hlsl: "HLSL", wgsl: "WGSL", shell: "Shell", powershell: "PowerShell", bat: "Batch", sql: "SQL",
    yaml: "YAML", toml: "TOML", ini: "INI", json: "JSON", xml: "XML", dockerfile: "Dockerfile",
    makefile: "Makefile", cmake: "CMake", diff: "Diff", usda: "USDA", log: "Log",
    markdown: "Markdown", html: "HTML",
  };

  const footer = SpectoFooter.mount($("footer"), { step: ["PageUp", "PageDown"] });
  const info = document.createElement("span");
  info.className = "footer-info";
  info.id = "footerInfo";
  footer.el.insertBefore(info, footer.el.querySelector(".footer-spacer"));
  const fold = footer.tool("fold", "Fold all", toggleFold, "fold");
  const minimap = footer.tool("minimap", "Minimap", function () { toggle("minimap"); }, "minimap");
  const wrap = footer.tool("wrap", "Word wrap", function () { toggle("wrap"); }, "wrap");

  /** @param {"wrap" | "minimap"} name */
  function toggle(name) {
    /** @type {Record<string, unknown>} */
    const patch = {};
    patch[name] = !params[name];
    applyParams(patch);  // now; the document echoes it back through `params`
    Specto.setParams(patch).then(function (r) { if (r.ok === false) setError(r.error.message); });
  }

  function count(n) { return Number(n).toLocaleString("en-US"); }
  function size(n) {
    if (n >= 1 << 30) return (n / (1 << 30)).toFixed(1) + " GB";
    if (n >= 1 << 20) return (n / (1 << 20)).toFixed(1) + " MB";
    if (n >= 1 << 10) return (n / (1 << 10)).toFixed(1) + " KB";
    return n + " B";
  }

  function visible() {
    const r = editor && editor.getVisibleRanges();
    if (!r || !r.length) return null;
    return { first: r[0].startLineNumber, last: r[r.length - 1].endLineNumber };
  }

  /** the selected lines [a, b], 1-based and inclusive; null for a caret */
  function selectedLines() {
    const s = editor && editor.getSelection();
    if (!s || s.isEmpty()) return null;
    let end = s.endLineNumber;
    // a selection that ends at the start of a line (a whole line picked) ends a line before
    if (s.endColumn === 1 && end > s.startLineNumber) end -= 1;
    return [s.startLineNumber, end];
  }

  /* what the page shows, for `snap` (agents, scripted tests) */
  function report() {
    Specto.report({
      item: current ? current.key : null,
      language: model ? model.getLanguageId() : null,
      lines: model ? model.getLineCount() : 0,
      visible: visible(),
      selection: selectedLines(),
      wrap: params.wrap,
      minimap: params.minimap,
      folded: folded,
      truncated: current ? current.truncated || null : null,
      buttons: { fold: Specto.rectOf(fold), minimap: Specto.rectOf(minimap), wrap: Specto.rectOf(wrap) },
      step: SpectoStep.rects(),
      dpr: window.devicePixelRatio,
    });
  }
  function reportSoon() { clearTimeout(reportTimer); reportTimer = window.setTimeout(report, 120); }

  function setError(msg) { Specto.setHealth(msg ? "error" : "ok", msg || ""); }

  function setFolded(on) {
    folded = on;
    footer.setOn(fold, on);
    SpectoIcons.setIcon(fold, on ? "unfold" : "fold");
    fold.title = on ? "Unfold all" : "Fold all";
  }

  function toggleFold() {
    if (!editor) return;
    editor.getAction(folded ? "editor.unfoldAll" : "editor.foldAll").run();
    setFolded(!folded);
    reportSoon();
  }

  function applyParams(p) {
    params = Object.assign({}, params, p || {});
    params.minimap = params.minimap !== false;
    footer.setOn(wrap, !!params.wrap);
    footer.setOn(minimap, params.minimap);
    if (editor) editor.updateOptions({ wordWrap: params.wrap ? "on" : "off", minimap: { enabled: params.minimap } });
    reportSoon();
  }

  /** @param {string} html */
  function showEmpty(html) {
    $("editor").classList.add("hidden");
    $("notice").classList.add("hidden");
    $("empty").classList.remove("hidden");
    $("empty").innerHTML = html;
  }

  function setInfo(item) {
    const parts = [LANGUAGE_NAMES[item.language] || item.language || ""];
    if (item.encoding) parts.push(String(item.encoding).toUpperCase() + (item.bom ? " BOM" : ""));
    if (item.eol) parts.push(item.eol);
    if (typeof item.lines === "number") parts.push(count(item.lines) + (item.lines === 1 ? " line" : " lines"));
    info.textContent = parts.filter(Boolean).join(" · ");
  }

  function setNotice(item) {
    const t = item.truncated;
    const note = $("notice");
    if (!t) { note.classList.add("hidden"); note.textContent = ""; return; }
    note.textContent = "Large file: showing the first " + size(t.shown_bytes) + " of " + size(t.total_bytes) +
      (typeof item.lines === "number" ? " (" + count(item.lines) + " lines in all)" : "") + ", read-only.";
    note.classList.remove("hidden");
  }

  /** select lines [a, b] and scroll them into the middle (clamped to the file) */
  function selectLines(lines) {
    if (!editor || !model || !lines) return;
    const n = model.getLineCount();
    const a = Math.max(1, Math.min(n, lines[0]));
    const b = Math.max(a, Math.min(n, lines[1]));
    const range = new monacoNs.Range(a, 1, b, model.getLineMaxColumn(b));
    editor.setSelection(range);   // source "api": not sent back as the user's pick
    editor.revealLinesInCenter(a, b);
    sentLines = a + "-" + b;
    reportSoon();
  }

  /** @param {string} text @param {any} item @param {number | null} [keepTop] */
  function setText(text, item, keepTop) {
    $("empty").classList.add("hidden");
    $("editor").classList.remove("hidden");
    const known = monacoNs.languages.getLanguages().some(function (l) { return l.id === item.language; });
    monacoNs.editor.setModelLanguage(model, known ? item.language : "plaintext");
    model.setValue(text);  // a new text: nothing folded
    setFolded(false);
    sentLines = "";
    if (item.select) selectLines(item.select);
    if (typeof keepTop === "number") editor.setScrollTop(keepTop);
    else if (!item.select) editor.setScrollTop(0);
    editor.layout();
    setError("");
    document.title = "Code " + item.key;
    report();
  }

  /** @param {any} item */
  function showItem(item) {
    if (!item.key) {
      current = null;
      footer.setName("", "");
      info.textContent = "";
      showEmpty("Pick a source file<br><small>it shows here, read-only</small>");
      reportSoon();
      return;
    }
    const inline = typeof item.text === "string";
    if (!item.url && !inline) {
      // a binary file replaces what is shown (error); not in the collection or no text
      // part keeps it, and the host's health says warn (a page cannot set warn)
      if (item.binary) {
        current = null;
        footer.setName(item.file || item.key, item.key);
        info.textContent = "";
        showEmpty("Binary file<br><small><code>" + (item.file || item.key) + "</code> is not text</small>");
        setError(item.reason || "a binary file");
      }
      reportSoon();
      return;
    }
    if (current && current.key === item.key && current.url === item.url && current.stamp === item.stamp && model) {
      // the same file again (a selection in, a page reload): its lines, not a refetch
      current = item;
      if (item.select) selectLines(item.select);
      reportSoon();
      return;
    }
    // the same file changed on disk: its new text keeps the scroll position
    const keepTop = current && current.key === item.key && editor ? editor.getScrollTop() : null;
    current = item;
    footer.setName(item.file || item.key, item.key);
    setInfo(item);
    setNotice(item);
    const seq = ++fetchSeq;
    const text = inline
      ? Promise.resolve(/** @type {string} */ (item.text))
      : fetch(/** @type {string} */ (item.url)).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status + " for " + item.url);
        return r.arrayBuffer();
      }).then(function (buf) {
        return new TextDecoder(item.encoding || "utf-8").decode(buf);
      });
    text.then(function (t) {
      if (seq !== fetchSeq) return;   // a newer item arrived while fetching
      if (!monacoNs) throw new Error("Monaco not loaded");
      setText(t, item, keepTop);
    }).catch(function (e) {
      setError(e.message);
    });
  }

  /* lines the user selected, debounced: out on the selection port through Python */
  function onSelection(e) {
    if (e && e.source === "api") return;
    clearTimeout(selectTimer);
    selectTimer = window.setTimeout(function () {
      const lines = selectedLines();
      const k = lines ? lines[0] + "-" + lines[1] : "";
      if (k === sentLines) return;
      sentLines = k;
      Specto.send("select", lines ? { from: lines[0], to: lines[1] } : null);
      report();
    }, 200);
  }

  function makeEditor(monaco) {
    monacoNs = monaco;
    defineSpectoTheme(monaco);
    if (window.SpectoCodeLanguages) SpectoCodeLanguages.register(monaco);
    model = monaco.editor.createModel("", "plaintext");
    editor = monaco.editor.create($("editor"), {
      model: model,
      theme: "specto-calm",
      readOnly: true,
      domReadOnly: true,
      readOnlyMessage: { value: "Read-only: Specto never writes to the file." },
      folding: true,
      foldingStrategy: "auto",
      showFoldingControls: "mouseover",
      minimap: { enabled: params.minimap, renderCharacters: false },
      lineNumbers: "on",
      renderLineHighlight: "line",
      scrollBeyondLastLine: false,
      automaticLayout: true,
      wordWrap: params.wrap ? "on" : "off",
      stickyScroll: { enabled: true },
      bracketPairColorization: { enabled: true },
      guides: { indentation: true, bracketPairs: false },
      renderWhitespace: "selection",
      largeFileOptimizations: true,
      fontFamily: getComputedStyle(document.documentElement).getPropertyValue("--font-mono") + ", Consolas, monospace",
      fontSize: 13,
      padding: { top: 6 },
      occurrencesHighlight: "singleFile",
      contextmenu: false,
    });
    editor.onDidScrollChange(function (e) { if (e.scrollTopChanged) reportSoon(); });
    editor.onDidChangeCursorSelection(onSelection);
    editor.addCommand(monaco.KeyMod.Alt | monaco.KeyCode.PageUp, function () { SpectoStep.go(-1); });
    editor.addCommand(monaco.KeyMod.Alt | monaco.KeyCode.PageDown, function () { SpectoStep.go(1); });
    SpectoMonacoDrag.wire(monaco, editor, $("editor"));
  }

  Specto.on("config", function (cfg) {
    applyParams(cfg.params);
    if (window.monaco) defineSpectoTheme(window.monaco);
    if (!current) Specto.setHealth("ok", "(no item selected)");  // the page is up; waiting is not loading
  });
  Specto.on("params", function (p) { applyParams(p); });
  Specto.on("item", showItem);
  Specto.on("reveal", function (r) { if (r && r.select) selectLines(r.select); });
  Specto.on("step", reportSoon);

  loadMonaco().then(function (monaco) {
    makeEditor(monaco);
    return Specto.connect();
  }).catch(function (e) {
    showEmpty(e.message);
    Specto.setHealth("error", e.message);
  });
})();
