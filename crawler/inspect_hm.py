"""Inspect the Heidelberg Marketing event calendar (one polite page load).
Run from the repo root:  python crawler/inspect_hm.py
"""
import pathlib
import re
import time
from playwright.sync_api import sync_playwright

URL = "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender"
LINK_SEL = "a[href*='/redirect/event/']"
OUT = pathlib.Path("data")
OUT.mkdir(exist_ok=True)

# Climb from an event link up to the element that wraps exactly ONE event (= the card)
CARD_JS = """
(link) => {
  const sel = "a[href*='/redirect/event/']";
  let el = link;
  while (el.parentElement && el.parentElement !== document.body) {
    const hrefs = new Set([...el.parentElement.querySelectorAll(sel)]
                          .map(a => a.getAttribute('href')));
    if (hrefs.size > 1) break;
    el = el.parentElement;
  }
  return el.outerHTML;
}
"""


def dismiss_cookies(page):
    for sel in ["#CybotCookiebotDialogBodyButtonDecline",
                "button:has-text('Ablehnen')",
                "button:has-text('Nur notwendige')"]:
        try:
            page.locator(sel).first.click(timeout=3000)
            print("cookie banner dismissed with:", sel)
            return
        except Exception:
            pass
    print("no cookie button clicked (banner may not be shown)")


def event_hrefs(page):
    return page.eval_on_selector_all(
        LINK_SEL, "els => [...new Set(els.map(e => e.getAttribute('href')))]")


def load_events(page, retries=3):
    for attempt in range(1, retries + 1):
        page.goto(URL, wait_until="domcontentloaded")
        dismiss_cookies(page)
        try:
            page.wait_for_selector(LINK_SEL, timeout=30000)
            page.wait_for_timeout(3000)
            return True
        except Exception:
            print(f"attempt {attempt}: no event links yet, waiting 20 s and retrying")
            time.sleep(20)
    return False


def main():
    failed = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent="DE1-student-project (contact: your@email.com)",
            locale="de-DE",
            viewport={"width": 1400, "height": 1000})
        page.on("response",
                lambda r: failed.append((r.status, r.url[:140])) if r.status >= 400 else None)

        ok = load_events(page)
        print("events loaded:", ok)
        if not ok:
            print("HTTP errors seen:")
            for status, url in failed[:10]:
                print("  ", status, url)
            page.screenshot(path=str(OUT / "page_failed.png"), full_page=True)
            browser.close()
            return

        first = event_hrefs(page)
        print("unique events on first load:", len(first))

        # Save the HTML of up to 3 different cards
        samples, seen = [], set()
        links = page.locator(LINK_SEL)
        for i in range(links.count()):
            href = links.nth(i).get_attribute("href")
            if href in seen:
                continue
            seen.add(href)
            samples.append(links.nth(i).evaluate(CARD_JS))
            if len(samples) == 3:
                break
        (OUT / "card_samples.html").write_text(
            "\n\n<!-- ---- NEXT CARD ---- -->\n\n".join(samples), encoding="utf-8")
        print("saved", len(samples), "card samples to data/card_samples.html")

        # How do more events load? 1) scroll   2) a 'load more' style button
        page.mouse.wheel(0, 20000)
        page.wait_for_timeout(4000)
        after_scroll = event_hrefs(page)
        print("after scrolling:", len(after_scroll), "events")

        buttons = [t.strip() for t in page.locator("button").all_inner_texts() if t.strip()]
        print("buttons on page:", buttons[:20])

        more = page.get_by_role(
            "button", name=re.compile(r"mehr|weitere|laden|more", re.I))
        if more.count():
            print("clicking button:", more.first.inner_text().strip())
            try:
                more.first.click(timeout=5000)
                page.wait_for_timeout(5000)
                print("after clicking:", len(event_hrefs(page)), "events")
            except Exception as e:
                print("click failed:", e)
        else:
            print("no 'load more' button found")

        page_links = [t.strip() for t in page.locator("a").all_inner_texts()
                      if re.fullmatch(r"\d{1,3}|›|»|weiter|Weiter", t.strip())]
        print("pagination-like links:", page_links[:15])

        print("HTTP errors seen:", failed[:10])
        page.screenshot(path=str(OUT / "page.png"), full_page=True)
        (OUT / "page.html").write_text(page.content(), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()