"""Stage 2 planner prototype on a neutral problem description (moves into app/planner_lib once
builder-core's bootstrap settles the service's types)."""
from __future__ import annotations

import heapq
import math
from bisect import bisect_left
from dataclasses import dataclass, field

EXPLOITED, OVERDUE = 10, 5
ONE = 1_000_000
BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))


def fix_days(severity):
    return next(days for floor, days in BANDS if severity >= floor)


@dataclass(frozen=True)
class Adv:
    id: str
    severity: int
    likelihood: int
    published: int
    exploited: int | None


@dataclass
class Pkg:
    key: tuple                      # (ecosystem, name)
    versions: list                  # order keys, ascending
    texts: list                     # as released, same positions
    gone: set                       # positions of yanked releases
    advisories: list = field(default_factory=list)   # (Adv, merged spans)

    @property
    def shared(self):
        return self.key[0] != "plain"


@dataclass
class Dep:
    id: str
    criticality: int
    windows: tuple
    freezes: list                   # (from, until)
    packages: dict                  # key -> order key of the running version
    due: dict                       # advisory id -> fix_by

    def open_on(self, day):
        return day % 7 in self.windows and not any(a <= day <= b for a, b in self.freezes)


@dataclass
class Problem:
    packages: dict
    deployments: dict
    advisories: dict


def spans_of(versions, ranges):
    """Release positions covered by `ranges` [(introduced, fixed) order keys or None]."""
    spans = []
    for lo_v, hi_v in ranges:
        lo = 0 if lo_v is None else bisect_left(versions, lo_v)
        hi = len(versions) if hi_v is None else bisect_left(versions, hi_v)
        if lo < hi:
            spans.append((lo, hi))
    spans.sort()
    merged = spans[:1]
    for lo, hi in spans[1:]:
        if lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    return merged


def covers(spans, i):
    return any(lo <= i < hi for lo, hi in spans)


@dataclass(frozen=True)
class Params:
    horizon: int = 7
    gap_percent: int = 35
    tau: int = 10
    exploit_percent: int = 30
    leftover: int = 2
    spread: int = 2
    patience: int = 0       # percent: discount a shared upgrade that would reach more later
    breadth: int = 6        # common targets tried per shared package, beyond each one's own
    riders: int = 1         # also move deployments without exposure when it costs no slot
    share: int = 1          # 0: ignore slot sharing when choosing (value each upgrade alone)


class Forecast:
    def __init__(self, day, p):
        self.day, self.p = day, p
        self.rise = [round(1000 * (1 - math.exp(-k / p.tau))) for k in range(p.horizon)]
        self._curves = {}

    def curve(self, a):
        found = self._curves.get(a.id)
        if found is None:
            known = a.exploited is not None and a.exploited <= self.day
            q = 0
            if not known:
                p = a.likelihood * self.p.exploit_percent // 100
                s = round(ONE * math.exp(-max(0, self.day - a.published) / self.p.tau))
                q = 1000 * p * s // ((1000 - p) * ONE + p * s) if p < 1000 else 1000
            found, total = [0], 0
            for k in range(self.p.horizon):
                total += EXPLOITED * ONE if known else ONE + (EXPLOITED - 1) * q * self.rise[k]
                found.append(total)
            self._curves[a.id] = found
        return found

    def factor(self, a, fix_by):
        curve = self.curve(a)
        h = self.p.horizon
        late = min(h, max(0, fix_by + 1 - self.day))
        return curve[h] + (OVERDUE - 1) * (curve[h] - curve[late])


class Upgrade:
    """One deployment moving one package to release `target`, with what that is worth."""
    __slots__ = ("dep", "key", "target", "value", "priority", "closes", "harmless")

    def __init__(self, dep, key, target, value, priority, closes, harmless):
        self.dep, self.key, self.target = dep, key, target
        self.value, self.priority = value, priority
        self.closes, self.harmless = closes, harmless


