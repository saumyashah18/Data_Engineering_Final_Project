import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import async_playwright

BASE_URL = "https://www.heidelberg-marketing.de"
LISTING_URL = f"{BASE_URL}/veranstaltungen"

OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "heidelberg_marketing_events.jsonl"

# Start small. Increase this only after checking the first results.
MAX_EVENTS = 5
DELAY_SECONDS = 2

# These are general website/navigation pages, not individual event pages.
EXCLUDED_PATHS = {
    "/veranstaltungen",
    "/veranstaltungen/veranstaltungskalender",
    "/veranstaltungen/partner-werden",
}


def clean_text(value):
    """Remove repeated whitespace and return clean text."""
    return re.sub(r"\s+", " ", value or "").strip()


def is_event_link(href, text):
    """Keep likely event links from the Heidelberg Marketing events page."""
    if not href or not text:
        return False

    full_url = urljoin(BASE_URL, href)
    parsed = urlparse(full_url)

    if parsed.netloc and "heidelberg-marketing.de" not in parsed.netloc:
        return False

    path = parsed.path.rstrip("/")
    if path in EXCLUDED_PATHS:
        return False

    # Only links below the events section.
    if not path.startswith("/veranstaltungen/"):
        return False

    # Ignore generic links such as FAQ or application pages.
    ignored_words = ["faq", "bewerbung", "partner", "kontakt"]
    if any(word in path.lower() for word in ignored_words):
        return False

    return True


async def get_event_links(page):
    print("Opening Heidelberg Marketing events page...")
    await page.goto(LISTING_URL, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(3000)

    links = await page.locator("a[href]").evaluate_all("""
        anchors => anchors.map(a => {
            const img = a.querySelector("img");
            return {
                text: a.innerText || a.getAttribute("aria-label") || "",
                href: a.href || "",
                image_url: img ? (img.src || img.getAttribute("data-src") || "") : ""
            };
        })
    """)

    events = []
    seen_urls = set()

    for item in links:
        text = clean_text(item["text"])
        url = item["href"].split("#")[0]

        if not is_event_link(url, text):
            continue

        if url in seen_urls:
            continue

        seen_urls.add(url)
        events.append({
            "listing_title": text,
            "url": url,
            "listing_image_url": item["image_url"]
        })

    return events


async def get_event_details(page, event):
    """Open one event page and extract the details available on it."""
    await page.goto(event["url"], wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(1000)

    title = ""
    if await page.locator("h1").count():
        title = clean_text(await page.locator("h1").first.inner_text())

    description = await page.locator(
        'meta[name="description"]'
    ).get_attribute("content")

    image_url = await page.locator(
        'meta[property="og:image"]'
    ).get_attribute("content")

    page_text = clean_text(await page.locator("body").inner_text())

    return {
        "source": "Heidelberg Marketing",
        "source_url": LISTING_URL,
        "title": title or event["listing_title"],
        "listing_title": event["listing_title"],
        "date_text": "",
        "category": "",
        "venue": "",
        "price_text": "",
        "description": clean_text(description),
        "event_url": event["url"],
        "image_url": image_url or event["listing_image_url"],
        "page_text_sample": page_text[:1500],
        "scraped_at": datetime.now(timezone.utc).isoformat()
    }


async def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 Chrome/120 Safari/537.36"
            )
        )

        event_links = await get_event_links(page)

        print(f"Found {len(event_links)} possible event links.")

        if not event_links:
            print(
                "No individual event links were detected. "
                "Do not start a large crawl yet; we need to inspect "
                "the calendar's dynamically loaded content."
            )
            await browser.close()
            return

        selected_events = event_links[:MAX_EVENTS]
        records = []

        for number, event in enumerate(selected_events, start=1):
            print(f"[{number}/{len(selected_events)}] Reading: {event['url']}")

            try:
                record = await get_event_details(page, event)
                records.append(record)
            except Exception as error:
                print(f"Could not read {event['url']}: {error}")

            await asyncio.sleep(DELAY_SECONDS)

        with OUTPUT_FILE.open("w", encoding="utf-8") as file:
            for record in records:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")

        print("\nCrawl finished.")
        print(f"Records saved: {len(records)}")
        print(f"Output file: {OUTPUT_FILE.resolve()}")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())