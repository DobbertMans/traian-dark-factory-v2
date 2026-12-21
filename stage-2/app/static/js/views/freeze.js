// Freeze a deployment for a range of days (stage 2, "Freezes").
import { el, field, replace } from "../dom.js";
import { createChangeForm, wholeNumber } from "../forms.js";

export function createFreezeSection(session, deploymentId, today) {
  const { api } = session;
  const made = el("div", { class: "stack-s" });
  const renderMade = () => {
    const own = session.freezes.filter((f) => f.deployment_id === deploymentId);
    replace(made, own.length
      ? [el("p", { class: "small muted" }, "Freezes made in this session (the service does not list earlier ones):"),
        el("ul", {}, own.map((f) => el("li", {}, `Day ${f.from} to day ${f.until} `,
          today !== null && today >= f.from && today <= f.until
            ? el("span", { class: "badge warn" }, "Frozen today") : null)))]
      : null);
  };
  const number = () => el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const [dayInput, fromInput, untilInput] = [number(), number(), number()];
  if (today !== null) dayInput.value = String(today);

  const form = createChangeForm({
    fields: [field("freeze-day", "Today's day", dayInput), field("freeze-from", "Frozen from day", fromInput), field("freeze-until", "Frozen until day", untilInput)],
    submitLabel: "Freeze deployment",
    hint: "No plan upgrades a frozen deployment, whatever its windows. A freeze cannot be removed here.",
    read: () => {
      const [day, from, until] = [dayInput, fromInput, untilInput].map(wholeNumber);
      if (day === null || from === null || until === null) return { problem: "Enter all three days as whole numbers of 0 or more." };
      if (from < day || until < from) return { problem: "Freezes run from today or later, and end on or after the day they start." };
      return { body: { deployment_id: deploymentId, from, until, day } };
    },
    send: async (body, key) => {
      const freeze = await api.freeze(body, key);
      session.freezes.push(freeze);
      renderMade();
      return freeze;
    },
    done: (freeze) => `${freeze.deployment_id} is frozen from day ${freeze.from} until day ${freeze.until}.`,
  });
  renderMade();
  return el("section", { class: "card stack-s" }, el("h3", {}, "Freeze this deployment"), form, made);
}
