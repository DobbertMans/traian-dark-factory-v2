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
Stage 4: an exposure weighs nothing while its risk is accepted, and the upgrades of a team
whose plans seem not to be carried out are worth less.

A release's worth is the weight (§11) it is expected to take off over the next `horizon` days,
less what it would still leave open. Every loop is bounded by the snapshot (§2) and by counts
in `Params`; the clock only guards a machine far slower than the counts assume.
"""
from __future__ import annotations

import time

from app.domain import FleetSnapshot, Upgrade

from .model import bits
from .site import Site
from .starting import walk
from .valuation import FAR, Catalog, Params

MANY = 64       # from this many slots left, take several sets before ranking again:
BATCH = 8       # as many as an eighth of the slots left holds


def stalled(snapshot: FleetSnapshot, day: int, params: Params) -> set:
    """The teams that seem not to be carrying out their plans (see `Params`). A scan that shows
    an upgrade arrives the next day or late, and no scan says that one was left undone."""
    teams: dict = {}                        # team -> whether its plans show any more
    for past in range(day - 1, day - 1 - params.memory, -1):
        plan_then = snapshot.plans.get(past)
        if plan_then is None:
            continue
        shows: dict = {}                    # deployment id -> whether anything of it shows
        for upgrade in plan_then.upgrades:
            deployment = snapshot.deployments.get(upgrade.deployment_id)
            if deployment is not None:
                running = deployment.packages.get(upgrade.package)
                shows[upgrade.deployment_id] = shows.get(upgrade.deployment_id, False) or \
                    running is None or running >= upgrade.version
        seen: dict = {}
        for deployment_id, any_ in shows.items():
            team = snapshot.deployments[deployment_id].team_id
            done, planned = seen.get(team, (0, 0))
            seen[team] = done + any_, planned + 1
        for team, (done, planned) in seen.items():
            if planned >= params.least:     # the latest plan with enough to tell decides
                teams.setdefault(team, 100 * done < params.carried_percent * planned)
    return {team for team, stall in teams.items() if stall}


def sites_of(catalog: Catalog) -> dict[str, Site]:
    """The deployments a plan may upgrade today to close something."""
    sites, day, params = {}, catalog.day, catalog.params
    doubted = stalled(catalog.snapshot, day, params)
    for deployment_id in sorted(catalog.snapshot.deployments):
        deployment = catalog.snapshot.deployments[deployment_id]
        if deployment.exposures and deployment.can_upgrade_on(day):
            wait = catalog.steps[next(
                (k for k in range(1, FAR) if deployment.can_upgrade_on(day + k)), FAR)]
            trust = params.trust_percent if deployment.team_id in doubted else 100
            site = Site(catalog, deployment, wait, trust)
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


def settle(site: Site, assigned: dict, proposals: dict, taken: set, spare: int) -> set:
    """Apply every proposal that needs no further slot, best first; the slots they use."""
    applied: set = set()
    while True:
        free = [(worth, -len(extra), -seed, extra, slots)
                for seed, (slots, worth, extra) in proposals.items() if slots <= taken]
        if not free:
            return applied
        _, _, _, extra, slots = max(free, key=lambda entry: entry[:3])
        applied |= slots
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


def best_slots(needs: dict, spare: int, exponent: float, ordered: dict,
               limit: int) -> set | None:
    """The slots worth taking next: those whose proposals are worth most per slot, and with them
    the next best for as long as they hold no more than `limit` slots together."""
    offers: dict = {}                       # slot set -> {deployment: worth}
    for d, found in needs.items():
        for need, worth in found.items():
            if len(need) <= spare:
                offers.setdefault(need, {})[d] = worth
    if not offers:
        return None
    # What a part of a set pays for comes with it. Each offer is filed under one of its slots,
    # the one in fewest offers, so a set finds its parts among the offers filed under its own
    # slots: a chain needs 30 slots at once, far too many to list the parts of.
    count: dict = {}
    for need in offers:
        for slot in need:
            count[slot] = count.get(slot, 0) + 1
    filed: dict = {}
    for need, by in offers.items():
        filed.setdefault(min(need, key=count.__getitem__), []).append((need, by))
    totals = {}
    for need, by in offers.items():
        gain = by
        if len(need) > 1:
            for slot in need:
                for part, others in filed.get(slot, ()):
                    if part < need:
                        if gain is by:
                            gain = dict(by)
                        for d, worth in others.items():
                            if worth > gain.get(d, 0):
                                gain[d] = worth
        totals[need] = sum(gain.values()) / len(need) ** exponent

    def rank(need):                         # `ordered` keeps each set's sorted form
        slots = ordered.get(need)
        if slots is None:
            slots = ordered[need] = sorted(need)
        return -totals[need], len(need), slots

    best = min(totals, key=rank)
    picked = set(best)
    if limit > len(picked):
        for need in sorted(totals, key=rank)[1:]:
            if len(picked | need) > limit:
                break
            picked |= need
    return picked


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
    ordered: dict = {}
    while len(taken) < slots:
        free = slots - len(taken)
        limit = free // BATCH if free >= MANY else 0
        if time.perf_counter() > deadline:
            limit = free                    # late: take all that fits at once
        picked = best_slots(needs, free, catalog.params.exponent, ordered, limit)
        if picked is None:
            break
        offered = taken | picked
        spare = slots - len(offered)
        touched = [d for d, found in proposals.items()
                   if any(wanted & picked for wanted, _, _ in found.values())]
        # A set can be picked whose slots not every deployment ends up using: count only what
        # is used, or the rest of the day would be planned around slots nothing fills.
        for d in touched:
            taken |= settle(sites[d], assigned[d], proposals[d], offered, spare)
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
            residual, current = catalog.residual(key), site.current[i]
            joins = [(residual[a], -a) for a in released[key]
                     if a > current and site.full[i] >> a & 1 and residual[a] <= residual[current]
                     and site.fits(moved, i, a)]
            if joins:
                moved[i] = -min(joins)[1]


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
        chosen[d] = {site.names[i]: site.catalog.packages[site.names[i]].versions[a]
                     for i, a in sorted(moved.items())}
    if len(taken) < slots:
        upgrades = walk(snapshot, day, slots, chosen, brief=True)
    else:
        upgrades = [Upgrade(d, package, version)
                    for d, moves in chosen.items() for package, version in moves.items()]
    # Name each release as it was released, in a fixed order.
    return sorted(upgrades, key=lambda u: (u.deployment_id, u.package))
