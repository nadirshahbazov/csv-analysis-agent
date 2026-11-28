"""Exercise the actual static UI and ASGI routes in headless Chromium."""

import json
import os
import socket
import threading
import time
from pathlib import Path
from urllib.request import urlopen

import pytest
import uvicorn
from playwright.sync_api import Browser, Locator, Page, Route, expect

from csv_analysis_agent.app import create_app


@pytest.fixture
def address(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(), host="127.0.0.1", port=port, access_log=False, log_level="warning"
            )
        )
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        endpoint = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    with urlopen(endpoint + "/healthz", timeout=0.2):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        pytest.fail("The application failed to start.")
                    time.sleep(0.04)
            yield endpoint
        finally:
            server.should_exit = True
            worker.join(timeout=5)


def test_offline_chart_evidence_download_and_deletion(page: Page, address: str):
    page.set_viewport_size({"width": 1320, "height": 1050})
    page.goto(address)
    expect(page.get_by_text("Offline rules · no model calls", exact=True)).to_be_visible()
    page.get_by_role("button", name="Load example").click()
    expect(page.get_by_text("8 rows · 9 columns", exact=False)).to_be_visible()
    page.get_by_label("Sample questions").select_option(label="Chart the total amount by region")
    page.get_by_role("button", name="Run analysis").click()
    result = page.get_by_role("region", name="Result table 1", exact=True)
    expect(result.get_by_role("row").filter(has_text="AZ")).to_contain_text("100.00")
    expect(result.get_by_role("row").filter(has_text="DE")).to_contain_text("70.00")
    image = page.get_by_role("img", name="bar chart — total by region")
    expect(image).to_be_visible()
    page.wait_for_function("document.querySelector('.chart img').naturalWidth > 0")
    page.get_by_text("Operation trace and evidence", exact=True).click()
    expect(page.get_by_role("heading", name="aggregate", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="make chart", exact=True)).to_be_visible()
    expect(page.get_by_text('"denominators"', exact=False)).to_be_visible()
    page.get_by_text("Operation trace and evidence", exact=True).click()
    with page.expect_download() as exported:
        page.get_by_role("link", name="Download JSON").click()
    downloaded = exported.value
    data = json.loads(downloaded.path().read_text())
    assert data["mode"] == "demo" and data["execution"]["tool_calls"] == 2
    assert data["charts"][0]["values"] == ["100.00", "70.00"]
    assert [row["total"] for row in data["tables"][0]["rows"]] == data["charts"][0]["values"]
    assert data["evidence"][1]["details"]["source_evidence_id"] == data["tables"][0]["evidence_id"]
    if os.getenv("AGENT_CAPTURE_SCREENSHOT") == "1":
        screenshot = Path("docs/screenshots/workflow.png")
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=screenshot, full_page=True, animations="disabled")
    page.get_by_role("button", name="Delete dataset").click()
    expect(
        page.get_by_text("Load the example or upload a CSV, then ask a question.")
    ).to_be_visible()
    assert page.request.get(downloaded.url).status == 404


def press_enter(page: Page, button: Locator):
    expect(button).to_be_enabled()
    button.focus()
    expect(button).to_be_focused()
    page.keyboard.press("Enter")


def test_keyboard_failure_recovery_and_narrow_layout(browser: Browser, address: str):
    page = browser.new_page(viewport={"width": 390, "height": 852})
    try:
        # The navigation can finish before the session returns its CSRF token.
        sessions: list[Route] = []

        def hold_session(route: Route):
            sessions.append(route)

        page.route("**/api/v1/sessions", hold_session)
        with page.expect_request("**/api/v1/sessions"):
            page.goto(address)
        upload = page.get_by_role("button", name="Upload CSV")
        expect(upload).to_be_disabled()
        page.get_by_label("Upload a CSV").set_input_files(
            {
                "name": "broken.csv",
                "mimeType": "text/csv",
                "buffer": b"broken,broken\n1,2\n",
            }
        )
        sessions[0].continue_()
        press_enter(page, upload)
        expect(page.get_by_role("alert")).to_contain_text("nonempty and unique")
        expect(page.get_by_role("alert")).to_be_focused()

        load = page.get_by_role("button", name="Load example")
        press_enter(page, load)
        expect(page.get_by_text("8 rows · 9 columns", exact=False)).to_be_visible()
        expect(page.get_by_role("alert")).to_be_hidden()

        question = page.get_by_label("Analysis question")
        question.fill("Predict revenue")
        run = page.get_by_role("button", name="Run analysis")
        press_enter(page, run)
        expect(
            page.get_by_role("heading", name="Question outside this mode’s scope")
        ).to_be_visible()
        question.fill("How many rows?")
        press_enter(page, run)
        expect(
            page.get_by_role("region", name="Result table 1").get_by_role("cell", name="8")
        ).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    finally:
        page.close()


