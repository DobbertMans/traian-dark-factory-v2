"""Browser verification of the /ui console against a running scratch instance.

Usage: python verify_ui.py http://127.0.0.1:8000 [screenshot-dir]
Requires Playwright with Chromium on the host (not part of the service image).
The run replaces all service state (see seed.py).
"""
from __future__ import annotations

import pathlib
import sys

from playwright.sync_api import expect, sync_playwright

from seed import OPS, TEAM, seed

WIDTHS = {"mobile": (375, 812), "tablet": (768, 1024), "desktop": (1440, 900)}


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

        page.goto(base + "/ui")
        expect(page.get_by_label("Bearer token")).to_be_visible()
        expect(page.get_by_label("Sign in as")).to_be_visible()
        expect(page.locator(".notice.error")).to_have_count(0)
        expect(page.locator("#health")).to_contain_text("Service ready")
        shot("01-initial")

        page.get_by_label("Bearer token").fill(OPS)
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.locator("#summary-stats")).to_be_visible()
        expect(page.locator("#view-overview table")).to_be_visible()
        shot("02-overview")

        tab("Exposures")
        rows = page.locator("#view-exposures tbody tr")
        expect(rows).to_have_count(50)
        page.get_by_role("button", name="Next page").click()
        expect(page.locator("#view-exposures")).to_contain_text("Page 2")
        expect(rows.first).to_be_visible()
        page.get_by_role("button", name="Previous page").click()
        expect(rows).to_have_count(50)
        page.get_by_label("Status on this page").select_option("exploited")
        expect(rows.first).to_contain_text("Exploited")
        page.get_by_role("button", name="Explain weight").first.click()
        expect(page.locator("#view-exposures")).to_contain_text("Weight on day")
        shot("03-exposures")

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
        page.get_by_label("Day", exact=True).fill("14")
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

        page.get_by_role("button", name="Disconnect").click()
        page.get_by_label("Sign in as").select_option("team")
        page.get_by_label("Bearer token").fill(TEAM)
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.locator("#connect-status")).to_contain_text("team")
        tab("Exposures")
        expect(rows.first).to_be_visible()
        shot("10-team-exposures")
        tab("Plans")
        expect(page.get_by_role("button", name="Create plan")).to_be_disabled()
        shot("11-team-plans")

        expected_status.add(401)
        page.get_by_label("Bearer token").fill("wrong-token")
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.locator("#connect-status")).to_contain_text("not accepted")
        shot("12-bad-token")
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
