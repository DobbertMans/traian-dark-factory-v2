"""Which upgrades to take with the day's slots.

A deployment's upgrades must leave requirements holding, so what is chosen is not one upgrade
but a set of upgrades of one deployment that is valid together. Slots are shared across
deployments, so slots are taken a set at a time, the set worth most per slot first.
  1. for each exposed package of each deployment a plan may upgrade today, propose the upgrades
     that close it: the release leaving least open, and whatever that forces to move with it;
  2. take slots by what all proposals they pay for are worth together;
  3. other deployments join the shared slots taken, where that leaves no more open;
  4. if slots are left, `starting.walk` adds what still closes an exposure, which gives rule 4
     by the same exact search the starting policy uses.

A release's worth is the weight (§11) it is expected to take off over the next `horizon` days,
less what it would still leave open. Every loop is bounded by the snapshot (§2) and by counts
in `Params`; the clock only guards a machine far slower than the counts assume.
"""
from __future__ import annotations

import time
from bisect import bisect_left

from app.domain import FleetSnapshot, Upgrade

from .model import bits
from .site import Site
from .starting import walk
from .valuation import FAR, Catalog, Params

BATCH = 32      # with this many times more slots left than a set needs, don't re-rank yet


def sites_of(catalog: Catalog) -> dict[str, Site]:
    """The deployments a plan may upgrade today to close something."""
    sites, day = {}, catalog.day
    for deployment_id in sorted(catalog.snapshot.deployments):
        deployment = catalog.snapshot.deployments[deployment_id]
        if deployment.exposures and deployment.can_upgrade_on(day):
            wait = catalog.steps[next(
                (k for k in range(1, FAR) if deployment.can_upgrade_on(day + k)), FAR)]
            site = Site(catalog, deployment, wait)
            if site.choices:
                sites[deployment_id] = site
    return sites


def propose(site: Site, assigned: dict, taken: set, spare: int, seed: int) -> tuple | None:
    """(slots, worth, upgrades) of the way to close what `seed` leaves open, if worth taking."""
    extra = site.solve(assigned, seed, taken, spare, site.catalog.params.nodes)
    if extra is None:
        return None
    worth = sum(site.value(i, a) for i, a in extra.items())
    if worth <= 0:
        return None
    return {site.slot(i, a) for i, a in extra.items()}, worth, extra


def settle(site: Site, assigned: dict, proposals: dict, taken: set, spare: int) -> None:
    """Apply every proposal that needs no further slot, best first."""
    while True:
        free = [(worth, -len(extra), -seed, extra)
                for seed, (slots, worth, extra) in proposals.items() if slots <= taken]
        if not free:
            return
        extra = max(free, key=lambda entry: entry[:3])[3]
        assigned.update(extra)
        near = {v for i in extra for v in site.allow[i]}
        for seed in site.choices:
            if seed in assigned:
                proposals.pop(seed, None)
                continue
            found = proposals.get(seed)
            if found is None:
                if seed not in near:
                    continue
            elif len(found[2]) == 1:
                (i, a), = found[2].items()
                if site.fits(assigned, i, a):
                    continue
            found = propose(site, assigned, taken, spare, seed)
            if found is None:
                proposals.pop(seed, None)
            else:
                proposals[seed] = found


def urgency(site: Site) -> int:
    """How much is open on a deployment: who is proposed for first, should work run short."""
    general = site.catalog.general
    return site.deployment.criticality * sum(general.get(a, 0) for a in site.deployment.exposures)


def needs_of(proposals: dict, taken: set) -> dict:
    """{slots still needed: most worth} of one deployment's proposals."""
    needs: dict = {}
    for wanted, worth, _ in proposals.values():
        need = frozenset(wanted - taken)
        if need and worth > needs.get(need, 0):
            needs[need] = worth
    return needs


