from playwright.sync_api import sync_playwright

URL = "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page()
    pg.goto(URL)
    pg.wait_for_timeout(5000)
    print(pg.title())
    pg.screenshot(path="test.png")
    b.close()