"""Planner families screened against each other. Only `best` is what the service runs."""
from __future__ import annotations

from app.planner_lib.model import open_days
from app.planner_lib.policy import Params, plan
from app.planner_lib.starting import starting_plan


def select_rolling(ordered, day, slots):
    """Rolling week: lay the candidates out over the next seven days, best first, each on its
    earliest free window; one whose days are full may move a weaker item placed today onto a
    later window of that item's own, when that costs less than never placing it."""
    ordered = sorted(ordered, key=lambda c: (-c.value, c.deployment, c.package))
    free = [slots] * 7
    today, moved = [], set()
    movable = [[] for _ in range(7)]

    def later(c):
        mask = open_days(c.windows)
        return [k for k in range(1, 7) if mask[(day + k) % 7]]

    def place_today(c):
        for k in later(c):
            movable[k].append(len(today))
        today.append(c)

    for c in ordered:
        if c.value <= 0:
            break
        if free[0]:
            free[0] -= 1
            place_today(c)
            continue
        spot = next((k for k in later(c) if free[k]), None)
        if spot is not None:
            free[spot] -= 1
            continue
        for k in range(1, 7):
            while free[k] and movable[k] and movable[k][-1] in moved:
                movable[k].pop()
            if free[k] and movable[k] and c.value * 7 > today[movable[k][-1]].value * k:
                moved.add(movable[k].pop())
                free[k] -= 1
                place_today(c)
                break
    return [c for i, c in enumerate(today) if i not in moved]


# The current-weight greedy: no look ahead, no exploit forecast, no other term.
MYOPIC = Params(horizon=1, gap_percent=0, exploit_percent=0, leftover=0, spread=0)
# Look-ahead index before the clean-target and package-spread terms.
INDEX = Params(leftover=0, spread=0)


def family(params: Params = Params(), select=None):
    extra = {"select": select} if select else {}
    return lambda snapshot, day, slots: plan(snapshot, day, slots, params, **extra)


FAMILIES = {
    "start": lambda: starting_plan,                         # spec §14, the scoring baseline
    "myopic": lambda: family(MYOPIC),
    "index": lambda: family(INDEX),
    "rolling": lambda: family(INDEX, select_rolling),
    "best": lambda: family(),
}
