// Wiring: session, navigation and view lifecycle.
import { createApi } from "./api.js";
import { createConnectBar } from "./connect.js";
import { initTheme } from "./theme.js";
import { createAdvisoriesView } from "./views/advisories.js";
import { createDashboardView } from "./views/dashboard.js";
import { createDeploymentsView } from "./views/deployments.js";
import { createExposuresView } from "./views/exposures.js";
import { createHistoryView } from "./views/history.js";
import { createInsightsView } from "./views/insights.js";
import { createPlansView } from "./views/plans.js";
import { createReleasesView } from "./views/releases.js";

const byId = (id) => document.getElementById(id);
const app = { session: null, today: null };

const ctx = {
  session: () => app.session,
  today: () => app.today,
  setToday: (value) => { app.today = value; },
  openDeployment: (id) => { navigate("deployments"); views.deployments.open(id); },
  openAdvisory: (id) => { navigate("advisories"); views.advisories.open(id); },
  tokenRefused: (error) => connectBar.refuse(error),
};

const factories = {
  insights: createInsightsView,
  exposures: createExposuresView,
  history: createHistoryView,
  deployments: createDeploymentsView,
  advisories: createAdvisoriesView,
  plans: createPlansView,
  releases: createReleasesView,
};
const views = Object.fromEntries(Object.entries(factories).map(([name, create]) =>
  [name, create(byId(`view-${name}`).querySelector("[data-root]"), ctx)]));
views.dashboard = createDashboardView(byId("view-dashboard"), ctx);

function currentView() {
  const name = window.location.hash.slice(1);
  return Object.hasOwn(views, name) ? name : "dashboard";
}

function showView(name) {
  for (const key of Object.keys(views)) byId(`view-${key}`).hidden = key !== name;
  for (const link of document.querySelectorAll(".tabs a")) {
    if (link.dataset.view === name) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

let shown = null;
function route() {
  const name = currentView();
  if (name === shown) return;
  shown = name;
  showView(name);
  views[name].show();
}

function navigate(name) {
  if (window.location.hash !== `#${name}`) window.history.pushState(null, "", `#${name}`);
  route();
  byId("main").focus({ preventScroll: true });
}

function setSession(session) {
  // The API lists no releases, freezes or yanks, so a session remembers its own.
  app.session = session && { freezes: [], yanks: [], releases: [], revisions: [], acceptances: [], ...session };
  app.today = null;
  for (const view of Object.values(views)) view.reset();
}

async function checkHealth() {
  const health = byId("health");
  try {
    await createApi("").health();
    health.textContent = "● Service ready";
  } catch {
    health.textContent = "○ Service unreachable";
  }
}

initTheme(byId("theme-toggle"));
const connectBar = createConnectBar({
  dashboard: views.dashboard,
  session: ctx.session,
  setSession,
  currentView,
  navigate,
  show: () => views[currentView()].show(),
});
window.addEventListener("hashchange", route);
window.addEventListener("popstate", route);
route();
checkHealth();
