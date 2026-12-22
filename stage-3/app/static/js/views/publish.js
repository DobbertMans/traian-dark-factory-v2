// Publish a release and what it requires (§6 and stage 3 "Requirements"): feed tokens only.
import { el, field, notice, replace, table } from "../dom.js";
import { createChangeForm, wholeNumber } from "../forms.js";
import { describeRange } from "../domain.js";
import { ECOSYSTEMS } from "../versions.js";

const PACKAGE = /^[a-z0-9][a-z0-9-]{0,63}$/;
const MAX_REQUIRES = 10;
const text = (maxlength = "64") => el("input", { type: "text", spellcheck: "false", autocapitalize: "off", maxlength });

export const describeRequires = (requires) => (requires.length
  ? requires.map((r) => `${r.package}: ${describeRange(r.range)}`).join("; ")
  : "Requires nothing");

function requirementRows() {
  const rows = [];
  const list = el("div", { class: "stack-s" });
  const add = el("button", { type: "button", class: "btn" }, "Add requirement");
  let serial = 0; // keeps input ids unique within this form

  add.addEventListener("click", () => {
    serial += 1;
    const row = { name: text(), introduced: text(), fixed: text() };
    const remove = el("button", { type: "button", class: "btn", "aria-label": `Remove requirement ${serial}` }, "Remove");
    const node = el("div", { class: "row requirement" },
      field(`require-package-${serial}`, "Required package", row.name, true),
      field(`require-from-${serial}`, "From version (optional)", row.introduced),
      field(`require-below-${serial}`, "Below version (optional)", row.fixed),
      remove);
    remove.addEventListener("click", () => {
      rows.splice(rows.indexOf(row), 1);
      node.remove();
      add.disabled = false;
      add.focus();
    });
    rows.push(row);
    list.append(node);
    add.disabled = rows.length >= MAX_REQUIRES;
    row.name.focus();
  });

  return {
    node: el("fieldset", { class: "full stack-s" },
      el("legend", {}, "Requirements (up to 10 other packages of the same ecosystem)"), list, add),
    read: () => rows.map((r) => ({
      package: r.name.value.trim(),
      range: { introduced: r.introduced.value.trim() || null, fixed: r.fixed.value.trim() || null },
    })),
  };
}

export function createPublishSection(session) {
  const ecosystem = el("select", {}, ECOSYSTEMS.map((name) => el("option", { value: name }, name)));
  const name = text();
  const version = text();
  const dayInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const requirements = requirementRows();
  const made = el("div", {});
  const renderMade = () => replace(made, session.releases.length
    ? table("Published in this session (the service does not list releases)", [
      { label: "Release", render: (r) => `${r.ecosystem} ${r.package} ${r.version}` },
      { label: "Requires", render: (r) => describeRequires(r.requires) },
      { label: "Day", numeric: true, render: (r) => String(r.day) },
    ], session.releases)
    : notice("Releases you publish here are listed with what they require."));

  const form = createChangeForm({
    fields: [field("publish-ecosystem", "Ecosystem", ecosystem), field("publish-package", "Package", name, true),
      field("publish-version", "Version", version), field("publish-day", "Day", dayInput), requirements.node],
    submitLabel: "Publish release",
    hint: "A published release cannot be changed or removed; it can only be yanked.",
    read: () => {
      const day = wholeNumber(dayInput);
      const requires = requirements.read();
      if (!PACKAGE.test(name.value.trim()) || !version.value.trim() || day === null ||
        requires.some((r) => !PACKAGE.test(r.package))) {
        return { problem: "Enter package names (lower-case letters, digits, hyphens), a version and a whole day number." };
      }
      return { body: { ecosystem: ecosystem.value, package: name.value.trim(), version: version.value.trim(), day, requires } };
    },
    send: async (body, key) => {
      const release = await session.api.publish(body, key);
      session.releases.push(release);
      renderMade();
      return release;
    },
    done: (r) => `Published ${r.ecosystem} ${r.package} ${r.version}. ${describeRequires(r.requires)}.`,
  });
  renderMade();
  return el("section", { class: "card stack-s" }, el("h3", {}, "Publish a release"), form, made);
}
