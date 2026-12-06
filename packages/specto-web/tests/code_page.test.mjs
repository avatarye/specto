// The code view's page (ADR 0035) under node: what it builds from the host's `item`
// (the language, the decoded text, the footer's facts, the large-file notice), the
// lines it selects for `select` / `reveal`, the lines the user selects going back as
// `select {from, to}`, and the wrap / minimap params. Run by pytest through
// packages/specto-app/tests/test_web_pages.py, or directly:
//     node --test packages/specto-web/tests/code_page.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { bootPage } from "./fakes/page.mjs";

const SHARED = ["icons.js", "step.js", "footer.js", "wheel.js", "zoom.js", "monaco-drag.js"];

function fakeMonaco() {
  const rec = { options: [], created: null, revealed: null, actions: [], commands: [], registered: [] };
  let onSel = null;
  let selection = null;   // {startLineNumber, endLineNumber, endColumn}
  const model = {
    lang: "plaintext", value: "",
    getLanguageId() { return this.lang; },
    getLineCount() { return this.value.split("\n").length; },
    getLineMaxColumn() { return 10; },
    getValue() { return this.value; },
    setValue(v) { this.value = v; },
    getValueInRange: () => "",
  };
  const editor = {
    getAction: (id) => ({ run: () => { rec.actions.push(id); return Promise.resolve(); } }),
    updateOptions: (o) => rec.options.push(o),
    onDidScrollChange() {},
    onDidChangeCursorSelection(fn) { onSel = fn; },
    addCommand(k) { rec.commands.push(k); },
    getVisibleRanges: () => [{ startLineNumber: 1, endLineNumber: 30 }],
    setScrollTop() {}, layout() {}, focus() {},
    getModel: () => model,
    getSelection: () => (selection
      ? { ...selection, isEmpty: () => false, containsPosition: () => false }
      : { isEmpty: () => true, containsPosition: () => false }),
    setSelection(r) { selection = { startLineNumber: r.a, endLineNumber: r.b, endColumn: r.c2 }; if (onSel) onSel({ source: "api" }); },
    revealLinesInCenter(a, b) { rec.revealed = [a, b]; },
    getTargetAtClientPoint: () => null,
    setPosition() {},
  };
  const languages = ["plaintext", "python", "json"].map((id) => ({ id }));
  const monaco = {
    KeyCode: { PageUp: 11, PageDown: 12 },
    KeyMod: { Alt: 512 },
    Range: function (a, c1, b, c2) { this.a = a; this.b = b; this.c2 = c2; },
    languages: {
      getLanguages: () => languages,
      register(l) { languages.push(l); rec.registered.push(l.id); },
      setMonarchTokensProvider() {},
      setLanguageConfiguration() {},
    },
    editor: {
      MouseTargetType: { CONTENT_TEXT: 6 },
      create(_el, opts) { rec.created = opts; return editor; },
      createModel() { return model; },
      setModelLanguage(m, lang) { m.lang = lang; },
    },
  };
  /** the user selects lines a..b (endColumn 1 on the line after: a whole-line pick) */
  const userSelects = (sel) => { selection = sel; onSel({ source: "mouse" }); };
  return { monaco, rec, model, userSelects };
}

const SOURCE = Array.from({ length: 40 }, (_, i) => `x${i} = ${i}`).join("\n");

async function codePage(fetched = {}) {
  const fake = fakeMonaco();
  const urls = [];
  const page = bootPage("code", [...SHARED, "code/languages.js", "code/main.js"], {
    monaco: fake.monaco,
    loadMonaco: () => Promise.resolve(fake.monaco),
    defineSpectoTheme() {},
    TextDecoder,
    fetch: (url) => {
      urls.push(url);
      const bytes = fetched[url] || new TextEncoder().encode(SOURCE);
      return Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve(bytes.buffer) });
    },
  });
  await new Promise((r) => setImmediate(r));
  return { page, urls, ...fake };
}

const settle = () => new Promise((r) => setImmediate(r));
const ITEM = {
  key: "src/main", url: "specto://items/l2/src%2Fmain/py", role: ".py", file: "main.py", name: "src/main",
  language: "python", encoding: "utf-8", bom: false, eol: "LF", lines: 40, bytes: 400, truncated: null,
  binary: false, stamp: "1:400", select: null,
};

test("code: read-only Monaco with the minimap; the custom grammars register once", async () => {
  const { rec } = await codePage();
  assert.equal(rec.created.readOnly, true);
  assert.equal(rec.created.domReadOnly, true);
  assert.equal(rec.created.minimap.enabled, true);
  assert.equal(rec.created.lineNumbers, "on");
  assert.deepEqual(rec.registered, ["glsl", "hlsl", "toml", "makefile", "cmake", "diff", "usda", "log"]);
});

