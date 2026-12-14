
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urljoin
import json
import re

URL = "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender"

OUTPUT = Path("crawler/output/heidelberg_marketing")
OUTPUT.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT / "event_links.jsonl"

MAX_EVENTS = 1000
MAX_PAGES = 300

SELECTOR = 'a[href*="/redirect/event/"]'

events = {}

# Load existing records
if OUTPUT_FILE.exists():
    with OUTPUT_FILE.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                record = json.loads(line)
                events[record["event_id"]] = record

print("Previously saved events:", len(events))

with sync_playwright() as p:

    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    response = page.goto(URL, timeout=60000)

    if not response or response.status != 200:
        browser.close()
        raise RuntimeError("Website request failed")

    page.wait_for_timeout(5000)

    cookie = page.locator(
        "#CybotCookiebotDialogBodyButtonDecline"
    )

    if cookie.is_visible():
        cookie.click()

    page.wait_for_timeout(2000)

    with OUTPUT_FILE.open("a", encoding="utf-8") as out:

        for page_number in range(1, MAX_PAGES + 1):

            if len(events) >= MAX_EVENTS:
                break

            links = page.locator(SELECTOR).all()
            previous_count = len(events)

            print(f"\n--- PAGE {page_number} ---")
            print("Event links found:", len(links))

            for link in links:

                href = link.get_attribute("href")

                if not href:
                    continue

                event_url = urljoin(page.url, href)

                match = re.search(
                    r"/redirect/event/([^/]+)",
                    event_url
                )

                if not match:
                    continue

                event_id = match.group(1)

                if event_id in events:
                    continue

                record = {
                    "event_id": event_id,
                    "source": "heidelberg_marketing",
                    "url": event_url
                }

                events[event_id] = record

                out.write(
                    json.dumps(record, ensure_ascii=False)
                    + "\n"
                )

                out.flush()

                if len(events) >= MAX_EVENTS:
                    break

            print("New events:", len(events) - previous_count)
            print("Total unique events:", len(events))

            if len(events) >= MAX_EVENTS:
                print("Target reached!")
                break

            next_number = page_number + 1

            next_button = page.get_by_role(
                "button",
                name=str(next_number),
                exact=True
            ).first

            if not next_button.count():
                print("Next numbered page unavailable.")
                break

            old_links = page.locator(SELECTOR).evaluate_all(
                "els => els.map(e => e.getAttribute('href'))"
            )

            page.wait_for_timeout(3000)

            next_button.scroll_into_view_if_needed()
            next_button.click()

            # Wait using the successful pagination test method
            page.wait_for_timeout(10000)

            new_links = page.locator(SELECTOR).evaluate_all(
                "els => els.map(e => e.getAttribute('href'))"
            )

            new_count = len(set(new_links) - set(old_links))

            print("New URLs on next page:", new_count)

            if not new_links or new_count == 0:
                print("Pagination did not update. Stopping.")
                break

            print("Pagination successful!")

    browser.close()

print("\n========== CRAWLING SUMMARY ==========")
print("Total unique events:", len(events))
print("Output file:", OUTPUT_FILE)
print("Collection completed!")
