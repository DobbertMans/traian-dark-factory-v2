import { facts } from "../components.js";
import { day, describeRange, fixByOffset, num } from "../domain.js";
import { el, replace } from "../dom.js";
import { createLookup } from "./lookup.js";
import { createReviseSection } from "./revise.js";

function render(advisory) {
  return el("section", { class: "card stack-s" },
    el("h3", {}, `Advisory ${advisory.advisory_id}`),
    el("span", { class: "badges" },
      advisory.withdrawn_day !== null ? el("span", { class: "badge danger" }, `Withdrawn on day ${advisory.withdrawn_day}`) : null,
      advisory.exploited_day === null
      ? el("span", { class: "badge ok" }, "Not flagged exploited")
      : el("span", { class: "badge warn" }, `Exploited since day ${advisory.exploited_day}`)),
    facts([
      ["Ecosystem", advisory.ecosystem],
      ["Package", advisory.package],
      ["Severity (0–100)", num(advisory.severity)],
      ["Likelihood (per mille)", `${num(advisory.likelihood)} ‰`],
      ["Published", day(advisory.published_day)],
      ["Last amended", day(advisory.amended_day)],
      ["Withdrawn", day(advisory.withdrawn_day)],
      ["Exploited", day(advisory.exploited_day)],
      ["Fix-by allowance", `${fixByOffset(advisory.severity)} days after an exposure opens`],
    ]),
    el("h3", {}, "Affected versions"),
    el("ul", {}, advisory.ranges.map((range) => el("li", {}, describeRange(range)))));
}

// Operations read advisories; the feed revises them.
export function createAdvisoriesView(root, ctx) {
  const reader = el("div", {});
  const writer = el("div", {});
  replace(root, reader, writer);
  const lookup = createLookup(reader, ctx, {
    inputId: "advisory-id",
    label: "Advisory id",
    button: "Show advisory",
    noun: "an advisory",
    idle: "Enter an advisory id to see its affected versions, severity and exploitation status.",
    allowed: (session) => session.role === "ops",
    denied: "Advisories are readable by operations tokens only.",
    fetchRecord: (session, id) => session.api.advisory(id),
    render,
  });
  return {
    ...lookup,
    reset() {
      const session = ctx.session();
      const feed = Boolean(session) && session.role === "feed";
      reader.hidden = feed;
      replace(writer, feed ? createReviseSection(session) : null);
      lookup.reset();
    },
  };
}