test("code: an item shows in its language with its facts in the footer", async () => {
  const { page, model, urls } = await codePage();
  page.fire("config", { params: { wrap: false, minimap: true } });
  page.fire("item", ITEM);
  await settle(); await settle();
  assert.deepEqual(urls, [ITEM.url]);
  assert.equal(model.value, SOURCE);
  assert.equal(model.lang, "python");
  assert.equal(page.$("footerName").textContent, "main.py");
  assert.equal(page.$("footerInfo").textContent, "Python · UTF-8 · LF · 40 lines");
  assert.ok(page.$("notice").classList.contains("hidden"));
  const tools = page.$("footer").children.slice(-3);
  assert.deepEqual(tools.map((b) => b.id), ["fold", "minimap", "wrap"]);
  const r = page.lastReport;
  assert.equal(r.item, "src/main");
  assert.deepEqual(r.visible, { first: 1, last: 30 });
  assert.equal(r.selection, null);
  // a language Monaco does not know shows as plain text
  page.fire("item", { ...ITEM, key: "b", url: "specto://items/l2/b/zz", language: "nope", stamp: "2" });
  await settle(); await settle();
  assert.equal(model.lang, "plaintext");
});

test("code: the bytes are decoded with the sniffed encoding", async () => {
  const url = "specto://items/l2/w/txt";
  const latin = Uint8Array.from([0x63, 0x61, 0x66, 0xe9]);   // "café" in windows-1252
  const { page, model } = await codePage({ [url]: latin });
  page.fire("item", { ...ITEM, key: "w", url, language: "plaintext", encoding: "windows-1252", stamp: "w" });
  await settle(); await settle();
  assert.equal(model.value, "café");
});

test("code: a large file says it shows its head", async () => {
  const { page } = await codePage();
  page.fire("item", { ...ITEM, url: ITEM.url + "?range=0-16777215", lines: 2000000,
    truncated: { shown_bytes: 16777216, total_bytes: 1288490188 } });
  await settle(); await settle();
  const note = page.$("notice");
  assert.ok(!note.classList.contains("hidden"));
  assert.match(note.textContent, /first 16\.0 MB of 1\.2 GB \(2,000,000 lines in all\)/);
});

test("code: select and reveal choose lines; the user's lines go back as select", async () => {
  const { page, rec, urls, userSelects } = await codePage();
  page.fire("item", { ...ITEM, select: [10, 12] });
  await settle(); await settle();
  assert.deepEqual(rec.revealed, [10, 12]);
  page.flush();
  assert.equal(page.sent.length, 0, "a selection set by the host is not sent back");
  page.fire("reveal", { select: [30, 30] });
  assert.deepEqual(rec.revealed, [30, 30]);
  // the same item with lines from outside: no refetch
  page.fire("item", { ...ITEM, select: [5, 6] });
  assert.deepEqual(rec.revealed, [5, 6]);
  assert.equal(urls.length, 1);

  userSelects({ startLineNumber: 3, endLineNumber: 6, endColumn: 1 });   // lines 3..5, whole
  page.flush();
  assert.deepEqual(page.sent[page.sent.length - 1], ["select", { from: 3, to: 5 }]);
  userSelects(null);
  page.flush();
  assert.deepEqual(page.sent[page.sent.length - 1], ["select", null]);
  assert.equal(page.lastReport.selection, null);
});

test("code: a binary file shows a card and the reason goes to the health dot", async () => {
  const { page } = await codePage();
  page.fire("item", { key: "blob", url: null, binary: true, file: "blob.py", reason: "blob.py is a binary file, not text" });
  assert.match(page.$("empty").textContent, /Binary file/);
  assert.deepEqual(page.health[page.health.length - 1], ["error", "blob.py is a binary file, not text"]);
});

test("code: wrap and minimap are the view's params, alt+page keys step", async () => {
  const { page, rec } = await codePage();
  page.$("minimap").click();
  assert.deepEqual(page.params, [{ minimap: false }]);
  assert.equal(rec.options[rec.options.length - 1].minimap.enabled, false);
  page.$("wrap").click();
  assert.deepEqual(page.params[1], { wrap: true });
  assert.equal(rec.options[rec.options.length - 1].wordWrap, "on");
  page.fire("params", { wrap: false, minimap: true });
  assert.ok(!page.$("wrap").classList.contains("on"));
  assert.ok(page.$("minimap").classList.contains("on"));
  assert.deepEqual(rec.commands, [512 | 11, 512 | 12]);
});
