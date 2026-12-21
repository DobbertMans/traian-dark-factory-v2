// Pure presentation of specification rules (§§3, 9, 11) over service data.
const numberFormat = new Intl.NumberFormat("en-US");
export const num = (value) => numberFormat.format(value);
export const day = (value) => (value === null || value === undefined ? "—" : `Day ${value}`);
export const ID_PATTERN = /^[A-Za-z0-9_.:-]{1,64}$/;

function compareVersions(a, b) {
  const left = a.split(".").map(Number);
  const right = b.split(".").map(Number);
  for (let i = 0; i < 3; i += 1) {
    if (left[i] !== right[i]) return left[i] - right[i];
  }
  return 0;
}

export function inRanges(version, ranges) {
  return ranges.some((range) =>
    (range.introduced === null || compareVersions(version, range.introduced) >= 0) &&
    (range.fixed === null || compareVersions(version, range.fixed) < 0));
}

export function describeRange(range) {
  if (range.introduced === null && range.fixed === null) return "Every version";
  if (range.introduced === null) return `Older than ${range.fixed}`;
  if (range.fixed === null) return `${range.introduced} and newer`;
  return `${range.introduced} up to, not including, ${range.fixed}`;
}

export function fixByOffset(severity) {
  if (severity >= 90) return 7;
  if (severity >= 70) return 30;
  if (severity >= 40) return 90;
  return 180;
}

export function weigh(exposure, deployment, advisory, today) {
  const exploited = advisory.exploited_day !== null && advisory.exploited_day <= today ? 10 : 1;
  const late = today > exposure.fix_by ? 5 : 1;
  return {
    criticality: deployment.criticality,
    severity: advisory.severity,
    exploited,
    late,
    total: deployment.criticality * advisory.severity * exploited * late,
  };
}

export function formulaText(w) {
  return `criticality ${w.criticality} × severity ${w.severity} × exploited ${w.exploited} × overdue ${w.late} = ${num(w.total)}`;
}

export function nextWindowDays(windows, from, count = 4) {
  const days = [];
  for (let d = from; d < from + 7 * count && days.length < count; d += 1) {
    if (windows.includes(d % 7)) days.push(d);
  }
  return days;
}

export function statusBadges(exposure, today) {
  const badges = [];
  if (exposure.overdue) badges.push(["danger", "Overdue"]);
  if (exposure.exploited) badges.push(["warn", "Exploited"]);
  if (!badges.length) {
    const left = today === null ? null : exposure.fix_by - today;
    badges.push(["ok", left === null ? "Within fix-by" : left === 0 ? "Due today" : `Due in ${left} d`]);
  }
  return badges;
}
