"""Planner families screened against each other, each called (snapshot, day, slots, requires)."""
from __future__ import annotations

from functools import partial

import proto
from app.planner_lib.policy import Params

# The current-weight greedy: no look ahead, no exploit forecast, no other term.
MYOPIC = Params(horizon=1, gap_percent=0, exploit_percent=0, leftover=0, spread=0)

FAMILIES = {
    "start": proto.starting,
    "myopic": partial(proto.plan, params=MYOPIC),
    # Proposes several solutions per exposed package instead of the preferred one.
    "many": partial(proto.plan, how=proto.Bundling(per_seed=8)),
    "bundle": proto.plan,
}
