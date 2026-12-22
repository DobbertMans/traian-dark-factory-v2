"""Planner families screened against each other, each called (snapshot, day, slots)."""
from __future__ import annotations

from functools import partial

from app.planner_lib.policy import plan
from app.planner_lib.starting import starting_plan
from app.planner_lib.valuation import Params

# The current-weight greedy: no look ahead, no exploit forecast, no other term.
MYOPIC = Params(horizon=1, gap_percent=0, exploit_percent=0, leftover=0, spread=0)

FAMILIES = {
    "start": lambda: starting_plan,                 # builder-core's §14, the baseline
    "myopic": lambda: partial(plan, params=MYOPIC),  # sets of upgrades, current weight only
    "bundle": lambda: plan,                         # sets of upgrades, look ahead
}
