"""Planner families screened against each other. Only `best` is what the service runs."""
from __future__ import annotations

from app.planner_lib.policy import (Params, complete, options, plan, slot_of, upgrades)
from app.planner_lib.starting import starting_plan

# The current-weight greedy: no look ahead, no exploit forecast, no other term.
MYOPIC = Params(horizon=1, gap_percent=0, exploit_percent=0, leftover=0, spread=0)


def unshared(snapshot, day, slots):
    """Stage 1's policy carried over: every upgrade valued and chosen on its own, sharing a
    slot only when it happens to."""
    found = options(snapshot, day, Params(gap_percent=20, leftover=4, spread=3))
    taken: set = set()
    for option in sorted(found.values(),
                         key=lambda o: (-o.priority, o.deployment, o.package)):
        if option.priority > 0 and len(taken) < slots:
            taken.add(slot_of(option))
    return upgrades(snapshot, complete(found, taken, slots))


def family(params: Params = Params()):
    return lambda snapshot, day, slots: plan(snapshot, day, slots, params)


FAMILIES = {
    "start": lambda: starting_plan,             # stage 2 starting policy, the baseline
    "myopic": lambda: family(MYOPIC),           # shared slots, current weight only
    "unshared": lambda: unshared,               # look ahead, sharing not planned for
    "best": lambda: family(),                   # look ahead, shared slots by marginal gain
}
