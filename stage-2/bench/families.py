"""Planner families screened against each other."""
from __future__ import annotations

import proto
from proto import Params

FAMILIES = {
    "start": None,                                    # stage 2 starting policy, the baseline
    # Stage 1's winner as it was: every upgrade valued alone, sharing ignored.
    "unshared": Params(share=0, riders=0, gap_percent=20, leftover=4, spread=3),
    # Current-weight greedy over shared upgrades.
    "myopic": Params(horizon=1, gap_percent=0, exploit_percent=0, leftover=0, spread=0),
    # Look-ahead value, shared upgrades chosen by marginal gain.
    "shared": Params(),
    # The same, holding back a shared upgrade that would reach more on a later day.
    "patient": Params(patience=50),
}


def family(params):
    if params is None:
        return proto.starting_plan
    return lambda problem, day, slots: proto.plan(problem, day, slots, params)
