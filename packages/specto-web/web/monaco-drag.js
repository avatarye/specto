// @ts-check
/* Drag out of a read-only Monaco editor (#185), shared by the json and code views:
 *
 *   SpectoMonacoDrag.wire(monaco, editor, document.getElementById("editor"));
 */
(function () {
  "use strict";
  /* Drag out (#185): the read-only editor drags nothing itself, so a press inside the
   * selection that moves the platform's drag distance hands the selected text to the shell
   * (Specto.startDrag); a press there that does not move puts the caret under it, as a click
   * would. Presses elsewhere, and with a modifier, stay the editor's. */
  /** @param {any} monaco @param {any} editor @param {HTMLElement} box */
  function wire(monaco, editor, box) {
    /** @type {{x: number, y: number, at: any} | null} */
    let press = null;
    const TEXT = monaco.editor.MouseTargetType ? monaco.editor.MouseTargetType.CONTENT_TEXT : null;
    /** @param {PointerEvent} ev */
    function down(ev) {
      press = null;
      if (ev.button !== 0 || ev.shiftKey || ev.ctrlKey || ev.altKey || ev.metaKey) return;
      const sel = editor.getSelection();
      if (!sel || sel.isEmpty()) return;
      const t = editor.getTargetAtClientPoint(ev.clientX, ev.clientY);
      if (!t || !t.position || (TEXT !== null && t.type !== TEXT) || !sel.containsPosition(t.position)) return;
      press = { x: ev.clientX, y: ev.clientY, at: t.position };
      ev.preventDefault();
      ev.stopPropagation();
    }
    box.addEventListener("pointerdown", down, true);
    box.addEventListener("mousedown", function (/** @type {MouseEvent} */ ev) {
      if (press) { ev.preventDefault(); ev.stopPropagation(); }
    }, true);
    window.addEventListener("pointermove", function (/** @type {PointerEvent} */ ev) {
      if (!press) return;
      if (!(ev.buttons & 1)) { press = null; return; }
      const dist = (Specto.config && Specto.config.dragDistance) || 10;
      if (Math.abs(ev.clientX - press.x) + Math.abs(ev.clientY - press.y) < dist) return;
      press = null;
      Specto.startDrag({ text: editor.getModel().getValueInRange(editor.getSelection()) });
    }, true);
    window.addEventListener("pointerup", function () {
      if (!press) return;
      const at = press.at;
      press = null;
      editor.setPosition(at);
      editor.focus();
    }, true);
  }

  window.SpectoMonacoDrag = { wire: wire };
})();
