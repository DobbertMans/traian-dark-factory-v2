"""The specification of what a read shows, as directly as it can be written down.

``Oracle`` keeps the accepted requests and goes through all of them for every answer. The
service must give the same answers; it only gets there faster.
"""
from __future__ import annotations

from app.versions import parse_version

FIX_DAYS = ((90, 7), (70, 30), (40, 90), (0, 180))


class Oracle:
    def __init__(self, deployments, releases):
        self.criticality = {d["deployment_id"]: d["criticality"] for d in deployments}
        self.requires = {(r["package"], r["version"]): r.get("requires", []) for r in releases}
        self.accepted = []  # (kind, body) in the order the service accepted them

    def add(self, kind, **body):
        self.accepted.append((kind, body))

    @property
    def highest_day(self):
        return max((body["day"] for _, body in self.accepted), default=0)

    def exposures(self, as_of, known):
        """The exposure records of day ``as_of`` as known at the end of day ``known``."""
        requests = []
        for kind, body in self.accepted:
            if body["day"] > known:
                break
            requests.append((kind, body))
        running, advisories, exposed, acceptances = {}, {}, {}, []
        # Sorting keeps the order of acceptance among requests of one day.
        for kind, body in sorted(requests, key=lambda request: request[1]["day"]):
            if body["day"] > as_of:
                break
            if kind == "scan":
                running[body["deployment_id"]] = body["packages"]
            elif kind == "advisory":
                advisories[body["advisory_id"]] = dict(body)
            elif kind == "amendment":
                advisories[body["advisory_id"]].update(body)
            elif kind == "withdrawal":
                advisories[body["advisory_id"]]["ranges"] = []
            elif kind == "acceptance":
                acceptances.append(body)
            for deployment_id, packages in running.items():
                for advisory_id, advisory in advisories.items():
                    key = deployment_id, advisory_id
                    if _holds(packages, advisory):
                        exposed.setdefault(key, body["day"])
                    else:
                        exposed.pop(key, None)
        exploited = {
            body["advisory_id"]: body["since"] for kind, body in requests if kind == "exploited"
        }
        return [
            self._record(key, opened_day, running, advisories, acceptances, exploited, as_of)
            for key, opened_day in sorted(exposed.items())
        ]

    def _record(self, key, opened_day, running, advisories, acceptances, exploited, as_of):
        deployment_id, advisory_id = key
        packages, advisory = running[deployment_id], advisories[advisory_id]
        fix_by = opened_day + next(d for floor, d in FIX_DAYS if advisory["severity"] >= floor)
        covering = [
            a["until"] for a in acceptances
            if (a["deployment_id"], a["advisory_id"]) == key and a["day"] <= as_of <= a["until"]
        ]
        return {
            "deployment_id": deployment_id,
            "advisory_id": advisory_id,
            "ecosystem": "plain",
            "package": advisory["package"],
            "version": packages[advisory["package"]],
            "via": self._via(packages, advisory["package"]),
            "opened_day": opened_day,
            "fix_by": fix_by,
            "exploited": exploited.get(advisory_id, as_of + 1) <= as_of,
            "overdue": as_of > fix_by and not covering,
            "accepted_until": max(covering, default=None),
        }

    def _via(self, packages, package):
        def needs(name):
            return [r["package"] for r in self.requires[name, packages[name]] if r["package"] in packages]

        def reaches(name, seen=()):
            return name == package or any(reaches(n, (*seen, name)) for n in needs(name) if n not in seen)

        needed = {n for name in packages for n in needs(name)}
        return sorted(name for name in packages if name not in needed and reaches(name))

    def summary(self, as_of, known):
        """§11, from the records of the day."""
        exposures = self.exposures(as_of, known)
        requests = sorted((r for r in self.accepted if r[1]["day"] <= as_of), key=lambda r: r[1]["day"])
        criticality, severity = dict(self.criticality), {}
        for kind, body in requests:
            if kind == "change":
                criticality[body["deployment_id"]] = body["criticality"]
            elif kind in ("advisory", "amendment") and "severity" in body:
                severity[body["advisory_id"]] = body["severity"]
        risk = sum(
            criticality[e["deployment_id"]] * severity[e["advisory_id"]]
            * (10 if e["exploited"] else 1) * (5 if e["overdue"] else 1)
            for e in exposures if e["accepted_until"] is None)
        return {"day": as_of, "open_exposures": len(exposures),
                "overdue": sum(e["overdue"] for e in exposures),
                "exploited_open": sum(e["exploited"] for e in exposures), "risk": risk}

    def deployment(self, deployment_id, as_of):
        scans = [b for k, b in self.accepted
                 if k == "scan" and b["deployment_id"] == deployment_id and b["day"] <= as_of]
        latest = max(reversed(scans), key=lambda b: b["day"], default=None)
        return (latest["packages"], latest["day"]) if latest else ({}, None)


def _holds(packages, advisory):
    version = packages.get(advisory["package"])
    return version is not None and any(
        (r["introduced"] is None or _key(version) >= _key(r["introduced"]))
        and (r["fixed"] is None or _key(version) < _key(r["fixed"]))
        for r in advisory["ranges"])


def _key(version):
    return parse_version("plain", version)
