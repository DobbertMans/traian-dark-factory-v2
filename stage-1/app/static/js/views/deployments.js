import { badges, facts, idButton } from "../components.js";
import { day, nextWindowDays, num } from "../domain.js";
import { el, notice, table } from "../dom.js";
import { createLookup } from "./lookup.js";

const MAX_PAGES = 4;

async function fetchRecord(ctx, session, id) {
  const deployment = await session.api.deployment(id);
  const exposures = [];
  let after = null;
  let more = true;
  for (let page = 0; page < MAX_PAGES && more; page += 1) {
    const chunk = await session.api.exposures({ deploymentId: id, limit: 500, after });
    exposures.push(...chunk.exposures);
    const last = chunk.exposures[chunk.exposures.length - 1];
    more = chunk.has_more && Boolean(last);
    if (last) after = `${last.deployment_id}/${last.advisory_id}`;
  }
  if (session.role === "ops") ctx.setToday((await session.api.summary()).day);
  return { deployment, exposures, complete: !more };
}

function render(ctx, { deployment, exposures, complete }) {
  const ops = ctx.session().role === "ops";
  const today = ctx.today();
  const openFor = (name) => exposures.filter((e) => e.package === name).length;
  const upcoming = today === null ? null : nextWindowDays(deployment.windows, today);
  return [
    el("section", { class: "card stack-s" },
      el("h3", {}, `Deployment ${deployment.deployment_id}`),
      facts([
        ["Team", deployment.team_id],
        ["Criticality (1–5)", String(deployment.criticality)],
        ["Maintenance windows (day mod 7)", deployment.windows.join(", ")],
        ["Next window days", upcoming ? upcoming.join(", ") : "Shown to operations"],
        ["Last scan", deployment.last_scan_day === null ? "Never scanned" : day(deployment.last_scan_day)],
        ["Open exposures", `${num(exposures.length)}${complete ? "" : "+"}`],
      ])),
    el("section", { class: "card" }, el("h3", {}, "Open exposures"),
      exposures.length
        ? table("Exposures of this deployment", [
          { label: "Advisory", render: (e) => (ops ? idButton(e.advisory_id, `Open advisory ${e.advisory_id}`, ctx.openAdvisory) : e.advisory_id) },
          { label: "Package", render: (e) => `${e.package} ${e.version}` },
          { label: "Opened", numeric: true, render: (e) => day(e.opened_day) },
          { label: "Fix by", numeric: true, render: (e) => day(e.fix_by) },
          { label: "Status", render: (e) => badges(e, today) },
        ], exposures)
        : notice("This deployment has no open exposures.")),
    el("section", { class: "card" }, el("h3", {}, "What it runs"),
      deployment.packages.length
        ? table("Packages from the latest scan", [
          { label: "Package", render: (p) => p.package },
          { label: "Version", render: (p) => p.version },
          { label: "Open exposures", numeric: true, render: (p) => num(openFor(p.package)) },
        ], deployment.packages)
        : notice(deployment.last_scan_day === null
          ? "No scan has been reported yet. Packages appear after the first scan."
          : "The latest scan reported that nothing is running.")),
  ];
}

export function createDeploymentsView(root, ctx) {
  return createLookup(root, ctx, {
    inputId: "deployment-id",
    label: "Deployment id",
    button: "Show deployment",
    noun: "a deployment",
    idle: "Enter a deployment id to see its windows, packages and open exposures.",
    allowed: () => true,
    denied: "",
    fetchRecord: (session, id) => fetchRecord(ctx, session, id),
    render: (record) => render(ctx, record),
  });
}
