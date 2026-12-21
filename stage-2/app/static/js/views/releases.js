// Yank a release (stage 2, "Yanked releases"): feed tokens only.
import { el, field, notice, replace } from "../dom.js";
import { createChangeForm, wholeNumber } from "../forms.js";
import { ECOSYSTEMS } from "../versions.js";

const PACKAGE = /^[a-z0-9][a-z0-9-]{0,63}$/;

export function createReleasesView(root, ctx) {
  function reset() {
    const session = ctx.session();
    if (!session || session.role !== "feed") {
      replace(root, notice("To yank a release that should no longer be installed, enter the feed token above and choose Use as feed token."));
      return;
    }
    const ecosystem = el("select", {}, ECOSYSTEMS.map((name) => el("option", { value: name }, name)));
    const name = el("input", { type: "text", spellcheck: "false", autocapitalize: "off" });
    const version = el("input", { type: "text", spellcheck: "false", autocapitalize: "off", maxlength: "64" });
    const dayInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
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
      send: session.api.yank,
      done: (yank) => `Yanked ${yank.ecosystem} ${yank.package} ${yank.version} on day ${yank.day}.`,
    });
    replace(root, el("section", { class: "card stack-s" }, el("h3", {}, "Yank a release"), form));
  }

  reset();
  return { show: () => {}, reset };
}
