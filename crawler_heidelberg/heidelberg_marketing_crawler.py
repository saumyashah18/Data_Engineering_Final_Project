import json
import re
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

SOURCE = "Heidelberg Marketing"
SOURCE_URL = "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender"
LISTING_URL = "https://www.heidelberg-marketing.de/veranstaltungen"

OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "heidelberg_marketing_events.jsonl"


def clean_text(value):
    if not value:
        return None
    return re.sub(r"\s+", " ", value).strip() or None


def optional_meta(page, selector, attribute="content"):
    # Read metadata only if it exists. Never wait for a missing meta tag.
    return page.locator("body").evaluate(
        """(body, selector, attribute) => {
            const element = document.querySelector(selector);
            return element ? element.getAttribute(attribute) : null;
        }""",
        selector,
        attribute
    )


def get_event_links(page):
    page.goto(
        LISTING_URL,
        wait_until="domcontentloaded",
        timeout=60000
    )
    page.wait_for_timeout(2000)

    links = page.locator("a[href]").evaluate_all(
        """anchors => anchors.map(a => ({
            href: a.href,
            text: (a.innerText || a.textContent || '').trim()
        }))"""
    )

    event_links = {}
    for item in links:
        url = item["href"].split("#")[0].split("?")[0]
        parsed = urlparse(url)

        if parsed.netloc not in (
            "www.heidelberg-marketing.de",
            "heidelberg-marketing.de"
        ):
            continue

        # Keep individual event pages, not the listing page itself.
        if not re.match(r"^/veranstaltungen/[^/]+/?$", parsed.path):
            continue

        if any(word in parsed.path.lower() for word in (
            "bewerbungsformulare", "partner-werden"
        )):
            continue

        event_links[url] = clean_text(item["text"])

    return event_links


def extract_event(page, event_url, link_text):
    page.goto(
        event_url,
        wait_until="domcontentloaded",
        timeout=60000
    )
    page.wait_for_timeout(1500)

    # Read the visible page content.
    body_text = page.locator("body").inner_text(timeout=15000)

    # Extract the title from H1, with fallbacks.
    title = page.locator("h1").first.text_content(timeout=10000) \
        if page.locator("h1").count() else None

    title = clean_text(title)

    if not title:
        title = clean_text(page.title()) or link_text

    # Metadata is optional; the crawler must continue if it is missing.
    description = (
        optional_meta(page, 'meta[name="description"]')
        or optional_meta(page, 'meta[property="og:description"]')
    )

    description = clean_text(description)

    # Fallback: use visible page text if no description metadata exists.
    if not description:
        description = clean_text(body_text[:1200])

    # Extract image URL if available.
    image_url = optional_meta(
        page, 'meta[property="og:image"]'
    )

    if image_url:
        image_url = urljoin(event_url, image_url)

    # Try to find a date in German numeric format.
    date_match = re.search(
        r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b",
        body_text
    )

    start_date = None
    if date_match:
        day, month, year = date_match.groups()
        start_date = f"{year}-{int(month):02d}-{int(day):02d}"

    # Try to find a time such as 18.00 or 18:00.
    time_match = re.search(
        r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b",
        body_text
    )
    start_time = None
    if time_match:
        start_time = (
            f"{int(time_match.group(1)):02d}:"
            f"{time_match.group(2)}"
        )

    record = {
        "source": SOURCE,
        "source_url": SOURCE_URL,
        "event_url": event_url,
        "title": title,
        "description": description,
        "start_date": start_date,
        "end_date": None,
        "start_time": start_time,
        "end_time": None,
        "venue": None,
        "address": None,
        "city": "Heidelberg",
        "category": None,
        "price": None,
        "booking_url": None,
        "image_url": image_url,
        "scraped_at": datetime.now().astimezone().isoformat(
            timespec="seconds"
        )
    }

    return record


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    records = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(
            locale="de-DE",
            ignore_https_errors=True
        )

        print("Opening Heidelberg Marketing event listing...")
        event_links = get_event_links(page)

        print(f"Found {len(event_links)} event links.")

        for number, (url, link_text) in enumerate(
            event_links.items(), start=1
        ):
            print(f"\n[{number}/{len(event_links)}] Reading: {url}")

            try:
                record = extract_event(page, url, link_text)

                if record["title"] or record["description"]:
                    records.append(record)
                    print("Saved:", record["title"])
                else:
                    print("Skipped: no usable title or page text.")

            except Exception as error:
                print("Could not read this event:", error)

        browser.close()

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

    print("\nCrawl finished.")
    print("Records saved:", len(records))
    print("Output file:", OUTPUT_FILE.resolve())


if __name__ == "__main__":
    main()