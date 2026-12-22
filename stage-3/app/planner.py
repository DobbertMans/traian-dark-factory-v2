"""Choosing a day's upgrades (§1 rules 3 and 4, §10, and the plans of stages 2 and 3).

Contract: ``plan_day(state_snapshot, day, slots)`` returns the plan's upgrades. It satisfies
rules 3 and 4, does not modify the snapshot and is a pure function of its arguments.

The policy is in ``planner_lib``. Its search is bounded by counts, so the same snapshot gives
the same plan on any machine that is not far slower than they assume. Should it ever fail,
the starting policy, which also satisfies the rules, answers instead.
"""
from __future__ import annotations

import gc
import logging

from app.domain import FleetSnapshot, Upgrade
from app.planner_lib.policy import plan
from app.planner_lib.starting import starting_plan


def plan_day(state_snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    # A plan allocates enough to set off collections that walk the whole fleet, which holds no
    # garbage: at maximum volume they can take longer than the planning. Put them off until the
    # plan is made.
    collecting = gc.isenabled()
    gc.disable()
    try:
        return plan(state_snapshot, day, slots)
    except Exception:  # a plan by the starting policy is better than no plan
        logging.getLogger(__name__).exception("planner failed on day %s", day)
        return starting_plan(state_snapshot, day, slots)
    finally:
        if collecting:
            gc.enable()
