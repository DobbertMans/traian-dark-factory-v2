// Reading the past (stage 3): the fleet at the end of one day against another.
import { allExposures, describeError } from "../api.js";
import { idButton, packageLabel, viaText } from "../components.js";
import { day, num } from "../domain.js";
import { el, field, notice, replace, skeleton, table, whileBusy } from "../dom.js";

const LIMIT = 50;
const MEASURES = [["risk", "Fleet risk"], ["open_exposures", "Open exposures"], ["overdue", "Overdue"], ["exploited_open", "Exploited, open"]];
const key = (e) => `${e.deployment_id}/${e.advisory_id}`;
const signed = (n) => (n > 0 ? `+${num(n)}` : num(n));

export function createHistoryView(root, ctx) {
  const number = () => el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const fromInput = number();
  const toInput = number();
  const submit = el("button", { type: "submit", class: "btn btn-primary" }, "Compare days");
  const result = el("div", { class: "stack result", "aria-live": "polite" });
  const form = el("form", { class: "card row", novalidate: true },
    field("history-from", "Earlier day", fromInput), field("history-to", "Later day", toInput), submit);
  replace(root, el("div", { class: "stack" }, form, result));

  const permitted = () => ctx.session() && ctx.session().role === "ops";

  function reset() {
    submit.disabled = !permitted();
    fromInput.value = "";
    toInput.value = "";
    replace(result, notice(permitted()
      ? "Choose two days to see how the fleet stood at the end of each, and what changed between them."
      : "Open the dashboard with the operations token to read the past."));
  }

  function changes(title, empty, rows) {
    return el("section", { class: "card" }, el("h3", {}, `${title} (${num(rows.length)})`),
      rows.length
        ? table(rows.length > LIMIT ? `First ${LIMIT} of ${num(rows.length)}` : "All of them", [
          { label: "Deployment", render: (e) => idButton(e.deployment_id, `Open deployment ${e.deployment_id}`, ctx.openDeployment) },
          { label: "Advisory", render: (e) => idButton(e.advisory_id, `Open advisory ${e.advisory_id}`, ctx.openAdvisory) },
          { label: "Package", render: (e) => el("span", {}, packageLabel(e), ` ${e.version}`) },
          { label: "Brought in by", render: (e) => viaText(e) },
          { label: "Fix by", numeric: true, render: (e) => day(e.fix_by) },
        ], rows.slice(0, LIMIT))
        : notice(empty));
  }

  function render(before, after) {
    const earlier = new Set(before.open.map(key));
    const later = new Set(after.open.map(key));
    const rows = MEASURES.map(([name, label]) => ({ label, a: before.summary[name], b: after.summary[name] }));
    return [
      el("section", { class: "card" }, el("h3", {}, "Totals at the end of each day"),
        table(`Day ${before.summary.day} against day ${after.summary.day}`, [
          { label: "Measure", render: (r) => r.label },
          { label: `Day ${before.summary.day}`, numeric: true, render: (r) => num(r.a) },
          { label: `Day ${after.summary.day}`, numeric: true, render: (r) => num(r.b) },
          { label: "Change", numeric: true, render: (r) => signed(r.b - r.a) },
        ], rows)),
      changes("Opened in between", "No new exposure is open on the later day.", after.open.filter((e) => !earlier.has(key(e)))),
      changes("Closed in between", "Everything open on the earlier day is still open.", before.open.filter((e) => !later.has(key(e)))),
    ];
  }

  async function read(api, asOf) {
    const summary = await api.summary({ asOf });
    const { all } = await allExposures(api, { asOf });
    return { summary, open: all };
  }

  async function show() {
    const session = ctx.session();
    if (!permitted() || toInput.value !== "") return;
    try {
      const summary = await session.api.summary();
      ctx.setToday(summary.day);
      if (ctx.session() === session && toInput.value === "") {
        toInput.value = String(summary.day);
        fromInput.value = String(Math.max(0, summary.day - 7));
      }
    } catch {
      // The days are only convenient defaults; the form works without them.
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const session = ctx.session();
    if (!permitted()) return;
    const days = [fromInput, toInput].map((input) => (/^\d+$/.test(input.value) ? Number(input.value) : null));
    if (days[0] === null || days[1] === null || days[0] > days[1]) {
      replace(result, notice("Enter two whole days, the earlier one first.", "error"));
      return;
    }
    await whileBusy(submit, async () => {
      replace(result, skeleton(6));
      try {
        const [before, after] = [await read(session.api, days[0]), await read(session.api, days[1])];
        if (ctx.session() === session) replace(result, render(before, after));
      } catch (error) {
        if (ctx.session() === session) replace(result, notice(describeError(error), "error"));
      }
    });
  });

  reset();
  return { show, reset };
}