def best_slots(needs: dict, spare: int, exponent: float) -> set | None:
    """The slots worth taking next: those whose proposals are worth most per slot."""
    offers: dict = {}                       # slot set -> {deployment: worth}
    for d, found in needs.items():
        for need, worth in found.items():
            if len(need) <= spare:
                offers.setdefault(need, {})[d] = worth
    if not offers:
        return None
    totals = {}
    for need, by in offers.items():
        gain = dict(by)
        if len(need) > 1:                   # what a part of the set pays for comes with it
            members = sorted(need)
            for chosen in range(1, (1 << len(members)) - 1):
                part = frozenset(members[i] for i in bits(chosen))
                for d, worth in offers.get(part, {}).items():
                    if worth > gain.get(d, 0):
                        gain[d] = worth
        totals[need] = sum(gain.values()) / len(need) ** exponent
    ranked = sorted(totals, key=lambda need: (-totals[need], len(need), sorted(need)))
    picked = set(ranked[0])
    for need in ranked[1:]:                 # many slots left: take several sets at a time
        if len(picked | need) > spare // BATCH:
            break
        picked |= need
    return picked


def used(sites: dict, assigned: dict) -> set:
    return {sites[d].slot(i, a) for d, moved in assigned.items() for i, a in moved.items()}


def choose(sites: dict[str, Site], slots: int, started: float) -> tuple[set, dict]:
    """The slots taken and, for each deployment, its upgrades as {package: value}. `started` is
    when the plan was begun, by `time.perf_counter`."""
    taken: set = set()
    assigned: dict = {d: {} for d in sites}
    proposals: dict = {d: {} for d in sites}
    if not sites:
        return taken, assigned
    catalog = next(iter(sites.values())).catalog
    deadline = started + catalog.params.seconds
    for d, site in sorted(sites.items(), key=lambda row: (-urgency(row[1]), row[0])):
        if time.perf_counter() > deadline:
            catalog.work = 0            # from here on only upgrades that move nothing else
        for seed in site.choices:
            found = propose(site, assigned[d], taken, slots, seed)
            if found is not None:
                proposals[d][seed] = found
        settle(site, assigned[d], proposals[d], taken, slots)
    needs = {d: needs_of(found, taken) for d, found in proposals.items()}
    while len(taken) < slots:
        picked = best_slots(needs, slots - len(taken), catalog.params.exponent)
        if picked is None:
            break
        taken |= picked
        spare = slots - len(taken)
        touched = [d for d, found in proposals.items()
                   if any(wanted & picked for wanted, _, _ in found.values())]
        for d in touched:
            settle(sites[d], assigned[d], proposals[d], taken, spare)
        # A set can be picked whose slots not every deployment ends up using: count only what
        # is used, or the rest of the day would be planned around slots nothing fills.
        taken = used(sites, assigned)
        for d in touched:
            needs[d] = needs_of(proposals[d], taken)
    return taken, assigned


def ride(sites: dict, taken: set, assigned: dict) -> None:
    """Upgrades that cost nothing: another deployment joins a shared slot already taken, moving
    to a release that leaves no more open than the one it runs."""
    released: dict = {}                     # package -> positions that have a slot
    for shared, key, position, _ in taken:
        if shared:
            released.setdefault(key, []).append(position)
    for d, site in sites.items():
        moved, catalog = assigned[d], site.catalog
        for i, key in enumerate(site.names):
            if i in moved or key not in released:
                continue
            residual = catalog.residual(key)
            current = catalog.packages[key].position(site.versions[i][0])
            positions, best = site.positions[i], None
            for position in released[key]:
                a = bisect_left(positions, position, 1)
                if a < len(positions) and positions[a] == position and site.full[i] >> a & 1 \
                        and residual[position] <= residual[current] \
                        and site.fits(moved, i, a):
                    rank = (residual[position], -a)
                    if best is None or rank < best[0]:
                        best = rank, a
            if best:
                moved[i] = best[1]


def plan(snapshot: FleetSnapshot, day: int, slots: int,
         params: Params = Params()) -> list[Upgrade]:
    if slots <= 0:
        return []
    started = time.perf_counter()
    sites = sites_of(Catalog(snapshot, day, params))
    taken, assigned = choose(sites, slots, started)
    ride(sites, taken, assigned)
    chosen = {}
    for d, moved in assigned.items():
        if not moved:
            continue
        site = sites[d]
        if not site.holds(moved):
            raise AssertionError(f"a requirement would break on {d}")
        chosen[d] = {site.names[i]: site.versions[i][a] for i, a in sorted(moved.items())}
    if len(taken) < slots:
        upgrades = walk(snapshot, day, slots, chosen)
    else:
        upgrades = [Upgrade(d, package, version)
                    for d, moves in chosen.items() for package, version in moves.items()]
    # Name each release as it was released, in a fixed order.
    return sorted(upgrades, key=lambda u: (u.deployment_id, u.package))
