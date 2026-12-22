"""One deployment's upgrades as a constraint problem.

Its packages are variables. A value is a release, named by its position among the package's
releases: the running one is "leave as it is", the others are the newer releases that may be
installed. Two packages are linked when such a release of one requires the other. Rule 3 says
that every linked pair goes together, unless both are left as they are.
"""
from __future__ import annotations

from app.domain import UNSHARED_ECOSYSTEM, Deployment

from .model import bits
from .valuation import Catalog


class Site:
    """`choices`: for each package with an open exposure that some value closes, the mask of
    those values and the values themselves, best first."""

    def __init__(self, catalog: Catalog, deployment: Deployment, wait: int, trust: int):
        self.catalog, self.deployment, self.wait = catalog, deployment, wait
        self.trust = trust                  # in a hundred: that the team carries upgrades out
        running = deployment.packages
        self.names = sorted(running)
        index = {key: i for i, key in enumerate(self.names)}
        self.current, self.full, needed = [], [], []
        for key in self.names:
            current = catalog.packages[key].position(running[key])
            later, deps, asking = catalog.newer(key, current)
            needed.append(deps)
            for dep, releases in zip(deps, asking):
                if dep not in index:                        # a plan adds no package
                    later &= ~releases
            mask = 1 << current | later
            self.current.append(current)
            self.full.append(mask)
        self.allow: list[dict] = [{} for _ in self.names]    # allow[u][v][a]: mask of v
        for u, deps in enumerate(needed):
            for dep in deps:
                v = index.get(dep)
                if v is not None and v != u and v not in self.allow[u]:
                    self.allow[u][v], self.allow[v][u] = catalog.pair(self.names[u], dep)
        self.component: list = [None] * len(self.names)      # packages linked to each other
        for i in range(len(self.names)):
            if self.component[i] is None:
                members = self.component[i] = [i]
                for u in members:
                    for v in self.allow[u]:
                        if self.component[v] is None:
                            self.component[v] = members
                            members.append(v)
                members.sort()
        self._support: dict[tuple, int] = {}
        self._values: dict[tuple, int] = {}
        self.choices: dict[int, tuple] = {}
        for i in range(len(self.names)):
            closing = [a for a in self._closers(i) if self.full[i] >> a & 1]
            if closing:
                mask = 0
                for a in closing:
                    mask |= 1 << a
                self.choices[i] = (mask, closing)

    def _closers(self, i: int) -> list:
        """The values of package `i` that close an exposure of its running release, those
        leaving least open first; the same for every deployment that runs it."""
        catalog, key, current = self.catalog, self.names[i], self.current[i]
        found = catalog.closers.get((key, current))
        if found is None:
            covered, residual = catalog.covered(key), catalog.residual(key)
            held = covered[current]
            found = catalog.closers[(key, current)] = sorted(
                (a for a in bits(catalog.newer(key, current)[0]) if held & ~covered[a]),
                key=lambda a: (residual[a], -a))
        return found

    def value(self, i: int, a: int) -> int:
        """The priority of moving package `i` to value `a`."""
        found = self._values.get((i, a))
        if found is None:
            catalog, key, deployment = self.catalog, self.names[i], self.deployment
            closed, cost = catalog.move(key, self.current[i], a)
            worth = -cost
            for advisory in closed:
                exposure = deployment.exposures.get(advisory.advisory_id)
                due = exposure.fix_by if exposure else advisory.fix_by(catalog.day)
                until = deployment.accepted_until(advisory.advisory_id, catalog.day)
                worth += catalog.factor(advisory, due,
                                        0 if until is None else until - catalog.day + 1)
            found = worth * deployment.criticality * self.wait * catalog.damp(key) * self.trust \
                // (catalog.scale * 100)
            self._values[(i, a)] = found
        return found

    def slot(self, i: int, a: int) -> tuple:
        """Upgrades with equal slot keys share one slot."""
        key = self.names[i]
        if key.ecosystem != UNSHARED_ECOSYSTEM:
            return 1, key, a, ""
        return 0, key, a, self.deployment.deployment_id

    # -- search -----------------------------------------------------------------------

    def fits(self, assigned: dict, i: int, a: int) -> bool:
        """Whether `i` may move to value `a` beside `assigned`, nothing else moving."""
        return all(table[a] >> assigned.get(v, self.current[v]) & 1
                   for v, table in self.allow[i].items())

    def holds(self, moved: dict) -> bool:
        """Rule 3 for this deployment's upgrades `moved`."""
        return all(self.fits(moved, u, a) for u, a in moved.items())

    def _propagate(self, domains: list, queue: list) -> bool:
        """Arc consistency from the packages in `queue`; False if some package is left
        without a value, or the plan's search budget is spent."""
        supports, catalog = self._support, self.catalog
        while queue:
            if catalog.work <= 0:
                return False
            catalog.work -= 1
            u = queue.pop()
            here = domains[u]
            row = supports.get((u, here))
            if row is None:                 # what each neighbour of u may then be
                stays = here >> self.current[u] & 1
                row = supports[(u, here)] = []
                held = list(bits(here))
                for v, table in self.allow[u].items():
                    support = 1 << self.current[v] if stays else 0     # both stay as they are
                    for a in held:
                        support |= table[a]
                    row.append((v, support))
            for v, support in row:
                narrowed = domains[v] & support
                if narrowed != domains[v]:
                    if not narrowed:
                        return False
                    domains[v] = narrowed
                    queue.append(v)
        return True

    def solve(self, assigned: dict, seed: int, taken: set, spare: int,
              nodes: int) -> dict | None:
        """Upgrades that move `seed` to close an exposure, may join `assigned` and need at
        most `spare` slots beyond `taken`, as {package: value}, only what is new; only what a
        requirement forces moves. None if none is found within `nodes` search nodes."""
        mask, order = self.choices[seed]
        if self.fits(assigned, seed, order[0]):                  # nothing else has to move
            alone = self.slot(seed, order[0])
            return {seed: order[0]} if alone in taken or spare >= 1 else None
        domains = list(self.full)
        for i, a in assigned.items():
            domains[i] = 1 << a
        domains[seed] &= mask
        if not domains[seed] or not self._propagate(domains, [seed, *assigned]):
            return None
        members = [i for i in self.component[seed] if i not in assigned]
        budget = [nodes]

        def search(domains: list) -> dict | None:
            if budget[0] <= 0:
                return None
            budget[0] -= 1
            need, open_, branch, width = set(), [], None, 0
            for i in members:
                dom = domains[i]
                if dom >> self.current[i] & 1:
                    continue
                if dom & (dom - 1):                 # must move, to one of several releases
                    open_.append(i)
                    size = dom.bit_count()
                    if branch is None or size < width:
                        branch, width = i, size
                else:
                    slot = self.slot(i, dom.bit_length() - 1)
                    if slot not in taken:
                        need.add(slot)
            if len(need) + len(open_) > spare and len(need) + sum(     # too many to fit
                    1 for i in open_
                    if not any(self.slot(i, a) in taken for a in bits(domains[i]))) > spare:
                return None
            if branch is None:
                return {i: domains[i].bit_length() - 1 for i in members
                        if not domains[i] >> self.current[i] & 1}
            if branch == seed:
                values = order
            else:
                residual = self.catalog.residual(self.names[branch])
                values = sorted(bits(domains[branch]), key=lambda a: (
                    self.slot(branch, a) not in taken, residual[a], -a))
            for a in values:
                if domains[branch] >> a & 1:
                    child = list(domains)
                    child[branch] = 1 << a
                    if self._propagate(child, [branch]):
                        found = search(child)
                        if found is not None:
                            return found
            return None

        return search(domains)
