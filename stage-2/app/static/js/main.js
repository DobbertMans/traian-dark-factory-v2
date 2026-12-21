// Wiring: session, navigation and view lifecycle.
import { createApi, describeError } from "./api.js";
import { whileBusy } from "./dom.js";
import { initTheme } from "./theme.js";
import { createAdvisoriesView } from "./views/advisories.js";
import { createDeploymentsView } from "./views/deployments.js";
import { createExposuresView } from "./views/exposures.js";
import { createOverviewView } from "./views/overview.js";
import { createPlansView } from "./views/plans.js";
import { createReleasesView } from "./views/releases.js";

const CONNECTED = {
  ops: "Connected as operations.",
  team: "Connected as a team: you see your own deployments.",
  feed: "Feed token entered. It is checked when you yank a release.",
};
const byId = (id) => document.getElementById(id);
const app = { session: null, today: null };

const ctx = {
  session: () => app.session,
  today: () => app.today,
  setToday: (value) => { app.today = value; },
  openDeployment: (id) => { navigate("deployments"); views.deployments.open(id); },
  openAdvisory: (id) => { navigate("advisories"); views.advisories.open(id); },
};

const factories = {
  overview: createOverviewView,
  exposures: createExposuresView,
  deployments: createDeploymentsView,
  advisories: createAdvisoriesView,
  plans: createPlansView,
  releases: createReleasesView,
};
const views = Object.fromEntries(Object.entries(factories).map(([name, create]) =>
  [name, create(byId(`view-${name}`).querySelector("[data-root]"), ctx)]));

function currentView() {
  const name = window.location.hash.slice(1);
  return Object.hasOwn(views, name) ? name : "overview";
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

function setStatus(text, state = "") {
  const status = byId("connect-status");
  status.textContent = text;
  status.dataset.state = state;
}

function setSession(session) {
  app.session = session;
  app.today = null;
  byId("disconnect-button").disabled = !session;
  for (const view of Object.values(views)) view.reset();
}

async function connect(event) {
  event.preventDefault();
  const tokenInput = byId("token");
  const token = tokenInput.value.trim();
  const role = byId("role").value;
  if (!token) {
    tokenInput.setAttribute("aria-invalid", "true");
    setStatus("Enter a token to connect.", "error");
    return;
  }
  // Header values must be printable ASCII; anything else cannot be a token we can send.
  if (!/^[\x21-\x7e]+$/.test(token)) {
    tokenInput.setAttribute("aria-invalid", "true");
    setStatus("The token contains spaces or characters that cannot be sent.", "error");
    return;
  }
  tokenInput.removeAttribute("aria-invalid");
  await whileBusy(byId("connect-button"), async () => {
    setStatus("Connecting…");
    const api = createApi(token);
    try {
      // The cheapest call each role is allowed to make, to verify the token.
      // The feed can read nothing, so its token is checked when it is first used.
      if (role === "ops") await api.summary();
      else if (role === "team") await api.exposures({ limit: 1 });
    } catch (error) {
      setSession(null);
      setStatus(describeError(error), "error");
      return;
    }
    setSession({ api, role });
    setStatus(CONNECTED[role]);
    if (role !== "ops" && currentView() === "overview") navigate(role === "team" ? "exposures" : "releases");
    else views[currentView()].show();
  });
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
byId("connect-form").addEventListener("submit", connect);
byId("disconnect-button").addEventListener("click", () => {
  byId("token").value = "";
  setSession(null);
  setStatus("Disconnected. Enter a token to load live data.");
});
window.addEventListener("hashchange", route);
window.addEventListener("popstate", route);
route();
checkHealth();
