
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urljoin
import json
import re

URL = "https://www.rhein-neckar-kreis.de/veranstaltungskalender"

OUTPUT = Path("crawler/output/rhein_neckar")
OUTPUT.mkdir(parents=True, exist_ok=True)

MAX_EVENTS = 1000
MAX_PAGES = 100
events = {}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    page.goto(URL, timeout=60000)
    page.wait_for_timeout(3000)

    # Submit historical search
    page.evaluate("""
        () => {
            const from = document.querySelector("#xvon");
            const to = document.querySelector("#xbis");

            from.value = "01.01.2015";
            to.value = "31.12.2027";

            from.form.requestSubmit();
        }
    """)

    page.wait_for_timeout(5000)

    for page_number in range(1, MAX_PAGES + 1):

        links = page.locator("a.details").all()
        previous_count = len(events)

        print(f"\n--- PAGE {page_number} ---")
        print(f"Event links found: {len(links)}")

        for link in links:
            href = link.get_attribute("href")

            if not href:
                continue

            event_url = urljoin(page.url, href)

            match = re.search(r"nodeID=(\d+)", event_url)
            event_id = match.group(1) if match else event_url

            if event_id not in events:
                events[event_id] = {
                    "event_id": event_id,
                    "source": "rhein_neckar",
                    "url": event_url
                }

            if len(events) >= MAX_EVENTS:
                break

        print(f"Unique events collected: {len(events)}")

        if len(events) >= MAX_EVENTS:
            print("Target reached!")
            break

        if len(events) == previous_count:
            print("No new events found.")
            break

        # Find next page using actual pagination links
        next_page = page.locator(
            f'a[href*="/page{page_number + 1}/"]'
        ).first

        if next_page.count() == 0:
            print("No additional pages available.")
            break

        next_url = urljoin(
            page.url,
            next_page.get_attribute("href")
        )

        page.wait_for_timeout(2000)
        page.goto(next_url, timeout=60000)
        page.wait_for_timeout(2000)

    browser.close()

# Save unique event URLs
output_file = OUTPUT / "event_links.jsonl"

with output_file.open("w", encoding="utf-8") as f:
    for event in events.values():
        f.write(json.dumps(event, ensure_ascii=False) + "\n")

print("\n========== CRAWLING SUMMARY ==========")
print("Total unique events:", len(events))
print("Output file:", output_file)
print("Collection completed!")
