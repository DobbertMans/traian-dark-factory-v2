// Amend, withdraw or flag an advisory (stage 4 "Amendments and withdrawals",
// "Exploits found late"): feed tokens only.
import { describeRange } from "../domain.js";
import { el, field, notice, replace, table } from "../dom.js";
import { createChangeForm, wholeNumber } from "../forms.js";

const ID = /^[A-Za-z0-9_.:-]{1,64}$/;
const MAX_RANGES = 10;
const number = () => el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
const text = () => el("input", { type: "text", spellcheck: "false", autocapitalize: "off", maxlength: "64" });

function history(a) {
  const events = [
    a.amended_day === null ? null : `Amended day ${a.amended_day}`,
    a.exploited_day === null ? null : `Exploited since day ${a.exploited_day}`,
    a.withdrawn_day === null ? null : `Withdrawn day ${a.withdrawn_day}`,
  ].filter(Boolean);
  return events.join("; ") || "As published";
}

function rangeRows() {
  const rows = [];
  const list = el("div", { class: "stack-s" });
  const add = el("button", { type: "button", class: "btn" }, "Add affected range");
  let serial = 0; // keeps input ids unique within this form

  add.addEventListener("click", () => {
    serial += 1;
    const row = { introduced: text(), fixed: text() };
    const remove = el("button", { type: "button", class: "btn", "aria-label": `Remove range ${serial}` }, "Remove");
    const node = el("div", { class: "row" },
      field(`range-from-${serial}`, "Affected from (optional)", row.introduced, true),
      field(`range-below-${serial}`, "Fixed in (optional)", row.fixed, true), remove);
    remove.addEventListener("click", () => {
      rows.splice(rows.indexOf(row), 1);
      node.remove();
      add.disabled = false;
      add.focus();
    });
    rows.push(row);
    list.append(node);
    add.disabled = rows.length >= MAX_RANGES;
    row.introduced.focus();
  });

  return {
    node: el("fieldset", { class: "full stack-s" }, el("legend", {}, "New ranges (leave none to keep the current ones)"), list, add),
    read: () => rows.map((r) => ({ introduced: r.introduced.value.trim() || null, fixed: r.fixed.value.trim() || null })),
  };
}

export function createReviseSection(session) {
  const idInput = text();
  const action = el("select", {},
    el("option", { value: "amend" }, "Amend"),
    el("option", { value: "exploited" }, "Flag as exploited"),
    el("option", { value: "withdraw" }, "Withdraw"));
  const dayInput = number();
  const severityInput = number();
  const sinceInput = number();
  const ranges = rangeRows();
  const severityField = field("revise-severity", "New severity (0–100, optional)", severityInput);
  const sinceField = field("revise-since", "Exploited since day (optional)", sinceInput);
  const showFields = () => {
    severityField.hidden = action.value !== "amend";
    ranges.node.hidden = action.value !== "amend";
    sinceField.hidden = action.value !== "exploited";
  };
  action.addEventListener("change", showFields);
  showFields();

  const made = el("div", {});
  const renderMade = () => replace(made, session.revisions.length
    ? table("Revised in this session", [
      { label: "Advisory", render: (a) => a.advisory_id },
      { label: "Severity", numeric: true, render: (a) => String(a.severity) },
      { label: "Affected", render: (a) => a.ranges.map(describeRange).join("; ") },
      { label: "History", render: history },
    ], session.revisions)
    : notice("Advisories you revise here are listed with their new values."));

  const form = createChangeForm({
    fields: [field("revise-id", "Advisory id", idInput, true), field("revise-action", "Change", action),
      field("revise-day", "Day", dayInput), severityField, sinceField, ranges.node],
    submitLabel: "Apply change",
    hint: "A withdrawal cannot be undone: the advisory then exposes nothing and takes no further changes.",
    read: () => {
      const id = idInput.value.trim();
      const day = wholeNumber(dayInput);
      if (!ID.test(id) || day === null) return { problem: "Enter an advisory id and a whole day number." };
      const body = { day };
      if (action.value === "amend") {
        const list = ranges.read();
        if (list.length) body.ranges = list;
        if (severityInput.value !== "") body.severity = wholeNumber(severityInput);
        if (body.severity === null || body.severity > 100 || (!list.length && severityInput.value === "")) {
          return { problem: "An amendment needs a new severity from 0 to 100, new ranges, or both." };
        }
      }
      if (action.value === "exploited" && sinceInput.value !== "") {
        body.since = wholeNumber(sinceInput);
        if (body.since === null || body.since > day) return { problem: "“Since” is a day from 0 to the day of the flag." };
      }
      // The id and action are part of what identifies a retry.
      return { body: { ...body, advisory: id, action: action.value } };
    },
    send: async ({ advisory, action: kind, ...body }, key) => {
      const record = await session.api.revise(advisory, kind, body, key);
      const index = session.revisions.findIndex((a) => a.advisory_id === record.advisory_id);
      if (index >= 0) session.revisions.splice(index, 1);
      session.revisions.unshift(record);
      renderMade();
      return record;
    },
    done: (a) => `Advisory ${a.advisory_id} updated.`,
  });
  renderMade();
  return el("section", { class: "card stack-s" }, el("h3", {}, "Revise an advisory"), form, made);
}
