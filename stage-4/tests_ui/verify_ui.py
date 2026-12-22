"""Browser verification of /dashboard and the console views against a running scratch instance.

Usage: python verify_ui.py http://127.0.0.1:8000 [screenshot-dir]
Requires Playwright with Chromium on the host (not part of the service image).
The run replaces all service state (see seed.py).
"""
from __future__ import annotations

import json
import pathlib
import sys
import urllib.request

from playwright.sync_api import expect, sync_playwright

from seed import FEED, OPS, TEAM, call, seed

WIDTHS = {"mobile": (375, 812), "tablet": (768, 1024), "desktop": (1440, 900)}


def get(base: str, path: str) -> dict:
    request = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {OPS}"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def check_dashboard(page, base: str, problems: list[str], ecosystem: str = "") -> None:
    """Every required value equals what the API says."""
    summary = get(base, "/summary")
    for testid, key in (("day", "day"), ("open-exposures", "open_exposures"), ("overdue", "overdue"),
                        ("exploited-open", "exploited_open"), ("risk", "risk")):
        expect(page.get_by_test_id(f"summary-{testid}")).to_have_text(str(summary[key]))
    query = f"&ecosystem={ecosystem}" if ecosystem else ""
    wanted = get(base, f"/exposures?limit=50{query}")["exposures"]
    rows = page.get_by_test_id("exposures").locator(":scope > *")
    expect(rows).to_have_count(len(wanted))
    ids = rows.evaluate_all("nodes => nodes.map(n => n.dataset.testid)")
    if ids != [f"exposure-{e['deployment_id']}/{e['advisory_id']}" for e in wanted]:
        problems.append(f"dashboard rows differ from API order for '{ecosystem}'")
    for e in wanted[:5] + wanted[-3:]:
        prefix = f"exposure-{e['deployment_id']}/{e['advisory_id']}"
        state = "exploited" if e["exploited"] else "overdue" if e["overdue"] else "open"
        for suffix, text in (("package", f"{e['ecosystem']} {e['package']}"), ("version", e["version"]),
                             ("due", str(e["fix_by"])), ("state", state)):
            expect(page.get_by_test_id(f"{prefix}-{suffix}")).to_have_text(text, use_inner_text=True)


