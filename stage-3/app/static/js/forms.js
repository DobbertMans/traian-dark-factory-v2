// A form for one state change: validates, sends with an Idempotency-Key (§12),
// and reuses the key only when the outcome of the last attempt is unknown.
import { describeError, isUnconfirmed, newRequestKey } from "./api.js";
import { el, notice, replace, whileBusy } from "./dom.js";

export function createChangeForm({ fields, submitLabel, hint, read, send, done }) {
  const submit = el("button", { type: "submit", class: "btn btn-primary" }, submitLabel);
  const status = el("div", { class: "stack-s full", "aria-live": "polite" });
  const form = el("form", { class: "row", novalidate: true }, fields, submit,
    hint ? el("p", { class: "small muted full" }, hint) : null, status);
  let pending = null; // private to this form instance

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const { body, problem } = read();
    if (problem) {
      replace(status, notice(problem, "error"));
      return;
    }
    await whileBusy(submit, async () => {
      const text = JSON.stringify(body);
      const attempt = pending && pending.text === text ? pending : { text, key: newRequestKey() };
      pending = attempt;
      replace(status, notice("Sending…"));
      try {
        const answer = await send(body, attempt.key);
        pending = null;
        replace(status, notice(done(answer), "success"));
      } catch (error) {
        const unconfirmed = isUnconfirmed(error);
        if (!unconfirmed) pending = null;
        replace(status, notice(describeError(error), "error"), unconfirmed
          ? notice("The change may or may not have been made. Submit the same values again: it will not be applied twice.", "info")
          : null);
      }
    });
  });
  return form;
}

export const wholeNumber = (input) => (/^\d+$/.test(input.value) ? Number(input.value) : null);
