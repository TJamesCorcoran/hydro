"""Browser smoke test after run_front.sh. Requires Playwright and Chromium."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    page.set_default_timeout(90000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(Path("_CODEX/front/index.html").resolve().as_uri())
    page.wait_for_selector('[data-frame="3-0-12"]')
    assert page.inner_text(".version") == "v" + Path("VERSION").read_text().strip()
    assert "2019 LiDAR" not in page.inner_text("header")
    assert page.locator(".sidebar h2").all_text_contents()[:3] == [
        "NW soil region",
        "NE soil region",
        "Seasonal pond",
    ]
    assert not page.locator(".sidebar details[open]").count()
    page.click("#profilePanel summary")
    page.wait_for_function("document.querySelector('#profile').width>0")
    page.click("#profilePanel summary")
    page.click("#capacityPanel summary")
    assert page.evaluate(
        "results().every(r=>r.length===35 && r[16]===0 && r[17]===0 && r[28]>=0 && r[29]>=0 && r[30]>=0)"
    )
    page.click("#reach")
    assert "Bed" in page.inner_text("#reachNote")
    assert page.evaluate("marker!==null && P.fine.includes(P.lines[3].outlet)")
    assert page.is_checked("#week")
    assert (
        page.locator("#timeTicks span").count() == 29
        and page.locator("#timeTicks .day").count() == 8
    )
    for hour in [73, 168, 72, 12]:
        page.evaluate(f"seek({hour})")
        page.wait_for_selector(f'[data-frame="3-0-{hour}"]')
    assert page.get_attribute("#time", "max") == "168"
    page.uncheck("#week")
    assert page.locator("#timeTicks .day").count() == 4
    page.wait_for_selector('[data-frame="3-0-12"]')
    baseline = page.inner_text("#volume")
    assert page.locator("#options input:checked").count() == 1
    assert page.is_checked("#opt5")
    assert page.locator("#options input").evaluate_all(
        "els=>els.map(e=>e.parentElement.textContent.trim())"
    ) == [
        "Willow Park drain",
        "NW drain",
        "NE drain",
        "North drain",
        "Connector drain",
        "Center forest drain",
        "West drain",
        "SE drain",
    ]
    assert page.locator("#options select:visible").count() == 17
    assert page.input_value("#burial6") == "4" and page.input_value("#size6") == "8"
    page.click("#pin")
    page.select_option("#method3", "bed")
    assert page.locator("#params3 select").evaluate_all("els=>els.map(e=>e.value)") == [
        "8",
        "8",
        "18",
        "6",
        "0.01",
    ]
    layers = set()
    for existing in (True, False):
        for proposed in (True, False):
            page.set_checked("#lines", existing)
            page.set_checked("#planned", proposed)
            layers.add(page.locator("#map").screenshot())
    assert len(layers) == 4
    assert page.inner_text("#volume") == baseline
    page.check("#lines")
    page.check("#planned")
    page.select_option("#burial5", "4")
    page.wait_for_selector('[data-frame="4-0-12"]')
    page.uncheck("#opt5")
    page.wait_for_selector('[data-frame="0-0-12"]')
    page.check("#opt5")
    page.wait_for_selector('[data-frame="4-0-12"]')
    page.click('#rows [data-k="3"]')
    assert page.input_value("#burial5") == "3"
    page.wait_for_selector('[data-frame="3-0-12"]')
    assert [page.input_value(f"#burial{i}") for i in range(5)] == [
        "3",
        "3",
        "2",
        "2",
        "3",
    ]
    assert [page.input_value(f"#size{i}") for i in range(4)] == ["6"] * 4
    assert page.input_value("#link4") == "10"
    page.check("#opt4")
    page.wait_for_selector('[data-frame^="3-0-"]')
    assert page.is_checked("#connector")
    page.uncheck("#connector")
    page.wait_for_selector('[data-frame^="3-0-"]')
    assert page.evaluate("choices[4]") == [3, 0]
    page.uncheck("#opt4")
    page.wait_for_selector('[data-frame="3-0-12"]')
    page.check("#connector")
    page.wait_for_selector('[data-frame^="3-0-"]')
    assert page.evaluate("choices[4]") == [0, 10]
    page.check("#opt4")
    assert page.evaluate("choices[4]") == [3, 10]
    page.wait_for_function("Number(document.querySelector('#time').value) >= 2")
    assert page.get_attribute("#time", "max") == "72"
    page.click("#play")
    page.wait_for_function("Number(document.querySelector('#time').value) >= 4")
    assert "Pause" in page.inner_text("#play")
    page.click("#play")

    page.click('#rows [data-k="0"]')
    page.wait_for_selector('[data-frame^="0-0-"]')
    assert page.evaluate(
        "capacity[0][4]===P.pools['0-3-10'][3] && capacity[0][4]>M.capacity[0][4]"
    )
    page.select_option("#storm", "5")
    page.wait_for_selector('[data-frame^="0-5-"]')
    page.select_option("#link4", "8")
    page.select_option("#burial4", "2")
    page.check("#opt3")
    assert "below ditch floor" in page.inner_text("#advice")
    page.check("#freeOutlet")
    page.wait_for_selector('[data-frame^="0-5-"]')
    assert "Bypass active" in page.inner_text("#outletNote")
    page.uncheck("#freeOutlet")
    page.select_option("#link4", "10")
    page.select_option("#burial4", "3")
    page.select_option("#storm", "0")
    page.check("#opt5")
    page.check("#opt6")
    for i in range(3):
        page.check(f"#opt{i}")
    page.wait_for_function(
        """document.querySelector("#progress").innerText.includes("complete")
                             || document.querySelector("#err").innerText.length>0""",
        timeout=900000,
    )
    assert not page.inner_text("#err"), page.inner_text("#err")
    page.evaluate("seek(12)")
    page.wait_for_selector('[data-frame="3-0-12"]')
    assert page.get_attribute("#time", "max") == "72"
    assert page.evaluate(
        "reference.rows.length===73 && custom.b.every(r=>r.length===35 && r.every(Number.isFinite))"
    )
    assert page.evaluate("custom.b.every(r=>Math.abs(r[9])<0.1)")
    assert page.evaluate("[14,15,16,17].every(i=>custom.b.some(r=>r[i]>0))")
    assert page.evaluate("custom.b.some(r=>r[34]>0) && custom.b.some(r=>r[32]>r[34])")
    assert page.inner_text("#volume") != baseline
    page.uncheck("#opt6")
    page.uncheck("#connector")
    for i in range(5):
        page.uncheck(f"#opt{i}")
    page.wait_for_selector('[data-frame="3-0-12"]')
    assert page.inner_text("#volume") == baseline
    assert not errors, errors
    browser.close()
    print(
        "Verified all seven proposals, cancellation, budgets and baseline restoration"
    )
