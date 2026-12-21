// Small presentational pieces shared by several views.
import { el } from "./dom.js";
import { statusBadges } from "./domain.js";

export function badges(exposure, today) {
  return el("span", { class: "badges" },
    statusBadges(exposure, today).map(([kind, text]) => el("span", { class: `badge ${kind}` }, text)));
}

export function idButton(id, label, onOpen) {
  return el("button", { type: "button", class: "btn-link", "aria-label": label, onclick: () => onOpen(id) }, id);
}

export function facts(entries) {
  return el("dl", { class: "facts" }, entries.map(([term, value]) =>
    el("div", {}, el("dt", {}, term), el("dd", {}, value))));
}

export function ecosystemBadge(record) {
  return el("span", { class: "badge eco" }, record.ecosystem || "plain");
}

export function packageLabel(record) {
  return el("span", { class: "package" }, ecosystemBadge(record), " ", record.package);
}

// Top-level packages that bring the vulnerable one in (stage 3).
export function viaText(exposure) {
  const via = exposure.via || [];
  return via.length ? via.join(", ") : "no top-level package";
}
