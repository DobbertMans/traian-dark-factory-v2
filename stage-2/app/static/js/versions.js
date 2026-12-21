// Version order of each ecosystem (stage-2 specification, "Versions").
export const ECOSYSTEMS = ["plain", "wren", "heron", "crane"];

const sign = (n) => (n > 0 ? 1 : n < 0 ? -1 : 0);
const text = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

function numbers(a, b) {
  const length = Math.max(a.length, b.length);
  for (let i = 0; i < length; i += 1) {
    const diff = (a[i] || 0) - (b[i] || 0);
    if (diff) return sign(diff);
  }
  return 0;
}

function parseWren(version) {
  const [main] = version.split("+");
  const dash = main.indexOf("-");
  const core = (dash < 0 ? main : main.slice(0, dash)).split(".").map(Number);
  return { core, pre: dash < 0 ? null : main.slice(dash + 1).split(".") };
}

function compareWren(a, b) {
  const x = parseWren(a);
  const y = parseWren(b);
  const core = numbers(x.core, y.core);
  if (core) return core;
  if (!x.pre || !y.pre) return (x.pre ? -1 : 0) + (y.pre ? 1 : 0);
  for (let i = 0; i < Math.min(x.pre.length, y.pre.length); i += 1) {
    const [p, q] = [x.pre[i], y.pre[i]];
    if (p === q) continue;
    const [pn, qn] = [/^\d+$/.test(p), /^\d+$/.test(q)];
    if (pn && qn) return sign(Number(p) - Number(q));
    // In this ecosystem a numeric identifier is newer than an alphanumeric one.
    if (pn !== qn) return pn ? 1 : -1;
    return text(p, q);
  }
  return sign(x.pre.length - y.pre.length);
}

const HERON = /^(?:(\d+)!)?(\d+(?:\.\d+){0,4})(?:(a|b|rc)(\d+)|\.(post|dev)(\d+))?$/;
const HERON_RANK = { dev: 0, a: 1, b: 2, rc: 3, none: 4, post: 5 };

function parseHeron(version) {
  const match = HERON.exec(version) || [];
  return {
    epoch: Number(match[1] || 0),
    release: (match[2] || "0").split(".").map(Number),
    rank: HERON_RANK[match[3] || match[5] || "none"],
    number: Number(match[4] || match[6] || 0),
  };
}

function compareHeron(a, b) {
  const x = parseHeron(a);
  const y = parseHeron(b);
  return sign(x.epoch - y.epoch) || numbers(x.release, y.release) ||
    sign(x.rank - y.rank) || sign(x.number - y.number);
}

// "~" sorts before the end of a run, then letters, then ".", then "+".
function craneOrder(char) {
  if (char === undefined) return 0;
  if (char === "~") return -1;
  if (char === ".") return 1000;
  if (char === "+") return 1001;
  return char.charCodeAt(0);
}

function compareCranePart(a, b) {
  const split = (part) => part.match(/\D*\d*/g).filter(Boolean).map((run) => /^(\D*)(\d*)$/.exec(run));
  const x = split(a);
  const y = split(b);
  for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
    const [p, q] = [x[i] || ["", "", ""], y[i] || ["", "", ""]];
    for (let c = 0; c < Math.max(p[1].length, q[1].length); c += 1) {
      const diff = craneOrder(p[1][c]) - craneOrder(q[1][c]);
      if (diff) return sign(diff);
    }
    const digits = sign(Number(p[2] || 0) - Number(q[2] || 0));
    if (digits) return digits;
  }
  return 0;
}

function parseCrane(version) {
  const colon = version.indexOf(":");
  const rest = version.slice(colon + 1);
  const dash = rest.indexOf("-");
  return {
    epoch: colon < 0 ? 0 : Number(version.slice(0, colon)),
    upstream: dash < 0 ? rest : rest.slice(0, dash),
    revision: dash < 0 ? "0" : rest.slice(dash + 1),
  };
}

function compareCrane(a, b) {
  const x = parseCrane(a);
  const y = parseCrane(b);
  return sign(x.epoch - y.epoch) || compareCranePart(x.upstream, y.upstream) ||
    compareCranePart(x.revision, y.revision);
}

const COMPARATORS = {
  plain: (a, b) => numbers(a.split(".").map(Number), b.split(".").map(Number)),
  wren: compareWren,
  heron: compareHeron,
  crane: compareCrane,
};

export function compareVersions(ecosystem, a, b) {
  return (COMPARATORS[ecosystem] || COMPARATORS.plain)(a, b);
}

// Slots a plan uses: plain upgrades one each; other ecosystems share one slot
// per package and version (the same version, however it is written).
export function slotsUsed(upgrades) {
  const shared = [];
  let used = 0;
  for (const u of upgrades) {
    const ecosystem = u.ecosystem || "plain";
    if (ecosystem !== "plain" && shared.some((s) => s.ecosystem === ecosystem &&
      s.package === u.package && compareVersions(ecosystem, s.version, u.version) === 0)) continue;
    if (ecosystem !== "plain") shared.push({ ecosystem, package: u.package, version: u.version });
    used += 1;
  }
  return used;
}
