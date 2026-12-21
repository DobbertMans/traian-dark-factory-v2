import { describeError, eachExposurePage } from "../api.js";
import { badges, ecosystemBadge, idButton } from "../components.js";
import { day, num } from "../domain.js";
import { el, notice, replace, skeleton, table, whileBusy } from "../dom.js";

const TOP_URGENT = 10;
const urgency = (a, b) => Number(b.overdue) - Number(a.overdue) || a.fix_by - b.fix_by;

// Keeps only what the lists need, so large fleets are not held in memory.
function createTally() {
  const tally = { scanned: 0, urgent: [], counts: new Map() };
  tally.add = (rows) => {
    tally.scanned += rows.length;
    for (const e of rows) tally.counts.set(e.deployment_id, (tally.counts.get(e.deployment_id) || 0) + 1);
    tally.urgent = tally.urgent.concat(rows.filter((e) => e.overdue || e.exploited)).sort(urgency).slice(0, TOP_URGENT);
  };
  return tally;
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

  function renderStats(summary) {
    return el("dl", { class: "stats", id: "summary-stats" },
      stat("Fleet risk", num(summary.risk), "Sum of open exposure weights", true),
      stat("Open exposures", num(summary.open_exposures), "Deployment and advisory pairs"),
      stat("Overdue", num(summary.overdue), "Past their fix-by day"),
      stat("Exploited", num(summary.exploited_open), "Open and flagged exploited"),
      stat("As of", day(summary.day), "Latest day accepted"));
  }

  function renderLists(today, tally, complete) {
    const basis = complete
      ? `Based on all ${num(tally.scanned)} open exposures.`
      : `Based on the first ${num(tally.scanned)} open exposures only.`;
    return el("div", { class: "split" },
      el("section", { class: "card" }, el("h3", {}, "Needs attention first"),
        tally.urgent.length
          ? table(`Overdue or exploited: overdue first, then earliest fix-by. ${basis}`, [
            { label: "Deployment", render: (e) => idButton(e.deployment_id, `Open deployment ${e.deployment_id}`, ctx.openDeployment) },
            { label: "Advisory", render: (e) => idButton(e.advisory_id, `Open advisory ${e.advisory_id}`, ctx.openAdvisory) },
            { label: "Package", render: (e) => el("span", {}, ecosystemBadge(e), ` ${e.package} ${e.version}`) },
            { label: "Fix by", numeric: true, render: (e) => day(e.fix_by) },
            { label: "Status", render: (e) => badges(e, today) },
          ], tally.urgent)
          : notice("Nothing is overdue or flagged exploited.")),
      el("section", { class: "card stack-s" }, el("h3", {}, "Most exposed deployments"),
        tally.counts.size
          ? [el("p", { class: "small muted" }, basis), ranked(tally.counts, ctx.openDeployment)]
          : notice("No open exposures. Deployments appear here once scans match published advisories.")));
  }

  async function load() {
    const session = ctx.session();
    if (!session || session.role !== "ops") {
      reset();
      return;
    }
    await whileBusy(refresh, async () => {
      const current = () => ctx.session() === session;
      if (!result.querySelector(".stats")) replace(result, skeleton(6));
      try {
        const summary = await session.api.summary();
        if (!current()) return;
        ctx.setToday(summary.day);
        const progress = el("p", { class: "notice", role: "status" }, "Reading open exposures…");
        replace(result, renderStats(summary), progress, skeleton(6));
        const tally = createTally();
        const complete = await eachExposurePage(session.api, {}, (rows) => {
          if (!current()) return false;
          tally.add(rows);
          progress.textContent = `Reading open exposures… ${num(tally.scanned)} of ${num(summary.open_exposures)}`;
          return true;
        });
        if (current()) replace(result, renderStats(summary), renderLists(summary.day, tally, complete));
      } catch (error) {
        if (current()) replace(result, notice(describeError(error), "error"));
      }
    });
  }

  reset();
  return { show: load, reset };
}
