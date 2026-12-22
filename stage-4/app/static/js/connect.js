// The token bar: opening the dashboard, refreshing it and other roles' sign-in.
import { createApi, describeError, isAuthError } from "./api.js";

const byId = (id) => document.getElementById(id);
const SENDABLE = /^[\x20-\x7e\x80-\xff]+$/;

export function createConnectBar({ dashboard, session, setSession, currentView, navigate, show }) {
  const input = byId("token");
  const open = byId("open-button");
  const refresh = byId("refresh-button");
  const disconnect = byId("disconnect-button");
  const roleButtons = [...document.querySelectorAll("[data-role]")];
  const errorBox = byId("dashboard-error");
  const status = byId("connect-status");
  let opened = null; // the token "Open dashboard" last used; Refresh keeps it

  const say = (text) => { status.textContent = text; };

  function showError(text) {
    errorBox.textContent = text;
    errorBox.hidden = !text;
    input.setAttribute("aria-invalid", String(Boolean(text)));
  }

  function sync() {
    refresh.disabled = opened === null;
    disconnect.disabled = opened === null && !session();
  }

  async function busy(task) {
    const controls = [open, refresh, disconnect, ...roleButtons];
    controls.forEach((c) => { c.disabled = true; });
    try {
      await task();
    } finally {
      controls.forEach((c) => { c.disabled = false; });
      sync();
    }
  }

  // Not the operations token: show why, and nothing of the fleet.
  function refuse(error) {
    setSession(null);
    say("Not connected.");
    showError(error.status === 403
      ? "This is not the operations token, so the fleet is not shown. Teams and the feed can use the buttons above."
      : describeError(error));
  }

  async function readFleet(token) {
    const api = createApi(token);
    say("Reading the fleet…");
    try {
      const data = await dashboard.read(api);
      const current = session();
      if (!current || current.token !== token || current.role !== "ops") setSession({ api, role: "ops", token });
      dashboard.render(data);
      say("Connected as operations.");
      if (currentView() !== "dashboard") show();
    } catch (error) {
      if (isAuthError(error)) refuse(error);
      else {
        say(session() ? "Still connected." : "Not connected.");
        dashboard.showProblem(error);
        navigate("dashboard");
      }
    }
  }

  function typedToken() {
    const token = input.value.trim();
    if (!token) return { problem: "Enter the operations token, then open the dashboard." };
    if (!SENDABLE.test(token)) return { problem: "That is not a token the service can accept: it has unsupported characters." };
    return { token };
  }

  byId("connect-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const { token, problem } = typedToken();
    showError("");
    if (problem) {
      setSession(null);
      opened = null;
      sync();
      say("Not connected.");
      showError(problem);
      return;
    }
    opened = token;
    navigate("dashboard");
    busy(() => readFleet(token));
  });

  refresh.addEventListener("click", () => {
    showError("");
    busy(() => readFleet(opened));
  });

  for (const button of roleButtons) {
    button.addEventListener("click", () => {
      const { token, problem } = typedToken();
      showError("");
      if (problem) {
        say("Enter your token first.");
        input.focus();
        return;
      }
      const role = button.dataset.role;
      busy(async () => {
        const api = createApi(token);
        opened = null;
        try {
          // The feed can read nothing, so its token is checked when it is first used.
          if (role === "team") await api.exposures({ limit: 1 });
        } catch (error) {
          setSession(null);
          say(describeError(error));
          return;
        }
        setSession({ api, role, token });
        say(role === "team"
          ? "Connected as a team: you see your own deployments."
          : "Feed token entered. It is checked when you publish or yank a release, or revise an advisory.");
        navigate(role === "team" ? "exposures" : "releases");
      });
    });
  }

  disconnect.addEventListener("click", () => {
    input.value = "";
    opened = null;
    setSession(null);
    showError("");
    sync();
    say("Disconnected. Enter the operations token and open the dashboard.");
  });

  return { refuse(error) { refuse(error); sync(); } };
}
