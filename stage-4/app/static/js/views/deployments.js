import { allExposures } from "../api.js";
import { badges, ecosystemBadge, facts, idButton, packageLabel, viaText } from "../components.js";
import { day, nextWindowDays, num } from "../domain.js";
import { el, field, notice, replace, table } from "../dom.js";
import { createAcceptSection } from "./accept.js";
import { createFreezeSection } from "./freeze.js";
import { createLookup } from "./lookup.js";

async function fetchRecord(ctx, session, id, asOf) {
  const deployment = await session.api.deployment(id, { asOf });
  const { all: exposures, complete } = await allExposures(session.api, { deploymentId: id, asOf });
  if (session.role === "ops") ctx.setToday((await session.api.summary()).day);
  return { deployment, exposures, complete, asOf };
}

function render(ctx, { deployment, exposures, complete, asOf }) {
  const ops = ctx.session().role === "ops";
  const historic = asOf !== null;
  const today = historic ? asOf : ctx.today();
  const openFor = (p) => exposures.filter((e) => e.package === p.package && e.ecosystem === p.ecosystem).length;
  const upcoming = today === null || historic ? null : nextWindowDays(deployment.windows, today);
  const exposureList = el("div", {});
  const renderExposures = (list) => replace(exposureList, list.length
    ? table("Exposures of this deployment", [
      { label: "Advisory", render: (e) => (ops ? idButton(e.advisory_id, `Open advisory ${e.advisory_id}`, ctx.openAdvisory) : e.advisory_id) },
      { label: "Package", render: (e) => el("span", {}, ecosystemBadge(e), ` ${e.package} ${e.version}`) },
      { label: "Brought in by", render: viaText },
      { label: "Opened", numeric: true, render: (e) => day(e.opened_day) },
      { label: "Fix by", numeric: true, render: (e) => day(e.fix_by) },
      { label: "Status", render: (e) => badges(e, today) },
    ], list)
    : notice("This deployment has no open exposures."));
  renderExposures(exposures);
  return [
    historic ? notice(`This is how the deployment stood at the end of day ${asOf}.`, "info") : null,
    el("section", { class: "card stack-s" },
      el("h3", {}, `Deployment ${deployment.deployment_id}`),
      facts([
        ["Team", deployment.team_id],
        ["Criticality (1–5)", String(deployment.criticality)],
        ["Maintenance windows (day mod 7)", deployment.windows.join(", ")],
        ["Next window days", upcoming ? upcoming.join(", ") : historic ? "Not shown for the past" : "Shown to operations"],
        ["Last scan", deployment.last_scan_day === null ? "Never scanned" : day(deployment.last_scan_day)],
        ["Open exposures", `${num(exposures.length)}${complete ? "" : "+"}`],
      ])),
    historic ? null : createFreezeSection(ctx.session(), deployment.deployment_id, today),
    historic ? null : createAcceptSection(ctx.session(), deployment.deployment_id, exposures, today, async () => {
      const { all } = await allExposures(ctx.session().api, { deploymentId: deployment.deployment_id });
      renderExposures(all);
    }),
    el("section", { class: "card" }, el("h3", {}, "Open exposures"), exposureList),
    el("section", { class: "card" }, el("h3", {}, "What it runs"),
      deployment.packages.length
        ? table("Packages from the latest scan", [
          { label: "Package", render: packageLabel },
          { label: "Version", render: (p) => p.version },
          { label: "Open exposures", numeric: true, render: (p) => num(openFor(p)) },
        ], deployment.packages)
        : notice(deployment.last_scan_day === null
          ? "No scan has been reported yet. Packages appear after the first scan."
          : "The latest scan reported that nothing is running.")),
  ];
}

export function createDeploymentsView(root, ctx) {
  const asOfInput = el("input", { type: "number", min: "0", step: "1", inputmode: "numeric" });
  // A link from elsewhere always shows the deployment as it is now.
  const asOf = () => (/^\d+$/.test(asOfInput.value) ? Number(asOfInput.value) : null);
  const view = createLookup(root, ctx, {
    extra: field("deployment-as-of", "As of day (optional)", asOfInput),
    inputId: "deployment-id",
    label: "Deployment id",
    button: "Show deployment",
    noun: "a deployment",
    idle: "Enter a deployment id to see its windows, packages and open exposures.",
    allowed: (session) => session.role !== "feed",
    denied: "Deployments are readable by operations and team tokens only.",
    fetchRecord: (session, id) => fetchRecord(ctx, session, id, asOf()),
    render: (record) => render(ctx, record),
  });
  return {
    ...view,
    reset() { asOfInput.value = ""; view.reset(); },
    open(id) { asOfInput.value = ""; return view.open(id); },
  };
}
