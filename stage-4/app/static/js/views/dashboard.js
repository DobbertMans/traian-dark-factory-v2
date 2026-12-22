// The required operations dashboard: fleet summary and the first 50 exposures.
import { describeError, isAuthError } from "../api.js";
import { idButton, viaText } from "../components.js";
import { el, notice, replace, skeleton } from "../dom.js";

const ROWS = 50;
const SUMMARY = [
  ["summary-risk", "risk", "Fleet risk"],
  ["summary-open-exposures", "open_exposures", "Open exposures"],
  ["summary-overdue", "overdue", "Overdue"],
  ["summary-exploited-open", "exploited_open", "Exploited, open"],
  ["summary-day", "day", "As of day"],
];
const stateOf = (e) => (e.exploited ? "exploited" : e.overdue ? "overdue" : "open");
const STATE_STYLE = { exploited: "warn", overdue: "danger", open: "ok" };

export function createDashboardView(section, ctx) {
  const summaryArea = section.querySelector("#summary");
  const rows = section.querySelector("[data-testid=exposures]");
  const select = section.querySelector("select");
  const note = section.querySelector("#exposure-note");
  const problem = el("div", {});
  summaryArea.before(problem);
  let latest = 0; // only the newest request may draw

  const exposures = (api) => api.exposures({ ecosystem: select.value, limit: ROWS });

  function cell(label, content, numeric = false) {
    return el("span", { role: "cell", "data-label": label, class: numeric ? "num" : null }, content);
  }

  function row(exposure) {
    const id = `exposure-${exposure.deployment_id}/${exposure.advisory_id}`;
    const state = stateOf(exposure);
    const value = (suffix, text, className = null) => el("span", { "data-testid": `${id}-${suffix}`, class: className }, text);
    return el("div", { role: "row", class: "exposure-row", "data-testid": id },
      cell("Deployment", idButton(exposure.deployment_id, `Open deployment ${exposure.deployment_id}`, ctx.openDeployment)),
      cell("Advisory", idButton(exposure.advisory_id, `Open advisory ${exposure.advisory_id}`, ctx.openAdvisory)),
      cell("Package", value("package", `${exposure.ecosystem} ${exposure.package}`)),
      cell("Version", value("version", exposure.version)),
      cell("Brought in by", viaText(exposure)),
      cell("Fix by (day)", value("due", String(exposure.fix_by)), true),
      cell("State", el("span", { class: "badges" },
        value("state", state, `badge ${STATE_STYLE[state]}`),
        (exposure.accepted_until ?? null) === null ? null
          : el("span", { class: "badge eco" }, `accepted to day ${exposure.accepted_until}`))));
  }

  function renderRows(page) {
    replace(rows, page.exposures.map(row));
    const ecosystem = select.value ? `${select.value} ` : "";
    note.textContent = !page.exposures.length
      ? `No open ${ecosystem}exposures. They appear when a scanned version falls inside an advisory's range.`
      : page.has_more
        ? `Showing the first ${page.exposures.length} open ${ecosystem}exposures. The Exposures view pages through the rest.`
        : `Showing all ${page.exposures.length} open ${ecosystem}exposures.`;
  }

  function renderSummary(summary) {
    replace(summaryArea, el("dl", { class: "stats" }, SUMMARY.map(([testid, key, label], i) =>
      el("div", { class: i === 0 ? "card stat lead" : "card stat" },
        el("dt", {}, label),
        el("dd", { "data-testid": testid }, String(summary[key]))))));
  }

  function clear() {
    latest += 1;
    replace(problem);
    replace(summaryArea, notice("Fleet risk, open and overdue exposures appear here once the dashboard is open."));
    replace(rows);
    note.textContent = "The first 50 open exposures appear here once the dashboard is open.";
  }

  // Reads with `api`; returns what to draw, or throws the API's refusal.
  async function read(api) {
    if (!summaryArea.querySelector(".stats")) replace(summaryArea, skeleton(3));
    select.disabled = true; // so the rows drawn always match the chosen filter
    try {
      const summary = await api.summary(); // ops only, so it goes first
      return { summary, page: await exposures(api) };
    } catch (error) {
      if (!summaryArea.querySelector(".stats")) clear();
      throw error;
    } finally {
      select.disabled = false;
    }
  }

  function render({ summary, page }) {
    latest += 1;
    replace(problem);
    ctx.setToday(summary.day);
    renderSummary(summary);
    renderRows(page);
  }

  function showProblem(error) {
    replace(problem, notice(describeError(error), "error"));
  }

  select.addEventListener("change", async () => {
    const session = ctx.session();
    if (!session || session.role !== "ops") return;
    latest += 1;
    const ticket = latest;
    replace(problem);
    replace(rows);
    note.textContent = "Loading exposures…";
    select.disabled = true;
    try {
      const page = await exposures(session.api);
      if (ticket === latest) renderRows(page);
    } catch (error) {
      if (ticket !== latest) return;
      if (isAuthError(error)) ctx.tokenRefused(error);
      else {
        note.textContent = "";
        showProblem(error);
      }
    } finally {
      select.disabled = false;
    }
  });

  clear();
  return { show: () => {}, reset: clear, read, render, showProblem };
}
