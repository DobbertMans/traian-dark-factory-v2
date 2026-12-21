// Shared "enter an id, see the record" behaviour for the detail views.
import { describeError } from "../api.js";
import { ID_PATTERN } from "../domain.js";
import { el, field, notice, replace, skeleton, whileBusy } from "../dom.js";

export function createLookup(root, ctx, { inputId, label, button, noun, idle, allowed, denied, fetchRecord, render, extra = [] }) {
  const input = el("input", { type: "text", spellcheck: "false", autocapitalize: "off" });
  const submit = el("button", { type: "submit", class: "btn btn-primary" }, button);
  const result = el("div", { class: "stack result", "aria-live": "polite" });
  const form = el("form", { class: "card row", novalidate: true }, field(inputId, label, input, true), extra, submit);
  replace(root, el("div", { class: "stack" }, form, result));

  const permitted = () => ctx.session() && allowed(ctx.session());

  function reset() {
    submit.disabled = !permitted();
    input.removeAttribute("aria-invalid");
    replace(result, notice(!ctx.session() ? `Sign in above, then enter ${noun} id.` : permitted() ? idle : denied));
  }

  async function open(id) {
    const session = ctx.session();
    if (!permitted()) return;
    input.value = id;
    if (!ID_PATTERN.test(id)) {
      input.setAttribute("aria-invalid", "true");
      replace(result, notice(`Enter ${noun} id of 1–64 letters, digits, or _ . : - characters.`, "error"));
      return;
    }
    input.removeAttribute("aria-invalid");
    await whileBusy(submit, async () => {
      replace(result, skeleton(4));
      try {
        const record = await fetchRecord(session, id);
        if (ctx.session() === session) replace(result, render(record));
      } catch (error) {
        if (ctx.session() === session) replace(result, notice(describeError(error), "error"));
      }
    });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    open(input.value.trim());
  });
  reset();
  return { show: () => {}, reset, open };
}
