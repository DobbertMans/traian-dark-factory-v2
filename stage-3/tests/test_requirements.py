"""Requirements between packages and the top-level packages that bring an exposure in."""
from conftest import assert_error


def via(api, **params):
    return {(e["deployment_id"], e["package"]): e["via"] for e in api.exposures(**params)}


def test_release_record_shows_requires_as_written(api):
    requires = [
        {"package": "zeta", "range": {"introduced": "2", "fixed": "2.1.0"}},
        {"package": "alpha", "range": {"introduced": None, "fixed": None}},
    ]
    body = {"ecosystem": "heron", "package": "web", "version": "1.0", "day": 2, "requires": requires}
    first = api.post("feed", "/releases", body, key="k")  # neither required package has a release
    assert (first.status_code, first.json()) == (201, {"release": body})
    assert api.post("feed", "/releases", body, key="k").content == first.content
    assert_error(api.post("feed", "/releases", {**body, "requires": []}, key="k"), 409,
                 "idempotency_key_reuse")
    ten = [{"package": f"p{n}", "range": {"introduced": None, "fixed": None}} for n in range(10)]
    response = api.post("feed", "/releases", {**body, "version": "2.0", "requires": ten})
    assert response.json()["release"]["requires"] == ten


def test_via_names_the_top_level_packages(api):
    anything = (None, None)
    api.release("libz", "1.0.0")
    api.release("codec", "1.0.0", requires={"libz": anything})
    api.release("worker", "1.0.0", requires={"codec": anything, "gone": anything})
    api.release("api", "1.0.0", requires={"codec": anything, "libz": ("5.0.0", None)})  # does not hold
    api.release("tool", "1.0.0")
    for package in ("libz", "codec", "tool", "worker"):
        api.advisory(f"A-{package}", package=package)
    api.scan("d1", libz="1.0.0", codec="1.0.0", worker="1.0.0", api="1.0.0", tool="1.0.0")
    api.scan("d2", libz="1.0.0", worker="1.0.0")  # codec, the link between them, does not run here
    assert via(api) == {
        ("d1", "codec"): ["api", "worker"], ("d1", "libz"): ["api", "worker"],
        ("d1", "tool"): ["tool"], ("d1", "worker"): ["worker"],
        ("d2", "libz"): ["libz"], ("d2", "worker"): ["worker"]}


def test_via_in_a_cycle(api):
    anything = (None, None)
    api.release("a", "1.0.0", requires={"b": anything})
    api.release("b", "1.0.0", requires={"a": anything})
    api.release("top", "1.0.0", requires={"a": anything})
    api.advisory("A", package="b")
    api.scan("d1", a="1.0.0", b="1.0.0")
    api.scan("d2", a="1.0.0", b="1.0.0", top="1.0.0")
    assert via(api) == {("d1", "b"): [], ("d2", "b"): ["top"]}


def test_via_follows_the_running_versions_within_an_ecosystem(api):
    for ecosystem in ("heron", "crane"):
        api.release("libz", "1.0", ecosystem=ecosystem)
        api.advisory(f"A-{ecosystem}", ecosystem=ecosystem)
    api.release("web", "1.0", ecosystem="heron", requires={"libz": (None, None)})
    api.release("web", "2.0", ecosystem="heron")

    def scan(web, day):
        listed = [("heron", "libz", "1.0"), ("crane", "libz", "1.0"), ("heron", "web", web)]
        api.scan_list("d1", [{"ecosystem": e, "package": p, "version": v} for e, p, v in listed], day)
        return {e["ecosystem"]: e["via"] for e in api.exposures()}

    assert scan("1.0", day=1) == {"heron": ["web"], "crane": ["libz"]}
    assert scan("2.0", day=2) == {"heron": ["libz"], "crane": ["libz"]}
    assert {e["ecosystem"]: e["via"] for e in api.exposures(as_of=1)}["heron"] == ["web"]
