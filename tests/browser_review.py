"""Optional end-to-end test. Requires Playwright and Chromium, no server."""

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from game.review_html import build
from tests.test_review_html import payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--built", type=Path, help="Test a previously built offline viewer")
    args = parser.parse_args()
    page = args.built.read_text(encoding="utf-8") if args.built else build()
    data = payload(page)
    games = data["games"]
    assert len(games) == 30
    names = [[x["legend"].split(",")[0] for x in g["frames"][0]["state"]["players"]] for g in games]
    pairs = [" vs ".join(pair) for pair in names]
    assert len(set(pairs)) == 30
    starters = list(dict.fromkeys(a for a, _ in names))
    assert len(starters) == 6
    errors = []
    with sync_playwright() as api, TemporaryDirectory() as out:
        browser = api.chromium.launch(executable_path=shutil.which("chromium"))
        p = browser.new_page(viewport={"width": 1440, "height": 900})
        p.on("pageerror", lambda error: errors.append(str(error)))
        p.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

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
        p.set_default_timeout(7000)
        p.wait_for_selector("#game strong")
        step = lambda: int(p.locator("#position").input_value())
        cmd = lambda c: p.locator(f'button[data-cmd="{c}"]:visible').last.click()
        close = lambda: p.keyboard.press("Escape")
        text = lambda selector: p.locator(selector).inner_text()

        def choose(i):
            cmd("games")
            assert p.locator("#starters button").count() == 6
            p.click(f'#starters [data-starter="{starters.index(names[i][0])}"]')
            assert p.locator("#matches button").count() == 5
            p.click(f'#inside [data-game="{i}"]')
            assert text("#game strong") == pairs[i]
            assert step() == 0 and p.locator('[data-piece="Champion"]').count() == 2

        def seek(n):
            p.eval_on_selector("#position", "(x,n)=>{x.value=n;x.dispatchEvent(new Event('input'))}", n)

        first = games[0]
        frames = first["frames"]
        assert step() == data["start"], (step(), errors, text("#context"))
        assert text("#game strong") == pairs[0]
        p.click("#reverse")
        assert text("#game strong") == " vs ".join(reversed(names[0]))
        p.click("#reverse")
        assert text("#game strong") == pairs[0]
        cmd("checks")
        check_label = (f"{len(first['warnings'])} decisions to check" if first["warnings"] else
                       f"No warnings in {len(frames)-1} decisions")
        assert check_label in text("#inside")
        close()
        at = next(n for n, f in enumerate(frames) if f["state"]["chain"] and f["action"].get("card"))
        seek(at)
        cmd("chain")
        assert frames[at]["state"]["chain"][-1]["name"] in text("#inside")
        close()
        p.locator('[data-tab="inspector"]').click()
        assert str(len(frames[at]["legal"])) + " legal option" in text("#inspect")
        cmd("before")
        assert step() == at and "Before" in text("#context")
        cmd("after")
        assert "Before" not in text("#context")
        p.locator(".base.p0 [data-section=deck]").click()
        assert "Bottom" in text("#inside")
        p.locator("#sectionNav [data-section=runes]").click()
        assert "rune deck" in text("#inside").lower()
        close()
        p.locator("[data-field='0']").click()
        assert frames[0]["state"]["fields"][0]["name"] in text("#modal")
        close()
        p.keyboard.press("f")
        note = "Recheck <after payment> & response"
        p.fill("#note", note)
        p.click("#flagform button[type=submit]")
        p.reload()
        p.wait_for_selector("#game strong")
        cmd("flags")
        assert note in text("#inside")
        with p.expect_download() as saved:
            cmd("export")
        path = Path(out) / "notes.json"
        saved.value.save_as(path)
        report, = json.loads(path.read_text())["flags"]
        assert report["note"] == note and report["decision"] == len(report["indices"]) == at
        assert report["match"] == pairs[0] and report["action"] == frames[at]["action"]
        assert report["before"] == frames[at-1]["state"] and report["after"] == frames[at]["state"]
        p.locator("#inside [data-game]").click()
        cmd("flag")
        cmd("remove")
        assert text("#flags b") == "0"
        cmd("prev")
        assert step() == at-1
        cmd("next")
        assert step() == at
        cmd("moments")
        moment = next(iter(first["landmarks"]))
        p.locator(f'#inside [data-go="{moment}"]').first.click()
        assert step() == int(moment)
        seek(next(n for n, f in enumerate(frames) if f["state"]["units"]))
        p.locator("#board .unit").first.click()
        assert "current Might" in text("#inside")
        close()
        cmd("home")
        cmd("play")
        p.wait_for_function("Number(document.querySelector('#position').value)>0")
        cmd("play")
        cmd("nextturn")
        assert step() == 2
        for i, game in enumerate(games):
            choose(i)
            for j, site in enumerate(game["frames"][0]["state"]["fields"]):
                assert site["name"] in text(f"[data-field='{j}'] b")
            if set(names[i]) == {"Master Yi", "Miss Fortune"}:
                assert "Climb (1)" in text("#board") and "Climb (2)" in text("#board")
                assert "/ 10" in text(".base.p0 .score")
            p.select_option("#filter", "score")
            assert p.locator("#rows .entry").count() > 1
            # Scrub every decision, comparing rendered unit identity, location,
            # current Might, selected log entry and both battlefield slots.
            boards = [[[u["id"], u["location"], u["might"]] for u in f["state"]["units"]]
                      for f in game["frames"]]
            result = p.evaluate("""boards => {
              const pos = document.querySelector('#position');
              for (const [n,units] of boards.entries()) {
                pos.value=n;
                pos.dispatchEvent(new Event('input'));
                const pieces = Array.from(document.querySelectorAll('#board .unit'));
                if (pieces.length!==units.length) return 'unit count at '+n;
                for(const [id,where,might] of units) {
                  const el=pieces.find(x=>+x.dataset.id===id);
                  if(!el || +el.querySelector('.might').innerText!==might) return 'piece at '+n;
                  const field=el.closest('.field');
                  if((field?+field.querySelector('[data-field]').dataset.field:-1)!==where) return 'location at '+n;
                }
                if (document.querySelector('#rows .current')?.dataset.go!==String(n)) return 'log at '+n;
                if (document.querySelectorAll('#board .field').length!==2) return 'fields at '+n;
              }
              return 'ok';
            }""", boards)
            assert result == "ok", (pairs[i], result)
            assert step() == len(boards) - 1
            # Flex layout can separate the player name and verb with a newline.
            status = " ".join(text("#context .phase").split())
            assert status == names[i][game["winner"]] + " wins", (pairs[i], status)
        p.set_viewport_size({"width": 390, "height": 844})
        choose(0)
        cmd("moments")
        p.locator(f'#inside [data-go="{moment}"]').first.click()
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors, errors
        browser.close()
    count = sum(len(g["frames"])-1 for g in games)
    print(f"Verified all {count} decisions across {len(games)} matchups and the flag export workflow.")


if __name__ == "__main__":
    main()
