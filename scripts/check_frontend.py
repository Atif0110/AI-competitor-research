"""Exercise a production build with local fixtures and no live research calls."""

import os
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
HEALTH = {
    "status": "ok",
    "public_workspace": True,
    "deep_research": {"search_scopes": ["web", "papers"], "max_pages": 4, "search": True},
}
REPORT = {
    "run_id": "test123",
    "status": "completed",
    "duration_s": 2,
    "coverage": {"pages_fetched": 1, "llm_calls": 0},
    "citations": [{"ref": "S1", "title": "Sample paper", "url": "https://example.org/paper"}],
    "sections": [{"source_ref": "S1", "content": "Tree canopy in the city."}],
    "report_markdown": "# Test brief\n\n- Tree canopy [S1]\n\n## Sources\n\n[S1] https://example.org/paper",
}


def exercise(page, url):
    submitted = []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def research(route):
        if route.request.method == "POST":
            submitted.append(route.request.post_data_json)
        if '/research/runs?' in route.request.url or '/research/chats?' in route.request.url:
            route.fulfill(json=[])
        else:
            route.fulfill(json=REPORT)

    page.route("**/health", lambda route: route.fulfill(json=HEALTH))
    page.route("**/research/**", research)
    page.goto(url)
    expect(page.locator(".cover")).to_be_visible()
    expect(page.locator(".submit-research")).to_be_enabled()
    page.locator(".cover-actions a").first.click()
    expect(page.locator(".ask")).to_be_focused()
    page.locator(".ask").fill("Keep this draft")
    page.locator(".cover-actions a").last.click()
    expect(page.locator("#pricing")).to_be_in_viewport()
    page.locator("#headcount").press("Home")
    expect(page.locator(".verdict")).to_contain_text("Both plans")
    page.locator("#headcount").press("End")
    expect(page.locator(".verdict")).to_contain_text("Neither")
    page.locator(".open-desk").click()
    expect(page.locator("#services")).to_be_in_viewport()
    expect(page.locator("#services .start")).to_have_attribute(
        "href", "https://atif0110.github.io/Portfolio/#contact"
    )
    expect(page.locator(".ask")).to_have_value("Keep this draft")
    page.locator("#pricing .try-brief").click()
    expect(page.locator(".ask")).to_have_value(
        "Does the free plan cover a team of 15? Check user and project limits."
    )
    expect(page.get_by_label("Main subject")).to_have_value("Trello")
    page.locator(".tool-drawer").click()
    page.get_by_role("button", name="Sample brief", exact=True).click()
    expect(page.locator("#example")).to_be_in_viewport()
    page.locator(".finding").last.click()
    expect(page.locator("#example h3")).to_have_text("Surface temperature")
    page.locator("#example .try-brief").click()
    expect(page.locator(".ask")).to_have_value("How does urban tree cover reduce heat in cities?")
    assert not submitted
    page.go_back()
    expect(page.locator("#example")).to_be_in_viewport()

    for i, (mode, scope) in enumerate(
        [("topic", "web"), ("topic", "papers"), ("url", "web"), ("compare", "web")]
    ):
        page.locator(".modes button").nth(i).click()
        expect(page.locator(".modes button").nth(i)).to_have_attribute("aria-pressed", "true")
        if mode == "url":
            page.get_by_label("Links to read").fill("https://example.org")
        if mode == "compare":
            page.get_by_label("Main subject").fill("A")
            page.get_by_label("Alternatives").fill("B")
        page.locator(".ask").fill("What evidence is available?")
        page.locator(".submit-research").click()
        expect(page).to_have_url(url + "#report/test123")
        assert len(submitted) == i + 1
        request = submitted[-1]
        assert (request["mode"], request["search_scope"]) == (mode, scope)
        assert request["use_llm"] is False
        page.locator(".workspace-crumb a").click()
        expect(page.locator(".desk")).to_be_visible()

    page.set_viewport_size({"width": 390, "height": 800})
    page.keyboard.press("Control+k")
    page.get_by_label("Find a workspace section").fill("History")
    page.keyboard.press("Enter")
    expect(page).to_have_url(url + "#history")
    expect(page.get_by_text("No saved runs yet")).to_be_visible()
    expect(page.locator(".folio-drawer")).not_to_be_visible()
    page.goto(url + "#report/test123")
    page.reload()
    expect(page.locator(".brief h1")).to_have_text("Test brief")
    expect(page.locator(".prose a.ref")).to_have_attribute("href", "https://example.org/paper")
    page.get_by_role("tab", name="Sources").click()
    page.get_by_label("Search saved sources").fill("CANOPY")
    expect(page.locator(".source-reader mark")).to_have_text("canopy")
    page.emulate_media(media="print")
    expect(page.locator(".print-only")).to_contain_text("https://example.org/paper")
    expect(page.locator(".print-only")).to_be_visible()
    page.emulate_media(media="screen")
    for width in (320, 390, 768, 1024, 1366):
        page.set_viewport_size({"width": width, "height": 850})
        for path, selector in [
            ("home", ".cover"), ("research", ".ask"), ("pricing", "#pricing"),
            ("services", "#services"), ("report/test123", ".brief"),
        ]:
            page.goto(url + "#" + path)
            expect(page.locator(selector)).to_be_visible()
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, path)
    # Switch the same build from the legacy API to background research.
    deep = dict(HEALTH["deep_research"], private_accounts=True, background_jobs=True)
    page.route("**/health", lambda route: route.fulfill(json=dict(HEALTH, deep_research=deep)))
    key = "folio_" + "a" * 43
    page.route("**/accounts", lambda route: route.fulfill(json={"key": key}))
    page.route("**/accounts/check", lambda route: route.fulfill(
        json={"private": route.request.headers.get("authorization") == "Bearer " + key}))
    checks = []

    def private_research(route):
        request = route.request
        checks.append(request.headers.get("authorization"))
        if request.method == "POST":
            assert request.post_data_json["fresh"] and not request.post_data_json["use_llm"]
            route.fulfill(status=202, json={"job_id": "test123", "cached": False})
        elif "/tasks/" in request.url:
            route.fulfill(json={"status": "running" if len(checks) == 2 else "completed",
                                "stage": "refining", "pages": 1})
        else:
            route.fulfill(json=REPORT)

    page.route("**/research/**", private_research)
    page.goto(url + "#research")
    page.reload()
    for width in (320, 390, 768, 900, 1024, 1366):
        page.set_viewport_size({"width": width, "height": 850})
        expect(page.locator(".account-control")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    page.set_viewport_size({"width": 390, "height": 820})
    page.locator(".account-control").click()
    page.get_by_text("Create workspace").click()
    expect(page.locator(".account-panel input")).to_have_value(key)
    page.get_by_text("I saved my key", exact=False).click()
    expect(page.locator(".account-control")).to_have_text("Private")
    expect(page.locator(".desk-meta")).to_contain_text("Private history")
    page.locator(".ask").fill("Tree cover")
    page.locator(".open-options").click()
    page.get_by_label("Fresh search", exact=False).check()
    page.locator(".submit-research").click()
    expect(page.locator(".job-card")).to_contain_text("Checking gaps")
    page.reload()
    expect(page.locator(".brief h1")).to_have_text("Test brief")
    assert len(checks) == 4 and all(header == "Bearer " + key for header in checks), checks
    assert key not in page.url
    page.locator(".account-control").click()
    page.get_by_text("Sign out", exact=True).click()
    expect(page.locator(".account-control")).to_have_text("Sign in")
    expect(page.locator(".desk-meta")).to_contain_text("Public workspace")
    assert not errors, errors


def check_company_layout(page):
    # Check bounds inside the cards too. Hiding page overflow must not mask regressions.
    for width in (320, 360, 390, 430, 600, 768, 900, 901, 980, 1024, 1280, 1440):
        page.set_viewport_size({"width": width, "height": 840})
        errors = page.evaluate("""() => {
          const issues = [];
          const root = document.documentElement;
          if (root.scrollWidth > innerWidth) issues.push('horizontal page overflow');
          const cards = [...document.querySelectorAll('.company-grid > .panel')];
          const overlap = (a,b) => Math.min(a.right,b.right)-Math.max(a.left,b.left) > 1 &&
                                  Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top) > 1;
          const [a, b] = cards.map(card => card.getBoundingClientRect());
          if (overlap(a, b)) issues.push('overlapping cards');
          if (innerWidth <= 900 && Math.abs(a.left-b.left) > 1) issues.push('cards did not stack');
          for (const card of cards) {
            const bounds = card.getBoundingClientRect();
            if (card.scrollWidth > card.clientWidth + 1) issues.push('overflow inside ' + card.className);
            const fields = [...card.querySelectorAll('input,button,summary,.stage-label')];
            const boxes = [];
            for (const el of fields) {
              const rect = el.getBoundingClientRect();
              if (!rect.width) continue;
              if (rect.left < bounds.left + 12 || rect.right > bounds.right - 12)
                issues.push('missing gutter on ' + el.outerHTML.slice(0, 70));
              if (boxes.some(other => overlap(rect, other))) issues.push('overlap on ' + el.outerHTML.slice(0,70));
              boxes.push(rect);
            }
          }
          return issues;
        }""")
        assert not errors, (width, errors)


def exercise_company(page, url):
    posted, errors, reads = [], [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    deep = dict(HEALTH["deep_research"], private_accounts=True, background_jobs=True)
    page.route("**/health", lambda route: route.fulfill(json=dict(HEALTH, deep_research=deep)))
    long_url = "https://example.org/catalog/" + "item" * 120
    job = dict(job_id="job123", target={"company": "Acme " + "X"*90}, status="running",
               events=[{"event": "discovery_complete"}, {"event": "scrape_fetch_completed", "url": long_url},
                       {"event": "extraction_started", "url": long_url, "company": "X"*120}])
    job["current_event"] = job["events"][-1]

    def research(route):
        if route.request.method == "POST":
            posted.append(route.request.post_data_json)
            route.fulfill(json={"job_id": job["job_id"]})
        else:
            reads.append(job["status"])
            route.fulfill(json=job)

    page.route("**/research/jobs", research)
    page.route("**/research/jobs/*", research)
    page.goto(url + "#run")
    expect(page.locator(".run-preview")).to_be_visible()
    page.evaluate("document.fonts.ready")
    check_company_layout(page)
    page.get_by_label("Company name", exact=True).fill("Acme")
    page.get_by_placeholder("https://acme.com").fill("acme.com")
    page.get_by_placeholder("Bose", exact=True).fill("Bose")
    page.locator(".start-company").click()
    expect(page.locator(".company-setup [role=alert]")).to_be_visible()
    assert not posted
    page.get_by_placeholder("https://bose.com").fill("bose.com")
    page.locator(".add-rival").click()
    page.locator(".rival-row").last.locator("input").first.fill("Test competitor")
    expect(page.locator(".run-preview")).to_contain_text("Bose, Test competitor")
    page.get_by_role("button", name="IN", exact=True).click()
    page.get_by_role("button", name="UK", exact=True).click()
    expect(page.get_by_role("button", name="EU", exact=True)).to_be_disabled()
    check_company_layout(page)
    page.get_by_label("Remove competitor 2").click()
    page.set_viewport_size({"width": 390, "height": 780})
    page.locator(".start-company").evaluate("(button) => {button.click();button.click()}")
    expect(page.locator(".pipeline-stage[aria-current=step]")).to_have_text("3Extraction")
    expect(page.locator("#status-title")).to_be_in_viewport()
    expect(page.locator(".start-company")).to_be_disabled()
    assert len(posted) == 1 and posted[0]["regions"] == ["US", "IN", "UK"]
    assert posted[0]["competitors"] == [{"name": "Bose", "website": "https://bose.com/"}]
    page.locator(".recent-events summary").click()
    check_company_layout(page)
    job.update(status="completed", result={"offers_captured": 0, "duration_s": 12,
        "metrics": {"urls_succeeded": 3, "urls_failed": 1, "errors": [long_url]}})
    expect(page.locator(".run-actions")).to_be_visible(timeout=8000)
    expect(page.locator(".run-status")).to_contain_text("No priced offers")
    expect(page.locator(".start-company")).to_be_enabled()
    check_company_layout(page)
    page.locator(".dismiss-run").click()
    expect(page.locator(".run-preview")).to_be_visible()
    job.update(status="failed", error="Could not read " + long_url)
    page.locator(".start-company").click()
    expect(page.locator(".run-status .error-text")).to_contain_text("Could not read")
    check_company_layout(page)
    assert len(posted) == 2 and reads[-1] == "failed"
    assert not errors, errors


def exercise_free_tools(page, url):
    page.goto(url + "hubspot-vs-zoho-free-crm.html")
    expect(page.locator("#summary")).to_have_text("Only Zoho CRM fits these limits.")
    for users, contacts, other, expected in [
        (2, 1000, 1000, "Both"),
        (2, 1001, 0, "Only"),
        (2, 0, 1001, "Only"),
        (3, 900, 200, "Only"),
        (3, 4000, 1000, "Only"),
        (3, 4000, 1001, "Neither"),
        (4, 0, 0, "Neither"),
        (0, 0, 0, "Use whole numbers"),
        (1, -1, 0, "Use whole numbers"),
        (2, "", 0, "Use whole numbers"),
        (1, 0, 0, "Both"),
    ]:
        for field, value in zip(["users", "contacts", "other"], [users, contacts, other]):
            page.locator("#" + field).fill(str(value))
        assert page.locator("#summary").inner_text().startswith(expected)
    expect(page.locator("#brief .button")).to_have_attribute("href", re.compile("^mailto:"))
    for tool in ["hubspot-vs-zoho-free-crm.html", "competitor-analysis-template.html"]:
        page.goto(url + tool)
        for width in [320, 375, 430, 768, 821, 1024, 1366]:
            page.set_viewport_size({"width": width, "height": 800})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (tool, width)
    for link in page.locator("a[download]").all():
        with page.expect_download() as download:
            link.click()
        assert download.value.suggested_filename.endswith(".csv")
        assert download.value.path().read_text().startswith("Decision,Team size,Product,Plan")
    page.close()


if __name__ == "__main__":
    if not (DIST / "index.html").exists():
        raise SystemExit("Run npm --prefix frontend run build first.")
    handler = partial(SimpleHTTPRequestHandler, directory=str(DIST))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            exercise(browser.new_page(), f"http://127.0.0.1:{server.server_port}/")
            exercise_company(browser.new_page(reduced_motion="reduce"), f"http://127.0.0.1:{server.server_port}/")
            exercise_free_tools(browser.new_page(), f"http://127.0.0.1:{server.server_port}/")
            print("Folio frontend checks passed.")
        finally:
            browser.close()
            server.shutdown()
