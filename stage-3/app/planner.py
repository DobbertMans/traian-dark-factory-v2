"""Choosing a day's upgrades (§1 rules 3 and 4, §10, and the plans of stages 2 and 3).

Contract: ``plan_day(state_snapshot, day, slots)`` returns the plan's upgrades. It satisfies
rules 3 and 4, does not modify the snapshot and is a pure function of its arguments.
"""
from __future__ import annotations

from app.domain import FleetSnapshot, Upgrade
from app.planner_lib.starting import starting_plan


def plan_day(state_snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    return starting_plan(state_snapshot, day, slots)
