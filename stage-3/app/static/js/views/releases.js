// Yank a release (stage 2, "Yanked releases"): feed tokens only.
import { el, field, notice, replace, table } from "../dom.js";
import { createChangeForm, wholeNumber } from "../forms.js";
import { ECOSYSTEMS } from "../versions.js";
import { createPublishSection } from "./publish.js";

const PACKAGE = /^[a-z0-9][a-z0-9-]{0,63}$/;

export function createReleasesView(root, ctx) {
  function reset() {
    const session = ctx.session();
    if (!session || session.role !== "feed") {
      replace(root, notice("To publish a release with its requirements, or yank one, enter the feed token above and choose Use as feed token."));
      return;
    }
    const ecosystem = el("select", {}, ECOSYSTEMS.map((name) => el("option", { value: name }, name)));
    const name = el("input", { type: "text", spellcheck: "false", autocapitalize: "off" });
    const version = el("input", { type: "text", spellcheck: "false", autocapitalize: "off", maxlength: "64" });
    const dayInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
    const made = el("div", {});
    const renderMade = () => replace(made, session.yanks.length
      ? table("Yanked in this session (the service does not list earlier ones)", [
        { label: "Ecosystem", render: (y) => y.ecosystem },
        { label: "Package", render: (y) => y.package },
        { label: "Version", render: (y) => y.version },
        { label: "Day", numeric: true, render: (y) => String(y.day) },
      ], session.yanks)
      : notice("Releases you yank here are listed for review."));
    const form = createChangeForm({
      fields: [field("yank-ecosystem", "Ecosystem", ecosystem), field("yank-package", "Package", name, true),
        field("yank-version", "Version", version), field("yank-day", "Day", dayInput)],
      submitLabel: "Yank release",
      hint: "From the yank on, no plan upgrades to this release. Deployments may still report running it. This cannot be undone here.",
      read: () => {
        const day = wholeNumber(dayInput);
        if (!PACKAGE.test(name.value.trim()) || !version.value.trim() || day === null) {
          return { problem: "Enter a package name (lower-case letters, digits, hyphens), a version and a whole day number." };
        }
        return { body: { ecosystem: ecosystem.value, package: name.value.trim(), version: version.value.trim(), day } };
      },
      send: async (body, key) => {
        const yank = await session.api.yank(body, key);
        session.yanks.push(yank);
        renderMade();
        return yank;
      },
      done: (yank) => `Yanked ${yank.ecosystem} ${yank.package} ${yank.version} on day ${yank.day}.`,
    });
    renderMade();
    replace(root, el("div", { class: "stack" }, createPublishSection(session),
      el("section", { class: "card stack-s" }, el("h3", {}, "Yank a release"), form, made)));
  }

  reset();
  return { show: () => {}, reset };
}