def check(base: str, shots: pathlib.Path, label: str, scheme: str) -> list[str]:
    problems: list[str] = []
    seed(base)
    width, height = WIDTHS[label]
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
        expected_status: set[int] = set()

        def on_console(message):
            if message.type in ("error", "warning") and not any(str(s) in message.text for s in expected_status):
                problems.append(f"console {message.type}: {message.text}")

        page.on("console", on_console)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: problems.append(f"request failed: {r.url}"))
        page.on("response", lambda r: r.status >= 400 and r.status not in expected_status
                and problems.append(f"HTTP {r.status}: {r.url}"))
        page.on("request", lambda r: not r.url.startswith(base) and problems.append(f"external request: {r.url}"))

        def shot(name: str) -> None:
            page.wait_for_load_state("networkidle")
            expect(page.locator(".skeleton")).to_have_count(0)
            overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            if overflow > 0:
                problems.append(f"{name}: horizontal overflow {overflow}px")
            small = page.evaluate("""() => [...document.querySelectorAll('button, input, select, .tabs a')]
                .filter(n => n.offsetParent).map(n => [n.textContent || n.id, n.getBoundingClientRect()])
                .filter(([, r]) => r.height < 43.5 || r.width < 43.5).map(([t]) => t)""")
            if small:
                problems.append(f"{name}: targets under 44px: {small[:5]}")
            page.screenshot(path=shots / f"{label}-{scheme}-{name}.png", full_page=True)

        def tab(name: str) -> None:
            page.locator(".tabs").get_by_role("link", name=name, exact=True).click()

        fleet = page.locator("[data-testid^='summary-'], [data-testid^='exposure-']")
        token = page.get_by_test_id("dashboard-token")
        open_button = page.get_by_test_id("dashboard-open")
        refresh = page.get_by_test_id("dashboard-refresh")
        error = page.get_by_test_id("dashboard-error")
        select = page.get_by_test_id("exposures-ecosystem")

        api_calls: list[str] = []
        page.on("request", lambda r: r.resource_type == "fetch" and api_calls.append(r.url))
        page.goto(base + "/dashboard")
        for locator in (token, open_button, refresh, select, page.get_by_test_id("exposures")):
            expect(locator).to_be_visible()
        expect(token).to_have_attribute("type", "text")
        values = select.locator("option").evaluate_all("o => o.map(x => x.value)")
        if values != ["", "plain", "wren", "heron", "crane"]:
            problems.append(f"ecosystem options: {values}")
        expect(fleet).to_have_count(0)
        expect(error).to_be_hidden()
        select.select_option("heron")
        expect(error).to_be_hidden()
        select.select_option("")
        page.wait_for_load_state("networkidle")
        if api_calls:
            problems.append(f"API calls before the dashboard was opened: {api_calls}")
        shot("01-initial")

        expected_status.update({401, 403})
        for bad in ("wrong-token", TEAM):
            token.fill(bad)
            open_button.click()
            expect(error).to_be_visible()
            expect(error).not_to_be_empty()
            expect(fleet).to_have_count(0)
        shot("02-refused")
        expected_status.difference_update({401, 403})

        token.fill(OPS)
        open_button.click()
        expect(page.get_by_test_id("summary-risk")).to_be_visible()
        expect(error).to_be_hidden()
        check_dashboard(page, base, problems)
        shot("03-dashboard")

        select.select_option("heron")
        check_dashboard(page, base, problems, "heron")
        call(base, "/advisories/ADV-3/exploited", {"day": 13}, FEED)
        refresh.click()
        expect(page.get_by_test_id("summary-day")).to_have_text("13")
        expect(select).to_have_value("heron")
        check_dashboard(page, base, problems, "heron")
        shot("04-dashboard-heron")
        select.select_option("")
        check_dashboard(page, base, problems)

        tab("History")
        page.get_by_label("Earlier day").fill("1")
        page.get_by_label("Later day").fill("12")
        page.get_by_role("button", name="Compare days").click()
        expect(page.locator("#view-history")).to_contain_text("Only on the later side")
        for asked in (1, 12):
            expect(page.locator("#view-history thead").first).to_contain_text(f"Day {asked}")
        shot("05a-history")
        page.get_by_label("Earlier day").fill("12")
        page.get_by_label("Earlier, as known on").fill("12")
        page.get_by_role("button", name="Compare days").click()
        expect(page.locator("#view-history")).to_contain_text("Day 12, known on 12")
        shot("05d-known")

        tab("Exposures")
        page.locator("#exposure-deployment").fill("svc-01")
        page.locator("#exposure-as-of").fill("12")
        page.get_by_role("button", name="Load exposures").click()
        expect(page.locator("#view-exposures tbody")).to_contain_text("client")
        shot("05b-past-via")
        page.locator("#exposure-deployment").fill("")
        page.locator("#exposure-as-of").fill("")
        page.get_by_role("button", name="Load exposures").click()
        expect(page.locator("#view-exposures tbody tr")).to_have_count(50)

        tab("Deployments")
        page.locator("#deployment-id").fill("svc-01")
        page.locator("#deployment-as-of").fill("1")
        page.get_by_role("button", name="Show deployment").click()
        expect(page.locator("#view-deployments")).to_contain_text("end of day 1")
        expect(page.get_by_role("button", name="Freeze deployment")).to_have_count(0)
        shot("05c-past-deployment")
        page.locator("#deployment-as-of").fill("")

        tab("Insights")
        expect(page.locator("#view-insights table")).to_be_visible()
        shot("05-insights")

        tab("Exposures")
        rows = page.locator("#view-exposures tbody tr")
        expect(rows).to_have_count(50)
        page.get_by_role("button", name="Next page").click()
        expect(page.locator("#view-exposures")).to_contain_text("Page 2")
        expect(rows.first).to_be_visible()
        page.get_by_role("button", name="Previous page").click()
        expect(rows).to_have_count(50)
        page.locator("#exposure-ecosystem").select_option("crane")
        page.get_by_role("button", name="Load exposures").click()
        expect(rows.first).to_contain_text("crane")
        page.get_by_role("button", name="Explain weight").first.click()
        expect(page.locator("#view-exposures")).to_contain_text("Weight on day")
        shot("06-exposure-browser")

        tab("Deployments")
        shot("04-deployments-idle")
        page.get_by_label("Deployment id").last.fill("svc-01")
        page.get_by_role("button", name="Show deployment").click()
        expect(page.locator("#view-deployments")).to_contain_text("What it runs")
        shot("05-deployment")

        tab("Advisories")
        page.get_by_label("Advisory id").fill("ADV-2")
        page.get_by_role("button", name="Show advisory").click()
        expect(page.locator("#view-advisories")).to_contain_text("Affected versions")
        shot("06-advisory")

        tab("Plans")
        page.locator("#plan-day").fill("14")
        page.get_by_label("Upgrade slots").fill("6")
        keys: list[str] = []

        def lose_answer(route):
            keys.append(route.request.headers.get("idempotency-key", ""))
            if len(keys) == 1:
                route.fulfill(status=503, content_type="application/json",
                              body='{"error": {"code": "unavailable", "message": "simulated"}}')
            else:
                route.continue_()

        expected_status.add(503)
        page.route("**/plans", lose_answer)
        page.get_by_role("button", name="Create plan").click()
        expect(page.locator("#view-plans")).to_contain_text("may or may not have been created")
        shot("07a-plan-unconfirmed")
        page.get_by_role("button", name="Create plan").click()
        expect(page.locator("#view-plans")).to_contain_text("Plan for day 14")
        inspect = page.get_by_role("button", name="Inspect upgrade").first
        if inspect.count():
            inspect.click()
            expect(page.locator("#view-plans")).to_contain_text("Closes")
        shot("07-plan")
        if len(keys) != 2 or not keys[0] or keys[0] != keys[1]:
            problems.append(f"plan retry did not reuse its Idempotency-Key: {keys}")
        page.unroute("**/plans")
        expected_status.discard(503)

        expected_status.add(409)
        page.get_by_role("button", name="Create plan").click()
        expect(page.locator("#view-plans .notice.error")).to_contain_text("already")
        shot("08-plan-conflict")

        expected_status.add(404)
        tab("Deployments")
        page.locator("#deployment-id").fill("nope")
        page.get_by_role("button", name="Show deployment").click()
        expect(page.locator("#view-deployments .notice.error")).to_be_visible()
        shot("09-not-found")

        expected_status.add(409)
        tab("Advisories")
        tab("Deployments")
        page.locator("#deployment-id").fill("svc-02")
        page.get_by_role("button", name="Show deployment").click()
        page.get_by_label("Frozen from day").fill("20")
        page.get_by_label("Frozen until day").fill("25")
        page.get_by_role("button", name="Freeze deployment").click()
        expect(page.locator("#view-deployments .notice.success")).to_contain_text("frozen from day 20")
        shot("10-freeze")
        page.get_by_label("Accept until day").fill("30")
        page.get_by_role("button", name="Accept risk").click()
        expect(page.locator("#view-deployments .notice.success").last).to_contain_text("accepted from day")
        expect(page.locator("#view-deployments tbody").first).to_contain_text("Accepted to day 30")
        shot("10a-accept")

        page.get_by_role("button", name="Disconnect").click()
        expect(fleet).to_have_count(0)
        token.fill(TEAM)
        page.get_by_role("button", name="Use as team token").click()
        expect(page.locator("#connect-status")).to_contain_text("team")
        expect(rows.first).to_be_visible()
        expect(fleet).to_have_count(0)
        shot("11-team-exposures")
        tab("Plans")
        expect(page.get_by_role("button", name="Create plan")).to_be_disabled()
        shot("12-team-plans")

        token.fill(FEED)
        page.get_by_role("button", name="Use as feed token").click()
        page.get_by_label("Ecosystem", exact=True).last.wait_for()
        page.locator("#yank-ecosystem").select_option("heron")
        page.locator("#yank-package").fill("libz")
        page.locator("#yank-version").fill("2.1.0")
        page.locator("#yank-day").fill("14")
        page.get_by_role("button", name="Yank release").click()
        expect(page.locator("#view-releases .notice.success")).to_contain_text("Yanked heron libz 2.1.0")
        shot("13-yank")
        page.locator("#publish-package").fill("api-server")
        page.locator("#publish-version").fill("3.0.0")
        page.locator("#publish-day").fill("14")
        page.get_by_role("button", name="Add requirement").click()
        page.get_by_label("Required package").fill("libz")
        page.get_by_label("Below version (optional)").fill("2.0.0")
        page.get_by_role("button", name="Publish release").click()
        expect(page.locator("#view-releases")).to_contain_text("Published plain api-server 3.0.0")
        shot("13a-publish")
        tab("Advisories")
        page.locator("#revise-id").fill("ADV-3")
        page.locator("#revise-day").fill("14")
        page.locator("#revise-severity").fill("95")
        page.get_by_role("button", name="Add affected range").click()
        page.get_by_label("Affected from").fill("1.0.0")
        page.get_by_label("Fixed in").fill("2.0.0")
        page.get_by_role("button", name="Apply change").click()
        expect(page.locator("#view-advisories .notice.success")).to_contain_text("ADV-3 updated")
        expect(page.locator("#view-advisories tbody")).to_contain_text("Amended day 14")
        shot("13b-revise")
        page.locator("#revise-action").select_option("withdraw")
        page.get_by_role("button", name="Apply change").click()
        expect(page.locator("#view-advisories tbody")).to_contain_text("Withdrawn day 14")
        shot("13c-withdraw")

        # A token that stops being the ops token: Refresh must drop the fleet.
        tab("Dashboard")
        token.fill(OPS)
        open_button.click()
        expect(page.get_by_test_id("summary-risk")).to_be_visible()
        call(base, "/_test/reset", {"teams": [], "deployments": [], "feed_token": "f2",
                                    "scanner_token": "s2", "ops_token": "o2"})
        expected_status.add(401)
        refresh.click()
        expect(error).to_be_visible()
        expect(fleet).to_have_count(0)
        shot("14-token-revoked")
        token.fill("o2")
        open_button.click()
        expect(page.get_by_test_id("summary-risk")).to_have_text("0")
        expect(error).to_be_hidden()
        shot("15-empty-fleet")
        browser.close()
    return [f"[{label}/{scheme}] {p}" for p in problems]


def main() -> int:
    base = sys.argv[1].rstrip("/")
    shots = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "ui-screenshots")
    shots.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    for label in WIDTHS:
        for scheme in ("light", "dark"):
            found = check(base, shots, label, scheme)
            print(f"{label}/{scheme}: {'PASS' if not found else 'FAIL'}")
            problems += found
    print("\n".join(problems) or "all checks passed: 0 console errors, 0 failed requests, no overflow")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
