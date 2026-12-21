import { allExposures, describeError, isUnconfirmed, newRequestKey } from "../api.js";
import { idButton, packageLabel } from "../components.js";
import { day, formulaText, inRanges, num, weigh } from "../domain.js";
import { el, field, notice, replace, skeleton, table, whileBusy } from "../dom.js";
import { slotsUsed } from "../versions.js";

// Which open exposures an upgrade closes (§10), with their weights (§11).
async function explainUpgrade(api, upgrade) {
  const [summary, deployment, open] = await Promise.all([
    api.summary(),
    api.deployment(upgrade.deployment_id),
    allExposures(api, { deploymentId: upgrade.deployment_id }),
  ]);
  const exposures = open.all.filter((e) => e.package === upgrade.package && e.ecosystem === upgrade.ecosystem);
  const advisories = await Promise.all(exposures.map((e) => api.advisory(e.advisory_id)));
  return exposures.map((exposure, i) => ({
    exposure,
    closes: !inRanges(upgrade.ecosystem, upgrade.version, advisories[i].ranges),
    weight: weigh(exposure, deployment, advisories[i], summary.day),
  }));
}

function inspector(ctx, upgrade) {
  const panel = el("div", { class: "stack-s", "aria-live": "polite" });
  const button = el("button", {
    type: "button", class: "btn", "aria-expanded": "false",
    "aria-label": `Inspect upgrade of ${upgrade.package} on ${upgrade.deployment_id}`,
  }, "Inspect");
  button.addEventListener("click", () => whileBusy(button, async () => {
    if (button.getAttribute("aria-expanded") === "true") {
      button.setAttribute("aria-expanded", "false");
      replace(panel);
      return;
    }
    try {
      const rows = await explainUpgrade(ctx.session().api, upgrade);
      button.setAttribute("aria-expanded", "true");
      replace(panel, rows.length
        ? el("ul", { class: "small" }, rows.map((r) => el("li", {},
          `${r.closes ? "Closes" : "Leaves open"} ${r.exposure.advisory_id} (running ${r.exposure.version}): ${formulaText(r.weight)}`)))
        : el("p", { class: "small" }, "No open exposure of this package remains on the deployment."));
    } catch (error) {
      replace(panel, el("p", { class: "notice error small" }, describeError(error)));
    }
  }));
  return el("div", { class: "stack-s" }, button, panel);
}

