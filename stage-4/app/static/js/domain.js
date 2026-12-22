// Pure presentation of specification rules (§§3, 9, 11) over service data.
import { compareVersions } from "./versions.js";

const numberFormat = new Intl.NumberFormat("en-US");
export const num = (value) => numberFormat.format(value);
export const day = (value) => (value === null || value === undefined ? "—" : `Day ${value}`);
export const ID_PATTERN = /^[A-Za-z0-9_.:-]{1,64}$/;

export function inRanges(ecosystem, version, ranges) {
  return ranges.some((range) =>
    (range.introduced === null || compareVersions(ecosystem, version, range.introduced) >= 0) &&
    (range.fixed === null || compareVersions(ecosystem, version, range.fixed) < 0));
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
  const acceptedUntil = exposure.accepted_until ?? null;
  return {
    acceptedUntil,
    criticality: deployment.criticality,
    severity: advisory.severity,
    exploited,
    late,
    total: acceptedUntil === null ? deployment.criticality * advisory.severity * exploited * late : 0,
  };
}

export function formulaText(w) {
  if (w.acceptedUntil !== null) return `0, because the risk is accepted until day ${w.acceptedUntil}`;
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
  const accepted = exposure.accepted_until ?? null;
  if (accepted !== null) badges.push(["eco", `Accepted to day ${accepted}`]);
  if (!badges.length) {
    const left = today === null ? null : exposure.fix_by - today;
    badges.push(["ok", left === null ? "Within fix-by" : left === 0 ? "Due today" : `Due in ${left} d`]);
  }
  return badges;
}
