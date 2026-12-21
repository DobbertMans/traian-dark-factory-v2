"""Planner families screened against each other. Only `best` is what the service runs."""
from __future__ import annotations

from app.planner_lib.policy import (Params, _fill, _Selection, options, plan, upgrades)
from app.planner_lib.starting import starting_plan

# The current-weight greedy: no look ahead, no exploit forecast, no other term.
MYOPIC = Params(horizon=1, gap_percent=0, exploit_percent=0, leftover=0, spread=0)


def unshared(snapshot, day, slots):
    """Stage 1's policy carried over: every upgrade valued and chosen on its own, taking the
    shared slot only when it happens to."""
    selection = _Selection(options(snapshot, day, Params(gap_percent=20, leftover=4, spread=3,
                                                         breadth=0)))
    best = [(max(ways.values(), key=lambda o: (o.priority, o.target)), pair)
            for pair, ways in selection.found.items()]
    for option, pair in sorted(best, key=lambda entry: (-entry[0].priority, entry[1])):
        if option.priority > 0 and (selection.used < slots
                                    or (option.package, option.target) in selection.shared):
            selection.take(pair, option)
            selection.chosen[pair] = option
    if selection.used < slots:
        _fill(selection, slots)
    return upgrades(snapshot, selection.chosen.values())


def family(params: Params = Params()):
    return lambda snapshot, day, slots: plan(snapshot, day, slots, params)


FAMILIES = {
    "start": lambda: starting_plan,             # stage 2 starting policy, the baseline
    "myopic": lambda: family(MYOPIC),           # shared slots, current weight only
    "unshared": lambda: unshared,               # look ahead, sharing not planned for
    "best": lambda: family(),                   # look ahead, shared slots by marginal gain
}
