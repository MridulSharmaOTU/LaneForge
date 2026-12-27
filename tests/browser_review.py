"""Optional end-to-end test. Requires Playwright and Chromium, no server."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from game.review_html import build


def main():
    page = build(start=91)
    errors = []
    with sync_playwright() as api, TemporaryDirectory() as out:
        browser = api.chromium.launch(executable_path=shutil.which("chromium"))
        p = browser.new_page(viewport={"width": 1440, "height": 900})
        p.on("pageerror", lambda error: errors.append(str(error)))
        # Serve the bytes directly in memory, including on reload. Reject
        # requests for fonts, scripts, graphics, or other external content.
        def offline(route):
            if route.request.url == "https://review.invalid/":
                route.fulfill(content_type="text/html; charset=utf-8", body=page)
            else:
                errors.append(route.request.url)
                route.abort()
        p.route("**/*", offline)
        p.goto("https://review.invalid/")
        p.set_default_timeout(5000)
        step = lambda: int(p.locator("#position").input_value())
        cmd = lambda c: p.locator(f'button[data-cmd="{c}"]:visible').last.click()
        close = lambda: p.keyboard.press("Escape")
        text = lambda selector: p.locator(selector).inner_text()
        assert step() == 91, (step(), errors, text("#context"))
        assert p.locator(".field .unit").count() == 7
        assert "Grove" in text("#board")
        cmd("checks")
        assert "No warnings in 127 decisions" in text("#inside")
        close()
        cmd("chain")
        assert "Dune Drake" in text("#inside") and "Discipline" in text("#inside")
        close()
        p.locator('[data-tab="inspector"]').click()
        assert "10 legal options" in text("#inspect")
        cmd("before")
        assert step() == 91 and "Before" in text("#context")
        assert "8 / 10" in text(".base.p0")
        cmd("after")
        assert "6 / 10" in text(".base.p0")
        p.locator(".base.p0 .unit").first.click()
        assert "current Might" in text("#inside")
        close()
        p.locator(".base.p0 [data-section=deck]").click()
        assert "Bottom" in text("#inside")
        p.locator("#sectionNav [data-section=runes]").click()
        assert "rune deck" in text("#inside").lower()
        close()
        p.locator("[data-field='0']").click()
        assert "When you hold" in text("#inside")
        close()
        p.keyboard.press("f")
        note = "Recheck #91 <after payment> & response"
        p.fill("#note", note)
        p.click("#flagform button[type=submit]")
        p.reload()
        cmd("flags")
        assert note in text("#inside")
        with p.expect_download() as saved:
            cmd("export")
        path = Path(out) / "notes.json"
        saved.value.save_as(path)
        report, = json.loads(path.read_text())["flags"]
        assert report["note"] == note and report["decision"] == len(report["indices"]) == 91
        assert report["action"]["card"] == "Discipline"
        assert len(report["before"]["chain"]) == 1 and len(report["after"]["chain"]) == 2
        p.locator("#inside [data-game]").click()
        cmd("flag")
        cmd("remove")
        assert text("#flags b") == "0"
        cmd("prev")
        assert step() == 90
        cmd("next")
        assert step() == 91
        cmd("moments")
        p.locator("#inside [data-go='101']").first.click()
        p.keyboard.press("ArrowRight")
        assert step() == 102
        p.keyboard.press("i")
        assert "Simultaneous combat damage" in text("#inspect")
        cmd("home")
        assert step() == 0 and p.locator('[data-piece="Champion"]').count() == 2
        cmd("play")
        p.wait_for_function("Number(document.querySelector('#position').value)>0")
        cmd("play")
        cmd("nextturn")
        assert step() == 2
        for i, count in enumerate((127, 123, 289)):
            cmd("games")
            p.click(f'#inside [data-game="{i}"]')
            assert step() == 0
            p.select_option("#filter", "score")
            assert p.locator("#rows .entry").count() > 1
            # Scrub every decision. Check the actual rendered board and
            # event log against the verified frame rather than sampling.
            result = p.evaluate("""() => {
              const games = JSON.parse(document.querySelector('#replays').textContent).games;
              const pos = document.querySelector('#position');
              const game = games.find(x=>x.frames.length-1===Number(pos.max));
              for (const [n,f] of game.frames.entries()) {
                pos.value=n;
                pos.dispatchEvent(new Event('input'));
                const pieces = Array.from(document.querySelectorAll('#board .unit')).map(x=>+x.dataset.id);
                if (pieces.length!==f.state.units.length || f.state.units.some(u=>!pieces.includes(u.id))) return 'units at '+n;
                if (document.querySelector('#rows .current')?.dataset.go!==String(n)) return 'log at '+n;
                if (document.querySelectorAll('#board .field').length!==2) return 'fields at '+n;
              }
              return 'ok';
            }""")
            assert result == "ok", result
            assert step() == count and "wins" in text("#context")
        p.set_viewport_size({"width": 390, "height": 844})
        cmd("games")
        p.click('#inside [data-game="0"]')
        cmd("moments")
        p.click('#inside [data-go="91"]')
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors, errors
        browser.close()
    print("Verified all 539 decisions across three games and the flag export workflow.")


if __name__ == "__main__":
    main()
