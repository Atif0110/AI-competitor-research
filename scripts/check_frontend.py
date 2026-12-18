"""Exercise a production build with local fixtures and no live research calls."""

import os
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


if __name__ == "__main__":
    if not (DIST / "index.html").exists():
        raise SystemExit("Run npm --prefix frontend run build first.")
    handler = partial(SimpleHTTPRequestHandler, directory=str(DIST))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            exercise(browser.new_page(), f"http://127.0.0.1:{server.server_port}/")
            print("Folio frontend checks passed.")
        finally:
            browser.close()
            server.shutdown()