export function createPlansView(root, ctx) {
  // `pending` remembers a plan request whose answer never arrived (§12).
  const state = { history: [], pending: null };
  const dayInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const slotsInput = el("input", { type: "number", min: "0", max: "1000", step: "1", inputmode: "numeric" });
  const submit = el("button", { type: "submit", class: "btn btn-primary" }, "Create plan");
  const result = el("div", { class: "stack result", "aria-live": "polite" });
  const history = el("div", { class: "stack-s" });
  const form = el("form", { class: "card row", novalidate: true },
    field("plan-day", "Day", dayInput),
    field("plan-slots", "Upgrade slots (0–1000)", slotsInput),
    submit,
    el("p", { class: "small muted" }, "Creating a plan is permanent: each day can have only one. It changes nothing a deployment runs until teams upgrade and scans report it."));
  replace(root, el("div", { class: "stack" }, form, result,
    el("section", { class: "card stack-s" }, el("h3", {}, "Plans created in this session"), history)));

  const permitted = () => ctx.session() && ctx.session().role === "ops";

  function renderHistory() {
    replace(history, state.history.length
      ? table("The service has no plan history endpoint; this list lasts until you disconnect.", [
        { label: "Day", numeric: true, render: (p) => day(p.day) },
        { label: "Slots", numeric: true, render: (p) => num(p.slots) },
        { label: "Upgrades", numeric: true, render: (p) => num(p.upgrades.length) },
        { label: "Open", render: (p) => el("button", { type: "button", class: "btn", "aria-label": `View plan for day ${p.day}`, onclick: () => renderPlan(p) }, "View") },
      ], state.history)
      : notice("Plans you create here are listed for quick review."));
  }

  function renderPlan(plan) {
    const used = slotsUsed(plan.upgrades);
    const unused = plan.slots - used;
    replace(result, el("section", { class: "card stack-s" },
      el("h3", {}, `Plan for day ${plan.day}`),
      el("p", { class: "notice success" }, `${num(plan.upgrades.length)} upgrades in ${num(used)} of ${num(plan.slots)} slots.`),
      el("p", { class: "small muted" }, "Upgrades of one wren, heron or crane package to the same version share a slot; each plain upgrade takes its own."),
      el("p", { class: "small muted" }, "Upgrades listed for the same deployment are carried out together, so that requirements between packages keep holding."),
      unused > 0 ? el("p", { class: "small muted" }, "Slots are left over only when no further allowed upgrade would close an open exposure.") : null,
      plan.upgrades.length
        ? table("Upgrades for teams to carry out on the plan day", [
          { label: "Deployment", render: (u) => idButton(u.deployment_id, `Open deployment ${u.deployment_id}`, ctx.openDeployment) },
          { label: "Package", render: packageLabel },
          { label: "Upgrade to", render: (u) => u.version },
          { label: "Effect", render: (u) => inspector(ctx, u) },
        ], plan.upgrades)
        : notice("No upgrades: nothing allowed on this day would close an open exposure, or there were no slots.")));
  }

  function reset() {
    state.history = [];
    state.pending = null;
    submit.disabled = !permitted();
    dayInput.value = "";
    slotsInput.value = "";
    dayInput.removeAttribute("aria-invalid");
    slotsInput.removeAttribute("aria-invalid");
    replace(result, notice(!ctx.session()
      ? "Open the dashboard with the operations token to ask for a day's patch plan."
      : permitted() ? "Choose a day and a number of slots, then create the plan." : "Plans can be created with operations tokens only."));
    renderHistory();
  }

  async function show() {
    const session = ctx.session();
    if (!permitted() || dayInput.value !== "") return;
    try {
      const summary = await session.api.summary();
      ctx.setToday(summary.day);
      if (ctx.session() === session && dayInput.value === "") dayInput.value = String(summary.day);
    } catch {
      // The day is only a convenience default; the form stays usable without it.
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const session = ctx.session();
    if (!permitted()) return;
    const values = [dayInput, slotsInput].map((input) => (/^\d+$/.test(input.value) ? Number(input.value) : null));
    const valid = [values[0] !== null, values[1] !== null && values[1] <= 1000];
    [dayInput, slotsInput].forEach((input, i) => input.setAttribute("aria-invalid", String(!valid[i])));
    if (!valid.every(Boolean)) {
      replace(result, notice("Enter a whole day number of 0 or more and between 0 and 1000 slots.", "error"));
      return;
    }
    await whileBusy(submit, async () => {
      replace(result, skeleton(4));
      const [planDay, slots] = values;
      const repeat = state.pending && state.pending.day === planDay && state.pending.slots === slots;
      const attempt = repeat ? state.pending : { day: planDay, slots, key: newRequestKey() };
      state.pending = attempt;
      try {
        const plan = await session.api.createPlan(planDay, slots, attempt.key);
        if (ctx.session() !== session) return;
        state.pending = null;
        ctx.setToday(Math.max(ctx.today() ?? 0, plan.day));
        state.history.unshift(plan);
        renderPlan(plan);
        renderHistory();
      } catch (error) {
        if (ctx.session() !== session) return;
        const unconfirmed = isUnconfirmed(error);
        if (!unconfirmed) state.pending = null;
        replace(result, notice(describeError(error), "error"), unconfirmed
          ? notice("The plan may or may not have been created. Press Create plan again with the same values: it will not create a second one.", "info")
          : null);
      }
    });
  });

  reset();
  return { show, reset };
}
