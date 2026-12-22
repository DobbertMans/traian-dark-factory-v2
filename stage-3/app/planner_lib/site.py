"""One deployment's upgrades as a constraint problem.

Its packages are variables whose value 0 is "leave as it is" and whose other values are the
newer releases that may be installed; two packages are linked when a release of one requires
the other. Rule 3 says that every linked pair goes together.
"""
from __future__ import annotations

from app.domain import UNSHARED_ECOSYSTEM, Deployment

from .model import bits
from .valuation import Catalog


class Site:
    """`choices`: for each package with an open exposure that some value closes, the mask of
    those values and the values themselves, best first."""

    def __init__(self, catalog: Catalog, deployment: Deployment, wait: int):
        self.catalog, self.deployment, self.wait = catalog, deployment, wait
        running = deployment.packages
        self.names = sorted(running)
        index = {key: i for i, key in enumerate(self.names)}
        self.versions, self.positions, self.full, needed = [], [], [], []
        for key in self.names:
            versions, positions, wanted, deps, _ = catalog.domain(key, running[key])
            self.versions.append(versions)
            self.positions.append(positions)
            needed.append(deps)
            mask = 1
            for a in range(1, len(versions)):
                if all(dep in index for dep in wanted[a]):   # a plan adds no package
                    mask |= 1 << a
            self.full.append(mask)
        self.allow: list[dict] = [{} for _ in self.names]    # allow[u][v][a]: mask of v
        for u, deps in enumerate(needed):
            for dep in deps:
                v = index.get(dep)
                if v is not None and v != u and v not in self.allow[u]:
                    self.allow[u][v], self.allow[v][u] = catalog.pair(
                        self.names[u], self.versions[u][0], dep, self.versions[v][0])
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
        catalog, key, current = self.catalog, self.names[i], self.versions[i][0]
        found = catalog.closers.get((key, current.key))
        if found is None:
            found = catalog.closers[(key, current.key)] = []
            package = catalog.packages.get(key)
            position = None if package is None else package.position(current)
            if position is not None and catalog.covered(key)[position]:
                held, covered = catalog.covered(key)[position], catalog.covered(key)
                residual, positions = catalog.residual(key), self.positions[i]
                found.extend(a for a in range(1, len(self.versions[i]))
                             if held & ~covered[positions[a]])
                found.sort(key=lambda a: (residual[positions[a]], -a))
        return found

    def value(self, i: int, a: int) -> int:
        """The priority of moving package `i` to value `a`."""
        found = self._values.get((i, a))
        if found is None:
            catalog, key, deployment = self.catalog, self.names[i], self.deployment
            current = catalog.packages[key].position(self.versions[i][0])
            closed, cost = catalog.move(key, current, self.positions[i][a])
            worth = -cost
            for advisory in closed:
                exposure = deployment.exposures.get(advisory.advisory_id)
                due = exposure.fix_by if exposure else advisory.fix_by(catalog.day)
                worth += catalog.factor(advisory, due)
            found = worth * deployment.criticality * self.wait * catalog.damp(key) \
                // catalog.scale
            self._values[(i, a)] = found
        return found

    def slot(self, i: int, a: int) -> tuple:
        """Upgrades with equal slot keys share one slot."""
        key = self.names[i]
        if key.ecosystem != UNSHARED_ECOSYSTEM:
            return 1, key, self.positions[i][a], ""
        return 0, key, self.positions[i][a], self.deployment.deployment_id

    # -- search -----------------------------------------------------------------------

    def fits(self, assigned: dict, i: int, a: int) -> bool:
        """Whether `i` may move to value `a` beside `assigned`, nothing else moving."""
        return all(table[a] >> assigned.get(v, 0) & 1 for v, table in self.allow[i].items())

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
            for v, table in self.allow[u].items():
                support = supports.get((u, v, here))
                if support is None:
                    support = 0
                    for a in bits(here):
                        support |= table[a]
                    supports[(u, v, here)] = support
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
        members = self.component[seed]
        budget = [nodes]

        def search(domains: list) -> dict | None:
            if budget[0] <= 0:
                return None
            budget[0] -= 1
            need, branch, width = set(), None, 0
            for i in members:
                dom = domains[i]
                if dom & 1 or i in assigned:
                    continue
                if dom & (dom - 1):                 # must move, to one of several releases
                    size = dom.bit_count()
                    if branch is None or size < width:
                        branch, width = i, size
                else:
                    slot = self.slot(i, dom.bit_length() - 1)
                    if slot not in taken:
                        need.add(slot)
            if len(need) > spare:
                return None
            if branch is None:
                return {i: domains[i].bit_length() - 1 for i in members
                        if not domains[i] & 1 and i not in assigned}
            if branch == seed:
                values = order
            else:
                residual = self.catalog.residual(self.names[branch])
                positions = self.positions[branch]
                values = sorted(bits(domains[branch]), key=lambda a: (
                    self.slot(branch, a) not in taken, residual[positions[a]], -a))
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
