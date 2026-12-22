// Accept the risk of an open exposure until a day (stage 4 "Accepted risk").
import { day } from "../domain.js";
import { el, field, replace } from "../dom.js";
import { createChangeForm, wholeNumber } from "../forms.js";

export function createAcceptSection(session, deploymentId, exposures, today, onAccepted) {
  if (!exposures.length) return null;
  const { api } = session;
  const advisory = el("select", {}, exposures.map((e) =>
    el("option", { value: e.advisory_id }, `${e.advisory_id} · ${e.ecosystem} ${e.package} ${e.version}`)));
  const number = () => el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  const dayInput = number();
  const untilInput = number();
  if (today !== null) dayInput.value = String(today);

  const made = el("div", { class: "stack-s" });
  const renderMade = () => {
    const own = session.acceptances.filter((a) => a.deployment_id === deploymentId);
    replace(made, own.length
      ? [el("p", { class: "small muted" }, "Accepted in this session:"),
        el("ul", {}, own.map((a) => el("li", {}, `${a.advisory_id}: ${day(a.from)} to ${day(a.until)}`)))]
      : null);
  };

  const form = createChangeForm({
    fields: [field("accept-advisory", "Exposure to accept", advisory, true),
      field("accept-day", "Today's day", dayInput), field("accept-until", "Accept until day", untilInput)],
    submitLabel: "Accept risk",
    hint: "While accepted, the exposure is not overdue, weighs nothing and no plan has to close it. An acceptance cannot be withdrawn here.",
    read: () => {
      const [now, until] = [dayInput, untilInput].map(wholeNumber);
      if (now === null || until === null || until < now) {
        return { problem: "Enter whole days; the acceptance ends today or later." };
      }
      return { body: { deployment_id: deploymentId, advisory_id: advisory.value, until, day: now } };
    },
    send: async (body, key) => {
      const acceptance = await api.accept(body, key);
      session.acceptances.push(acceptance);
      renderMade();
      await onAccepted();
      return acceptance;
    },
    done: (a) => `${a.advisory_id} is accepted from day ${a.from} until day ${a.until}.`,
  });
  renderMade();
  return el("section", { class: "card stack-s" }, el("h3", {}, "Accept risk"), form, made);
}