def test_uploaded_locale_schema_revision_and_inert_cells(page: Page, address: str):
    page.goto(address)
    csv = "id;amount;note\n001;1,25;<strong>customer text</strong>\n002;2,50;=1+1\n"
    page.get_by_label("Upload a CSV").set_input_files(
        {
            "name": "local-sales.csv",
            "mimeType": "text/csv",
            "buffer": csv.encode(),
        }
    )
    page.get_by_role("button", name="Upload CSV").click()
    expect(page.get_by_text("2 rows · 3 columns", exact=False)).to_be_visible()
    page.get_by_text("Raw data preview", exact=True).click()
    preview = page.get_by_role("region", name="Raw data preview")
    expect(preview.get_by_text("<strong>customer text</strong>", exact=True)).to_be_visible()
    expect(preview.locator("strong")).to_have_count(0)
    expect(preview.get_by_text("001", exact=True)).to_be_visible()

    question = page.get_by_label("Analysis question")
    question.fill("Total amount")
    page.get_by_role("button", name="Run analysis").click()
    expect(page.get_by_role("heading", name="More detail needed")).to_be_visible()
    page.get_by_text("Review schema", exact=True).click()
    page.get_by_role("button", name="Use proposed types").click()
    expect(page.get_by_label("amount", exact=True)).to_have_value("decimal")
    page.get_by_role("button", name="Apply schema").click()
    expect(page.get_by_role("alert")).to_contain_text("Some values do not match the schema")
    page.get_by_label("Decimal separator").select_option(",")
    page.get_by_role("button", name="Apply schema").click()
    expect(
        page.get_by_text("The typed view uses the confirmed schema.", exact=False)
    ).to_be_visible()
    page.get_by_role("button", name="Run analysis").click()
    expect(
        page.get_by_role("region", name="Result table 1").get_by_text("3.75", exact=True)
    ).to_be_visible()


def test_large_integer_profile_results_and_download_remain_exact(page: Page, address: str):
    largest = "9223372036854775807"
    total = "18446744073709551614"
    page.goto(address)
    page.get_by_label("Upload a CSV").set_input_files(
        {
            "name": "exact-integers.csv",
            "mimeType": "text/csv",
            "buffer": f'units,memo\n{largest},"literal ""{largest}"""\n{largest},plain\n'.encode(),
        }
    )
    page.get_by_role("button", name="Upload CSV").click()
    expect(page.get_by_text("2 rows · 2 columns", exact=False)).to_be_visible()
    page.get_by_text("Raw data preview", exact=True).click()
    expect(
        page.get_by_role("region", name="Raw data preview").get_by_text(f'literal "{largest}"')
    ).to_be_visible()
    page.get_by_text("Review schema", exact=True).click()
    page.get_by_role("button", name="Use proposed types").click()
    expect(page.get_by_label("units", exact=True)).to_have_value("integer")
    page.get_by_role("button", name="Apply schema").click()
    expect(
        page.get_by_text("The typed view uses the confirmed schema.", exact=False)
    ).to_be_visible()
    page.get_by_text("Column profile and missing values", exact=True).click()
    profile = page.get_by_role("region", name="Schema and missing values")
    expect(profile.get_by_role("cell", name=largest, exact=True)).to_have_count(2)

    page.get_by_label("Analysis question").fill("Total units")
    page.get_by_role("button", name="Run analysis").click()
    result = page.get_by_role("region", name="Result table 1", exact=True)
    expect(result.get_by_role("cell", name=total, exact=True)).to_be_visible()
    with page.expect_download() as exported:
        page.get_by_role("link", name="Download JSON").click()
    document = exported.value.path().read_text()
    assert f'"total": {total}' in document
    assert json.loads(document)["tables"][0]["rows"] == [{"total": int(total)}]
