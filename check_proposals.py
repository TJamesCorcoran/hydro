"""Browser smoke test after run_front.sh. Requires Playwright and Chromium."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(Path("_CODEX/front/index.html").resolve().as_uri())
    page.wait_for_selector('[data-frame="3-0-12"]')
    baseline = page.inner_text("#volume")
    assert page.locator("#options input:checked").count() == 0
    assert [page.input_value(f"#burial{i}") for i in range(5)] == [
        "3",
        "3",
        "2",
        "2",
        "3",
    ]
    assert [page.input_value(f"#size{i}") for i in range(5)] == ["6"] * 4 + ["10"]
    page.check("#opt4")
    page.wait_for_selector('[data-frame="3-0-0"]')
    assert "Connector included" in page.inner_text("#advice")
    page.click('#limits [data-k="0"]')
    page.wait_for_selector('[data-frame="0-0-0"]')
    assert "29,933" in page.inner_text("#rows")
    page.select_option("#storm", "5")
    page.wait_for_selector('[data-frame="0-5-0"]')
    page.locator("summary").first.click()
    page.select_option("#size4", "8")
    page.select_option("#burial4", "2")
    page.check("#opt3")
    assert "below ditch floor" in page.inner_text("#advice")
    page.select_option("#size4", "10")
    page.select_option("#burial4", "3")
    page.select_option("#storm", "0")
    page.click('#limits [data-k="3"]')
    for i in range(3):
        page.check(f"#opt{i}")
    page.wait_for_function(
        """document.querySelector("#progress").innerText.includes("complete")
                             || document.querySelector("#err").innerText.length>0""",
        timeout=420000,
    )
    assert not page.inner_text("#err"), page.inner_text("#err")
    assert page.input_value("#time") == "12"
    assert page.get_attribute("#time", "max") == "72"
    assert page.evaluate("custom.b.every(r=>Math.abs(r[9])<0.1)")
    assert page.evaluate("[14,15,16,17].every(i=>custom.b.some(r=>r[i]>0))")
    assert page.inner_text("#volume") != baseline
    for i in range(5):
        page.uncheck(f"#opt{i}")
    page.wait_for_selector('[data-frame="3-0-12"]')
    assert page.inner_text("#volume") == baseline
    assert not errors, errors
    browser.close()
    print("Verified all five proposals, cancellation, budgets and baseline restoration")