def options(problem, day, p):
    """(dep id, package key) -> {target: Upgrade}, and the same pairs on every weekday."""
    forecast = Forecast(day, p)
    general = {a.id: a.severity * forecast.factor(a, day + fix_days(a.severity))
               for a in problem.advisories.values()}
    runners, members = {}, {}
    for dep_id in sorted(problem.deployments):
        dep = problem.deployments[dep_id]
        for key in dep.packages:
            runners[key] = runners.get(key, 0) + 1
            members.setdefault(key, []).append(dep)
    total_runners = sum(runners.values()) or 1
    scale = (len(problem.advisories) + 20) * total_runners
    waits = [round(1000 * k ** (p.gap_percent / 100)) for k in range(15)]

    def wait_of(dep):
        return next((k for k in range(1, 14) if dep.open_on(day + k)), 14)

    wait = {d.id: waits[wait_of(d)] for d in problem.deployments.values()}
    found = {}
    for key in sorted(members):
        pkg = problem.packages.get(key)
        if pkg is None:
            continue
        n = len(pkg.versions)
        diff = [0] * (n + 1)
        for adv, spans in pkg.advisories:
            for lo, hi in spans:
                diff[lo] += general[adv.id]
                diff[hi] -= general[adv.id]
        residual, total = [], 0
        for i in range(n):
            total += diff[i]
            residual.append(total)
        # best[i]: the allowed release >= i with the least residual, newest among ties
        best, at, low = [None] * (n + 1), None, None
        for i in range(n - 1, -1, -1):
            if i not in pkg.gone and (low is None or residual[i] < low):
                low, at = residual[i], i
            best[i] = at

        positions = {}
        here = members[key] if p.patience else [d for d in members[key] if d.open_on(day)]
        for dep in here:
            running = dep.packages[key]
            i = bisect_left(pkg.versions, running)
            if i < n and pkg.versions[i] == running and best[i + 1] is not None:
                positions[dep.id] = i
        if not positions:
            continue
        held = {c: [(a, s, next(hi for lo, hi in s if lo <= c < hi))
                    for a, s in pkg.advisories if covers(s, c)]
                for c in set(positions.values())}
        allowed = [i for i in range(n) if i not in pkg.gone]
        preferred, closing = {}, {}
        for c, h in held.items():
            target = best[c + 1]
            closable = [x for x in h if any(i >= x[2] for i in allowed if i > c)]
            if closable and all(covers(x[1], target) for x in closable):
                target = min((i for i in allowed if i > c
                              and any(not covers(x[1], i) for x in closable)),
                             key=lambda i: (residual[i], -i))
            preferred[c], closing[c] = target, closable
        wanted_by = {}
        for c in positions.values():
            wanted_by[preferred[c]] = wanted_by.get(preferred[c], 0) + 1
        common = sorted(wanted_by, key=lambda t: (-wanted_by[t], -t))[:p.breadth]
        per = {}                        # (current, target) -> (closed, cost, closes, harmless)

        def move(c, t):
            got = per.get((c, t))
            if got is None:
                closed, kept = [], 0
                for adv, spans, _ in held[c]:
                    if covers(spans, t):
                        kept += general[adv.id]
                    else:
                        closed.append(adv)
                opened = residual[t] - kept
                got = per[(c, t)] = (closed, opened + p.leftover * residual[t],
                                     bool(closed), opened == 0)
            return got

        share = len(pkg.advisories) * total_runners + 20 * runners[key]
        damp = max(scale // 10, scale - p.spread * share)
        for dep in here:
            c = positions.get(dep.id)
            if c is None:
                continue
            own = preferred[c]
            wanted = common if own in common else [*common, own]
            if not pkg.shared:
                wanted = [own]
            ways = {}
            for t in wanted:
                if t <= c:
                    continue
                closed, cost, closes, harmless = move(c, t)
                value = -cost
                for adv in closed:
                    due = dep.due.get(adv.id, day + fix_days(adv.severity))
                    value += adv.severity * forecast.factor(adv, due)
                value *= dep.criticality
                priority = value * wait[dep.id] * damp // scale
                ways[t] = Upgrade(dep.id, key, t, value, priority, closes, harmless)
            if ways:
                found[(dep.id, key)] = ways
    return found


def plan(problem, day, slots, p=Params()):
    """Upgrades as (deployment id, package key, release position)."""
    if slots <= 0:
        return []
    every = options(problem, day, p)
    today = {pair: ways for pair, ways in every.items()
             if problem.deployments[pair[0]].open_on(day)}

    groups = {}                                 # (key, target) -> [Upgrade] open today
    singles = []
    for pair, ways in today.items():
        for t, up in ways.items():
            if problem.packages[up.key].shared and p.share:
                groups.setdefault((up.key, t), []).append(up)
            else:
                singles.append(up)

    patience = {}
    if p.patience:
        later = {}
        for (dep_id, key), ways in every.items():
            if not problem.packages[key].shared:
                continue
            dep = problem.deployments[dep_id]
            for k in range(7):
                if dep.open_on(day + k):
                    for t, up in ways.items():
                        if up.priority > 0:
                            later.setdefault((key, t), [0] * 7)[k] += up.priority
        for group, sums in later.items():
            top = max(sums)
            if top:
                patience[group] = (top * 100 - p.patience * (top - sums[0]), top * 100)

    assigned = {}                               # dep, key -> priority of its best chosen way

    def gain(group):
        total = sum(max(0, u.priority - assigned.get((u.dep, u.key), 0)) for u in groups[group])
        if group in patience:
            num, den = patience[group]
            total = total * num // den
        return total

    heap = []
    for group in groups:
        g = gain(group)
        if g > 0:
            heap.append((-g, 1, group[0], group[1], ""))
    for u in singles:
        if u.priority > 0:
            heap.append((-u.priority, 0, u.key, u.target, u.dep))
    heapq.heapify(heap)

    shared = {key: pkg.shared for key, pkg in problem.packages.items()}
    own = {}                                    # pairs holding a slot of their own choosing
    chosen_groups, chosen, used = set(), {}, 0

    def joinable(pair):
        """The chosen shared upgrade this pair gains most from riding on, if any."""
        ways = [u for t, u in today[pair].items() if (u.key, t) in chosen_groups
                and (u.priority > 0 or u.closes or (p.riders and u.harmless))]
        return max(ways, key=lambda u: (u.priority, u.target), default=None)

    def settle():
        """Give every pair its best chosen upgrade; drop shared upgrades nobody takes."""
        nonlocal chosen, chosen_groups, used
        chosen = dict(own)
        for pair in today:
            if pair not in chosen:
                u = joinable(pair)
                if u is not None:
                    chosen[pair] = u
        live = {(u.key, u.target) for u in chosen.values() if shared[u.key]}
        dead = chosen_groups - live
        chosen_groups = live
        used = len(live) + sum(not shared[u.key] for u in chosen.values())
        return dead

    while True:
        while heap and used < slots:
            negative, kind, key, target, dep_id = heapq.heappop(heap)
            if kind == 0:
                pair = (dep_id, key)
                if pair in own:
                    continue
                own[pair] = today[pair][target]
                if not shared[key]:
                    used += 1
                elif (key, target) not in chosen_groups:
                    chosen_groups.add((key, target))
                    used += 1
                continue
            g = gain((key, target))
            if g <= 0:
                continue
            if heap and -g > heap[0][0]:          # stale: put it back with its current gain
                heapq.heappush(heap, (-g, 1, key, target, ""))
                continue
            chosen_groups.add((key, target))
            used += 1
            for u in groups[(key, target)]:
                if u.priority > assigned.get((u.dep, u.key), 0):
                    assigned[(u.dep, u.key)] = u.priority
        if not settle() or not heap:
            break
        assigned = {pair: u.priority for pair, u in chosen.items()}

    if used < slots:                              # rule 4
        def urgency(pair):
            return max((u.priority, u.target) for u in today[pair].values() if u.closes)

        rest = [pair for pair, ways in today.items()
                if pair not in chosen and any(u.closes for u in ways.values())]
        rest.sort(key=lambda pair: (-urgency(pair)[0], pair))
        for pair in rest:
            u = joinable(pair)
            if u is None or not u.closes:
                if used >= slots:
                    continue
                u = today[pair][urgency(pair)[1]]
                if not shared[u.key]:
                    used += 1
                elif (u.key, u.target) not in chosen_groups:
                    chosen_groups.add((u.key, u.target))
                    used += 1
            chosen[pair] = u
        for pair in today:                        # ride on what was just added
            if pair not in chosen:
                u = joinable(pair)
                if u is not None:
                    chosen[pair] = u

    return [(u.dep, u.key, u.target) for u in chosen.values()]


def starting_plan(problem, day, slots):
    """The stage 2 starting policy: the baseline."""
    ranked = []
    for dep in problem.deployments.values():
        if not dep.open_on(day):
            continue
        for adv_id, due in dep.due.items():
            adv = problem.advisories[adv_id]
            weight = (dep.criticality * adv.severity
                      * (EXPLOITED if adv.exploited is not None and adv.exploited <= day else 1)
                      * (OVERDUE if day > due else 1))
            ranked.append((-weight, dep.id, adv_id))
    ranked.sort()
    where = {adv.id: (pkg, spans) for pkg in problem.packages.values()
             for adv, spans in pkg.advisories}
    chosen, groups, used = {}, set(), 0
    for _, dep_id, adv_id in ranked:
        pkg, spans = where[adv_id]
        if (dep_id, pkg.key) in chosen:
            continue
        running = problem.deployments[dep_id].packages[pkg.key]
        i = bisect_left(pkg.versions, running)
        for t in range(i + 1, len(pkg.versions)):
            if t in pkg.gone or covers(spans, t):
                continue
            free = pkg.shared and (pkg.key, t) in groups
            if not free and used >= slots:
                continue
            if not free:
                used += 1
                groups.add((pkg.key, t))
            chosen[(dep_id, pkg.key)] = (dep_id, pkg.key, t)
            break
    return list(chosen.values())
