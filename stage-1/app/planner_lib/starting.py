"""The starting policy of spec §14: the scoring baseline, and the planner's fallback."""
from __future__ import annotations

from .model import EXPLOITED, OVERDUE, covers, fix_days, packages_of


def starting_plan(state: dict, day: int, slots: int) -> list[dict]:
    packages = packages_of(state)
    spans = {advisory_id: (package, found)
             for package in packages.values()
             for advisory_id, _, found in package.advisories}
    exposures = state.get("exposures") or {}
    ranked = []
    for deployment_id, deployment in state["deployments"].items():
        if day % 7 not in deployment["windows"]:
            continue
        for name, running in deployment["packages"].items():
            package = packages.get(name)
            current = package.index.get(running) if package else None
            if current is None:
                continue
            for advisory_id, advisory, _, end in package.held(current):
                if end >= len(package.versions):
                    continue
                exposure = exposures.get((deployment_id, advisory_id))
                due = exposure["fix_by"] if exposure else day + fix_days(advisory["severity"])
                flagged = advisory["exploited_day"]
                weight = (deployment["criticality"] * advisory["severity"]
                          * (EXPLOITED if flagged is not None and flagged <= day else 1)
                          * (OVERDUE if day > due else 1))
                ranked.append((-weight, deployment_id, advisory_id, name, current))
    ranked.sort()
    plan, done = [], set()
    for _, deployment_id, advisory_id, name, current in ranked:
        if len(plan) >= slots:
            break
        if (deployment_id, name) in done:
            continue
        package = packages[name]
        _, found = spans[advisory_id]
        target = next(i for i in range(current + 1, len(package.versions))
                      if not covers(found, i))
        done.add((deployment_id, name))
        plan.append({"deployment_id": deployment_id, "package": name,
                     "version": package.versions[target]})
    return plan
