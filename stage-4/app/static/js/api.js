// Client for the service's HTTP API (specification §§4-10).
export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const ADVICE = {
  unauthenticated: "The token was not accepted. Check it and connect again.",
  forbidden: "This token is not allowed to make that call.",
  not_found: "Nothing was found with that id. Check the spelling; a team only sees its own deployments.",
  stale_time: "The day is earlier than the latest day the service has accepted. Use the current day or later.",
  already_planned: "That day already has a plan. Choose another day.",
  idempotency_key_reuse: "This request clashed with an earlier one. Submit it again.",
  validation_failed: "The service rejected the input. Check the values and try again.",
  unknown_release: "That version has not been released. Check the ecosystem, package and version.",
  already_released: "That package and version are already released.",
  not_exposed: "The deployment has no open exposure to that advisory, so there is nothing to accept.",
  withdrawn: "That advisory has been withdrawn and takes no further changes.",
  already_exploited: "That advisory is already flagged as exploited.",
  before_publication: "“Since” cannot be earlier than the day the advisory was published.",
  already_yanked: "That release is already yanked, so no plan will upgrade to it.",
};

export function describeError(error) {
  if (!(error instanceof ApiError)) return "The console hit an unexpected error. Reload the page and try again.";
  if (error.status === 0) return "Could not reach the service. Check that it is running, then try again.";
  const advice = ADVICE[error.code] || "Try again in a moment.";
  return `${advice} (${error.status} ${error.code}: ${error.message})`;
}

// A key for one intended change (§12). getRandomValues, unlike randomUUID,
// also works when the console is served over plain HTTP from another host.
export function newRequestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return `ui-${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
}

// True when the outcome is unknown, so a repeat must reuse the same key.
export const isUnconfirmed = (error) => error instanceof ApiError && (error.status === 0 || error.status >= 500);

// Follows the `after` cursor (§9) through every page, handing each to `onPage`.
// The page cap only guards against a cursor that never ends.
export async function eachExposurePage(api, { deploymentId, ecosystem, asOf, known } = {}, onPage, maxPages = 400) {
  let after = null;
  for (let page = 0; page < maxPages; page += 1) {
    const result = await api.exposures({ deploymentId, ecosystem, asOf, known, limit: 500, after });
    const last = result.exposures[result.exposures.length - 1];
    const more = result.has_more && Boolean(last);
    if (onPage(result.exposures) === false) return false;
    if (!more) return true;
    after = `${last.deployment_id}/${last.advisory_id}`;
  }
  return false;
}

export async function allExposures(api, filter) {
  const all = [];
  const complete = await eachExposurePage(api, filter, (rows) => { all.push(...rows); });
  return { all, complete };
}

export const isAuthError = (error) => error instanceof ApiError && (error.status === 401 || error.status === 403);

// `?as_of=` reads the past (stage 3); day 0 is a valid value.
const isDay = (asOf) => asOf !== undefined && asOf !== null;
// `known` (stage 4) is only valid together with `as_of`.
const past = (asOf, known) => (isDay(asOf) ? `?as_of=${asOf}${isDay(known) ? `&known=${known}` : ""}` : "");

export function createApi(token) {
  async function request(path, { method = "GET", body, headers = {} } = {}) {
    const init = { method, headers: { ...headers }, cache: "no-store" };
    if (token) init.headers.Authorization = `Bearer ${token}`;
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch {
      throw new ApiError(0, "network", "request failed");
    }
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      const error = (payload && payload.error) || {};
      throw new ApiError(response.status, error.code || "error", error.message || response.statusText);
    }
    return payload;
  }

  return {
    health: () => request("/health"),
    summary: ({ asOf, known } = {}) => request(`/summary${past(asOf, known)}`),
    exposures: ({ deploymentId, ecosystem, asOf, known, limit, after } = {}) => {
      const query = new URLSearchParams();
      if (deploymentId) query.set("deployment_id", deploymentId);
      if (ecosystem) query.set("ecosystem", ecosystem);
      if (limit) query.set("limit", String(limit));
      if (after) query.set("after", after);
      if (isDay(asOf)) query.set("as_of", String(asOf));
      if (isDay(known)) query.set("known", String(known));
      const suffix = query.toString();
      return request(`/exposures${suffix ? `?${suffix}` : ""}`);
    },
    deployment: (id, { asOf } = {}) => request(`/deployments/${encodeURIComponent(id)}${past(asOf)}`).then((r) => r.deployment),
    advisory: (id) => request(`/advisories/${encodeURIComponent(id)}`).then((r) => r.advisory),
    accept: (body, key) =>
      request("/acceptances", { method: "POST", body, headers: { "Idempotency-Key": key } }).then((r) => r.acceptance),
    freeze: (body, key) =>
      request("/freezes", { method: "POST", body, headers: { "Idempotency-Key": key } }).then((r) => r.freeze),
    revise: (id, kind, body, key) => {
      const path = { amend: "amendments", withdraw: "withdrawal", exploited: "exploited" }[kind];
      return request(`/advisories/${encodeURIComponent(id)}/${path}`, { method: "POST", body, headers: { "Idempotency-Key": key } })
        .then((r) => r.advisory);
    },
    publish: (body, key) =>
      request("/releases", { method: "POST", body, headers: { "Idempotency-Key": key } }).then((r) => r.release),
    yank: (body, key) =>
      request("/yanks", { method: "POST", body, headers: { "Idempotency-Key": key } }).then((r) => r.yank),
    createPlan: (day, slots, key) =>
      request("/plans", { method: "POST", body: { day, slots }, headers: { "Idempotency-Key": key } }).then((r) => r.plan),
  };
}
