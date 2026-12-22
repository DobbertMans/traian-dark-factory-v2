import { describeError } from "../api.js";
import { badges, idButton, packageLabel, viaText } from "../components.js";
import { day, formulaText, ID_PATTERN, num, weigh } from "../domain.js";
import { el, field, notice, replace, skeleton, table, whileBusy } from "../dom.js";
import { ECOSYSTEMS } from "../versions.js";

const SORTS = {
  service: null,
  fixBy: (a, b) => a.fix_by - b.fix_by,
  opened: (a, b) => b.opened_day - a.opened_day,
  package: (a, b) => (a.package < b.package ? -1 : a.package > b.package ? 1 : 0),
};
const FILTERS = {
  all: () => true,
  overdue: (e) => e.overdue,
  exploited: (e) => e.exploited,
  attention: (e) => e.overdue || e.exploited,
};

const select = (options) => el("select", {}, options.map(([value, text]) => el("option", { value }, text)));

export function createExposuresView(root, ctx) {
  // All view state lives in this closure.
  const state = { cursors: [null], page: null, deploymentId: "", ecosystem: "", asOf: null, known: null, limit: 50 };

  const deploymentInput = el("input", { type: "text", spellcheck: "false", autocapitalize: "off" });
  const ecosystemSelect = select([["", "All ecosystems"], ...ECOSYSTEMS.map((name) => [name, name])]);
  const asOfInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const knownInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const limitSelect = select([["25", "25"], ["50", "50"], ["100", "100"], ["500", "500"]]);
  limitSelect.value = String(state.limit);
  const apply = el("button", { type: "submit", class: "btn btn-primary" }, "Load exposures");
  const statusSelect = select([["all", "All statuses"], ["attention", "Overdue or exploited"], ["overdue", "Overdue"], ["exploited", "Exploited"]]);
  const searchInput = el("input", { type: "search" });
  const sortSelect = select([["service", "Id order"], ["fixBy", "Fix-by soonest"], ["opened", "Recently opened"], ["package", "Package name"]]);
  const previous = el("button", { type: "button", class: "btn" }, "Previous page");
  const next = el("button", { type: "button", class: "btn" }, "Next page");
  const pageLabel = el("p", { class: "small muted", role: "status" });
  const result = el("div", { class: "result", "aria-live": "polite" });

  const form = el("form", { class: "card row", novalidate: true },
    field("exposure-deployment", "Deployment id (optional)", deploymentInput, true),
    field("exposure-ecosystem", "Ecosystem", ecosystemSelect),
    field("exposure-limit", "Rows per page", limitSelect),
    field("exposure-as-of", "As of day (optional)", asOfInput),
    field("exposure-known", "As known on day (optional)", knownInput),
    apply);
  const refine = el("div", { class: "row" },
    field("exposure-status", "Status on this page", statusSelect),
    field("exposure-search", "Search this page", searchInput, true),
    field("exposure-sort", "Sort this page by", sortSelect));
  replace(root, el("div", { class: "stack" }, form, refine, result,
    el("div", { class: "row" }, previous, next, pageLabel)));

  const canRead = () => Boolean(ctx.session()) && ctx.session().role !== "feed";

  function reset() {
    state.cursors = [null];
    state.page = null;
    apply.disabled = !canRead();
    previous.disabled = true;
    next.disabled = true;
    pageLabel.textContent = "";
    replace(result, notice(canRead()
      ? "Press Load exposures to list what is open."
      : "Open the dashboard, or enter a team token above, to list open exposures."));
  }

  function weightCell(exposure) {
    const holder = el("div", {});
    const button = el("button", { type: "button", class: "btn", "aria-label": `Explain weight of ${exposure.advisory_id} on ${exposure.deployment_id}` }, "Explain");
    button.addEventListener("click", () => whileBusy(button, async () => {
      const session = ctx.session();
      try {
        const [summary, deployment, advisory] = await Promise.all([
          session.api.summary(),
          session.api.deployment(exposure.deployment_id),
          session.api.advisory(exposure.advisory_id),
        ]);
        ctx.setToday(summary.day);
        replace(holder, el("p", { class: "small", role: "status" }, `Weight on day ${summary.day}: ${formulaText(weigh(exposure, deployment, advisory, summary.day))}`), button);
      } catch (error) {
        replace(holder, el("p", { class: "notice error small", role: "alert" }, describeError(error)), button);
      }
    }));
    holder.append(button);
    return holder;
  }

  function renderRows() {
    if (!state.page) return;
    const session = ctx.session();
    const ops = session && session.role === "ops";
    const needle = searchInput.value.trim().toLowerCase();
    let rows = state.page.exposures.filter(FILTERS[statusSelect.value]).filter((e) =>
      !needle || [e.deployment_id, e.advisory_id, e.package, e.version, ...(e.via || [])].some((v) => v.toLowerCase().includes(needle)));
    if (SORTS[sortSelect.value]) rows = [...rows].sort(SORTS[sortSelect.value]);

    if (!state.page.exposures.length) {
      replace(result, notice("No open exposures match. They appear when a scanned version falls inside a published advisory's range."));
      return;
    }
    if (!rows.length) {
      replace(result, notice("No exposure on this page matches. Clear the search or status filter, or try another page."));
      return;
    }
    const columns = [
      { label: "Deployment", render: (e) => idButton(e.deployment_id, `Open deployment ${e.deployment_id}`, ctx.openDeployment) },
      { label: "Advisory", render: (e) => (ops ? idButton(e.advisory_id, `Open advisory ${e.advisory_id}`, ctx.openAdvisory) : e.advisory_id) },
      { label: "Package", render: packageLabel },
      { label: "Running", render: (e) => e.version },
      { label: "Brought in by", render: viaText },
      { label: "Opened", numeric: true, render: (e) => day(e.opened_day) },
      { label: "Fix by", numeric: true, render: (e) => day(e.fix_by) },
      { label: "Status", render: (e) => badges(e, state.asOf ?? ctx.today()) },
    ];
    // The weight explanation uses today's records, so it is not offered for the past.
    if (ops && state.asOf === null) columns.push({ label: "Weight", render: weightCell });
    replace(result, table(`${state.asOf === null ? "Now" : `As of the end of day ${state.asOf}${state.known === null ? "" : `, as known on day ${state.known}`}`}: showing ${num(rows.length)} of ${num(state.page.exposures.length)} on this page`, columns, rows));
  }

  async function load() {
    const session = ctx.session();
    if (!canRead()) return;
    const after = state.cursors[state.cursors.length - 1];
    previous.disabled = true;
    next.disabled = true;
    await whileBusy(apply, async () => {
      if (!result.querySelector("table")) replace(result, skeleton(5));
      result.setAttribute("aria-busy", "true");
      try {
        const page = await session.api.exposures({ deploymentId: state.deploymentId, ecosystem: state.ecosystem, asOf: state.asOf, known: state.known, limit: state.limit, after });
        if (session.role === "ops") ctx.setToday((await session.api.summary()).day);
        if (ctx.session() !== session) return;
        state.page = page;
        renderRows();
        previous.disabled = state.cursors.length === 1;
        next.disabled = !page.has_more;
        pageLabel.textContent = `Page ${state.cursors.length}${page.has_more ? "" : " (last)"}`;
      } catch (error) {
        if (ctx.session() !== session) return;
        state.page = null;
        pageLabel.textContent = "";
        previous.disabled = state.cursors.length === 1;
        replace(result, notice(describeError(error), "error"));
      } finally {
        result.removeAttribute("aria-busy");
      }
    });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const id = deploymentInput.value.trim();
    if (id && !ID_PATTERN.test(id)) {
      deploymentInput.setAttribute("aria-invalid", "true");
      replace(result, notice("A deployment id uses 1–64 letters, digits, or _ . : - characters.", "error"));
      return;
    }
    deploymentInput.removeAttribute("aria-invalid");
    if (asOfInput.validity.badInput || (asOfInput.value && !/^\d+$/.test(asOfInput.value))) {
      replace(result, notice("The day is a whole number of 0 or more, or empty for now.", "error"));
      return;
    }
    const asOf = asOfInput.value === "" ? null : Number(asOfInput.value);
    const known = /^\d+$/.test(knownInput.value) ? Number(knownInput.value) : null;
    if (knownInput.validity.badInput || (knownInput.value && (known === null || asOf === null || known < asOf))) {
      replace(result, notice("“As known on” needs an “As of” day, and cannot be earlier than it.", "error"));
      return;
    }
    state.asOf = asOf;
    state.known = known;
    state.deploymentId = id;
    state.ecosystem = ecosystemSelect.value;
    state.limit = Number(limitSelect.value);
    state.cursors = [null];
    load();
  });
  next.addEventListener("click", () => {
    const rows = state.page && state.page.exposures;
    if (!rows || !rows.length) return;
    const last = rows[rows.length - 1];
    state.cursors.push(`${last.deployment_id}/${last.advisory_id}`);
    load();
  });
  previous.addEventListener("click", () => {
    if (state.cursors.length > 1) state.cursors.pop();
    load();
  });
  statusSelect.addEventListener("change", renderRows);
  sortSelect.addEventListener("change", renderRows);
  searchInput.addEventListener("input", renderRows);

  reset();
  return { show: () => (canRead() && !state.page ? load() : undefined), reset };
}
