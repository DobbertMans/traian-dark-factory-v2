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
  const fromKnown = number();
  const toInput = number();
  const toKnown = number();
  const submit = el("button", { type: "submit", class: "btn btn-primary" }, "Compare days");
  const result = el("div", { class: "stack result", "aria-live": "polite" });
  const form = el("form", { class: "card row", novalidate: true },
    field("history-from", "Earlier day", fromInput), field("history-from-known", "Earlier, as known on (optional)", fromKnown),
    field("history-to", "Later day", toInput), field("history-to-known", "Later, as known on (optional)", toKnown), submit,
    el("p", { class: "small muted full" }, "To see what late scans changed, pick the same day twice and give only one side a “known on” day."));
  replace(root, el("div", { class: "stack" }, form, result));

  const permitted = () => ctx.session() && ctx.session().role === "ops";

  function reset() {
    submit.disabled = !permitted();
    for (const input of [fromInput, fromKnown, toInput, toKnown]) input.value = "";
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
        table(`${before.title} against ${after.title}`, [
          { label: "Measure", render: (r) => r.label },
          { label: before.title, numeric: true, render: (r) => num(r.a) },
          { label: after.title, numeric: true, render: (r) => num(r.b) },
          { label: "Change", numeric: true, render: (r) => signed(r.b - r.a) },
        ], rows)),
      changes("Only on the later side", "Nothing is open on the later side that was not on the earlier one.", after.open.filter((e) => !earlier.has(key(e)))),
      changes("Only on the earlier side", "Everything open on the earlier side is still open on the later one.", before.open.filter((e) => !later.has(key(e)))),
    ];
  }

  async function read(api, asOf, known) {
    const summary = await api.summary({ asOf, known });
    const { all } = await allExposures(api, { asOf, known });
    return { summary, open: all, title: known === null ? `Day ${asOf}` : `Day ${asOf}, known on ${known}` };
  }

  // Defaults come from the day already read, so nothing arrives late over typing.
  function show() {
    const today = ctx.today();
    if (!permitted() || today === null || fromInput.value !== "" || toInput.value !== "") return;
    toInput.value = String(today);
    fromInput.value = String(Math.max(0, today - 7));
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const session = ctx.session();
    if (!permitted()) return;
    const whole = (input) => (/^\d+$/.test(input.value) ? Number(input.value) : null);
    const [from, to] = [whole(fromInput), whole(toInput)];
    const knowns = [[fromKnown, from], [toKnown, to]].map(([input, asOf]) => {
      const value = whole(input);
      const bad = input.validity.badInput || (input.value !== "" && (value === null || asOf === null || value < asOf));
      return bad ? undefined : value;
    });
    if (from === null || to === null || from > to || knowns.includes(undefined)) {
      replace(result, notice("Enter two whole days, the earlier one first. A “known on” day cannot be before its day.", "error"));
      return;
    }
    await whileBusy(submit, async () => {
      replace(result, skeleton(6));
      try {
        const before = await read(session.api, from, knowns[0]);
        const after = await read(session.api, to, knowns[1]);
        if (ctx.session() === session) replace(result, render(before, after));
      } catch (error) {
        if (ctx.session() === session) replace(result, notice(describeError(error), "error"));
      }
    });
  });

  reset();
  return { show, reset };
}
