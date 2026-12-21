import { describeError } from "../api.js";
import { badges, idButton } from "../components.js";
import { day, num } from "../domain.js";
import { el, notice, replace, skeleton, table, whileBusy } from "../dom.js";

const PAGE = 500;
const MAX_PAGES = 4;

async function loadExposures(api) {
  const all = [];
  let after = null;
  let more = true;
  for (let page = 0; page < MAX_PAGES && more; page += 1) {
    const result = await api.exposures({ limit: PAGE, after });
    all.push(...result.exposures);
    more = result.has_more;
    const last = result.exposures[result.exposures.length - 1];
    after = last ? `${last.deployment_id}/${last.advisory_id}` : null;
    more = more && after !== null;
  }
  return { all, complete: !more };
}

function stat(term, value, hint, lead = false) {
  return el("div", { class: lead ? "card stat lead" : "card stat" },
    el("dt", {}, term), el("dd", {}, value), el("dd", { class: "hint" }, hint));
}

function ranked(counts, onOpen) {
  const top = [...counts.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, 8);
  const max = top.length ? top[0][1] : 1;
  return el("ul", { class: "bars" }, top.map(([id, count]) => el("li", {},
    idButton(id, `Open deployment ${id}`, onOpen),
    el("meter", { min: 0, max, value: count, "aria-hidden": "true" }),
    el("span", { class: "num" }, `${num(count)} open`))));
}

export function createOverviewView(root, ctx) {
  const refresh = el("button", { type: "button", class: "btn", onclick: () => load() }, "Refresh");
  const result = el("div", { class: "stack result", "aria-live": "polite" });
  replace(root, el("div", { class: "stack" }, el("div", { class: "row" }, refresh), result));

  function reset() {
    const session = ctx.session();
    refresh.disabled = !session || session.role !== "ops";
    replace(result, notice(ctx.session()
      ? "The fleet summary is available to operations tokens. Use the Exposures view for your team's deployments."
      : "Connect with a token to see risk, open and overdue exposures, and what needs attention first."));
  }

  function render(summary, { all, complete }) {
    const today = summary ? summary.day : null;
    const urgent = all.filter((e) => e.overdue || e.exploited)
      .sort((a, b) => Number(b.overdue) - Number(a.overdue) || a.fix_by - b.fix_by)
      .slice(0, 10);
    const counts = new Map();
    for (const e of all) counts.set(e.deployment_id, (counts.get(e.deployment_id) || 0) + 1);
    const basis = complete
      ? `Based on all ${num(all.length)} open exposures.`
      : `Based on the first ${num(all.length)} open exposures; see the Exposures view for the rest.`;

    replace(result,
      el("dl", { class: "stats", id: "summary-stats" },
        stat("Fleet risk", num(summary.risk), "Sum of open exposure weights", true),
        stat("Open exposures", num(summary.open_exposures), "Deployment and advisory pairs"),
        stat("Overdue", num(summary.overdue), "Past their fix-by day"),
        stat("Exploited", num(summary.exploited_open), "Open and flagged exploited"),
        stat("As of", day(summary.day), "Latest day accepted")),
      el("div", { class: "split" },
        el("section", { class: "card" }, el("h3", {}, "Needs attention first"),
          urgent.length
            ? table(`Overdue or exploited, earliest fix-by first. ${basis}`, [
              { label: "Deployment", render: (e) => idButton(e.deployment_id, `Open deployment ${e.deployment_id}`, ctx.openDeployment) },
              { label: "Advisory", render: (e) => idButton(e.advisory_id, `Open advisory ${e.advisory_id}`, ctx.openAdvisory) },
              { label: "Package", render: (e) => `${e.package} ${e.version}` },
              { label: "Fix by", numeric: true, render: (e) => day(e.fix_by) },
              { label: "Status", render: (e) => badges(e, today) },
            ], urgent)
            : notice("Nothing is overdue or flagged exploited.")),
        el("section", { class: "card stack-s" }, el("h3", {}, "Most exposed deployments"),
          counts.size
            ? [el("p", { class: "small muted" }, basis), ranked(counts, ctx.openDeployment)]
            : notice("No open exposures. Deployments appear here once scans match published advisories."))));
  }

  async function load() {
    const session = ctx.session();
    if (!session || session.role !== "ops") {
      reset();
      return;
    }
    await whileBusy(refresh, async () => {
      if (!result.querySelector(".stats")) replace(result, skeleton(6));
      try {
        const [summary, exposures] = await Promise.all([session.api.summary(), loadExposures(session.api)]);
        if (ctx.session() !== session) return;
        ctx.setToday(summary.day);
        render(summary, exposures);
      } catch (error) {
        if (ctx.session() === session) replace(result, notice(describeError(error), "error"));
      }
    });
  }

  reset();
  return { show: load, reset };
}
