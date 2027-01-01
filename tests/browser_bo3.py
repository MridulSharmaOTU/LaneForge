"""Optional offline Playwright test. Pass the path to a match review.html."""

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from tests.test_review_html import payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("viewer", type=Path)
    source = parser.parse_args().viewer.read_text(encoding="utf-8")
    games = payload(source)["games"]
    errors = []
    with sync_playwright() as api, TemporaryDirectory() as out:
        browser = api.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))

        def offline(route):
            if route.request.url == "https://review.invalid/":
                route.fulfill(content_type="text/html; charset=utf-8", body=source)
            else:
                errors.append(route.request.url)
                route.abort()

        page.route("**/*", offline)
        page.goto("https://review.invalid/")
        page.wait_for_selector("#seriesScore")
        page.set_default_timeout(7000)

        def click(selector):
            page.eval_on_selector(selector, "el=>el.click()")

        def seek(step):
            page.eval_on_selector("#position", "(el,x)=>{el.value=x;el.dispatchEvent(new Event('input'))}", step)

        def text(selector):
            return page.locator(selector).text_content().strip()

        for i, game in enumerate(games):
            m = game["match"]
            n = m["number"]
            order = [m["starter"], 1 - m["starter"]]
            names = [p["legend"].split(",")[0] for p in game["frames"][0]["state"]["players"]]
            wins = [m["score"][p] for p in order]
            if n == 1:
                click("#game")
                if page.locator("#starters").count():
                    page.get_by_role("button", name=names[0], exact=True).click()
                click(f'#matches [data-game="{i}"]')
            else:
                click(f'#gameSteps [data-game="{i}"]')
            assert text("#game strong") == " vs ".join(names)
            assert text("#seriesScore strong") == f"{wins[0]} – {wins[1]}"
            assert page.locator("#gameSteps button").count() == max(2, n)
            click("#series .prep")
            chooser = order.index(m["chooser"])
            assert text("#prepSummary p:first-child").startswith(names[chooser])
            assert ("second" if chooser else "first") in text("#prepSummary p:first-child")
            for seat, stable in enumerate(order):
                block = f".prepseat.p{seat}"
                assert m["fields"][stable] in text(block)
                for name in m["seen"][stable]:
                    assert name in text(block)
                for direction, style in (("in", "incoming"), ("out", "outgoing")):
                    for card, count in m["swaps"][stable][direction].items():
                        assert f"{count} × {card}" in text(f"{block} .{style}")
            if m.get("choices"):
                click("#setupLog summary")
                rows = page.locator("#setupLog li")
                assert rows.count() == len(m["choices"])
                for j, row in enumerate(m["choices"]):
                    assert rows.nth(j).locator(".seat").text_content() == names[order.index(row["player"])]
            click('[data-cmd="close"]')
            seek(1)
            estimate = game["frames"][1].get("evaluation")
            if estimate:
                assert text("#modelEstimate .seat") == names[estimate["actor"]]
                assert "Uncalibrated" in text("#modelEstimate")
            seek(len(game["frames"]) - 1)
            wins[game["winner"]] += 1
            assert text("#seriesScore strong") == f"{wins[0]} – {wins[1]}"
            assert (text("#seriesScore .cap") == "Final") == (2 in wins)
            assert page.locator("#gameSteps button").count() == (3 if n == 3 or wins == [1, 1] else 2)

        page.set_viewport_size({"width": 390, "height": 844})
        seek(1)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.click(".prep")
        assert page.evaluate("document.querySelector('#inside').scrollWidth<=innerWidth")
        page.click('[data-cmd="flagSetup"]')
        page.fill("#note", "Check the starter")
        page.click("#flagform button[type=submit]")
        page.click("#flags")
        with page.expect_download() as saved:
            page.click('[data-cmd="export"]')
        path = Path(out) / "flags.json"
        saved.value.save_as(path)
        flag, = json.loads(path.read_text(encoding="utf-8"))["flags"]
        assert flag["matchContext"] == games[-1]["match"] and flag["decision"] == 0
        assert not errors, errors
        browser.close()
    print(f"Checked match navigation, scores, seat mapping and setup flags across {len(games)} games.")


if __name__ == "__main__":
    main()
