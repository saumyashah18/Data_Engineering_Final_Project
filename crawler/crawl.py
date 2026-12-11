
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

from playwright.async_api import async_playwright

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

SOURCE = "City of Heidelberg"
SOURCE_URL = "https://www.heidelberg.de/HD/Leben/veranstaltungskalender.html"

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output" / "city_heidelberg"
OUTPUT_FILE = OUTPUT_DIR / "heidelberg_events.jsonl"

TARGET_EVENTS = 50

FIELDS = [
    "source",
    "source_url",
    "event_url",
    "title",
    "description",
    "start_date",
    "end_date",
    "start_time",
    "end_time",
    "venue",
    "address",
    "city",
    "category",
    "price",
    "booking_url",
    "image_url",
    "scraped_at"
]


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def clean(value):
    if not value:
        return None
    value = re.sub(r"\s+", " ", value).strip()
    return value or None


def parse_date(value):
    if not value:
        return None

    match = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", value)

    if not match:
        return None

    try:
        return datetime.strptime(
            match.group(1), "%d.%m.%Y"
        ).strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_times(value):
    if not value:
        return None, None

    matches = re.findall(
        r"\b\d{1,2}:\d{2}\b", value
    )

    start = matches[0] if len(matches) >= 1 else None
    end = matches[1] if len(matches) >= 2 else None

    return start, end


async def get_text(locator):
    try:
        if await locator.count() > 0:
            return clean(await locator.first.inner_text())
    except Exception:
        pass

    return None


# --------------------------------------------------
# MAIN CRAWLER
# --------------------------------------------------

async def main():

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    records = {}

    print("Opening Heidelberg event calendar...")

    async with async_playwright() as p:

        browser = await p.chromium.launch(headless=True)

        page = await browser.new_page(
            locale="de-DE",
            viewport={"width": 1440, "height": 1000}
        )

        try:
            await page.goto(
                SOURCE_URL,
                wait_until="domcontentloaded",
                timeout=60000
            )

            await page.wait_for_timeout(7000)

            print("Website:", page.url)
            print("Page title:", await page.title())

            # Correct event-card selector from supplied HTML
            try:
                await page.wait_for_selector(
                    "div.zmitemx",
                    timeout=20000
                )
            except Exception:
                print("Event cards were not detected.")

            # Load additional event cards if available
            previous_count = -1
            unchanged_rounds = 0

            for attempt in range(20):

                current_count = await page.locator(
                    "div.zmitemx"
                ).count()

                print(
                    f"Loading events: {current_count}"
                )

                if current_count >= TARGET_EVENTS:
                    break

                if current_count == previous_count:
                    unchanged_rounds += 1
                else:
                    unchanged_rounds = 0

                if unchanged_rounds >= 3:
                    break

                previous_count = current_count

                # Look for a load-more control
                load_more = page.get_by_text(
                    re.compile(
                        r"weitere Veranstaltungen laden",
                        re.IGNORECASE
                    )
                )

                if await load_more.count() > 0:
                    try:
                        await load_more.first.click(
                            timeout=3000
                        )
                        await page.wait_for_timeout(2500)
                        continue
                    except Exception:
                        pass

                # Also support pages that load on scrolling
                await page.evaluate(
                    "window.scrollTo(0, document.body.scrollHeight)"
                )

                await page.wait_for_timeout(2000)

            cards = page.locator("div.zmitemx")
            count = await cards.count()

            print(f"\nFound {count} event cards.")

            if count == 0:
                await page.screenshot(
                    path=str(OUTPUT_DIR / "debug_page.png"),
                    full_page=True
                )

                print("No events found.")
                print("Debug screenshot saved.")
                print("Check the website URL and page content.")
                return

            # --------------------------------------------------
            # EXTRACT EVENT DATA
            # --------------------------------------------------

            for i in range(min(count, TARGET_EVENTS)):

                card = cards.nth(i)

                try:
                    title = await get_text(
                        card.locator(".titel")
                    )

                    category = await get_text(
                        card.locator(".kat")
                    )

                    date_text = await get_text(
                        card.locator(
                            '.zeit [data-item="von"]'
                        )
                    )

                    end_date_text = await get_text(
                        card.locator(
                            '.zeit [data-item="bis"]'
                        )
                    )

                    venue = await get_text(
                        card.locator(
                            '.ort [data-item="location"]'
                        )
                    )

                    time_text = await get_text(
                        card.locator(
                            '.uhr [data-item="zeit"]'
                        )
                    )

                    start_time, end_time = parse_times(
                        time_text
                    )

                    image_url = None

                    image = card.locator("img").first

                    if await image.count() > 0:
                        image_src = await image.get_attribute("src")

                        if image_src:
                            image_url = urljoin(
                                SOURCE_URL,
                                image_src
                            )

                    event_id = None

                    id_element = card.locator(
                        "button.mehr, a.mehr"
                    ).first

                    if await id_element.count() > 0:
                        event_id = await id_element.get_attribute(
                            "value"
                        )

                    if not title:
                        print(f"Skipping card {i + 1}: no title")
                        continue

                    record = {
                        "source": SOURCE,
                        "source_url": SOURCE_URL,
                        "event_url": None,
                        "title": title,
                        "description": None,
                        "start_date": parse_date(date_text),
                        "end_date": parse_date(end_date_text),
                        "start_time": start_time,
                        "end_time": end_time,
                        "venue": venue,
                        "address": None,
                        "city": "Heidelberg",
                        "category": category,
                        "price": None,
                        "booking_url": None,
                        "image_url": image_url,
                        "scraped_at": datetime.now(
                            timezone.utc
                        ).isoformat()
                    }

                    key = event_id or (
                        f"{title}_{record['start_date']}"
                    )

                    records[key] = record

                    print(
                        f"[{len(records)}] Collected: {title}"
                    )

                except Exception as error:
                    print(
                        f"Error processing card {i + 1}: {error}"
                    )

        finally:
            await browser.close()

    # --------------------------------------------------
    # SAVE JSONL OUTPUT
    # --------------------------------------------------

    with OUTPUT_FILE.open(
        "w", encoding="utf-8"
    ) as file:

        for record in records.values():

            ordered_record = {
                field: record.get(field)
                for field in FIELDS
            }

            file.write(
                json.dumps(
                    ordered_record,
                    ensure_ascii=False
                ) + "\n"
            )

    print("\n--------------------------------")
    print("CRAWLING FINISHED")
    print("--------------------------------")
    print(f"Events collected: {len(records)}")
    print(f"Target events: {TARGET_EVENTS}")
    print(f"Output file: {OUTPUT_FILE}")

    if len(records) < TARGET_EVENTS:
        print(
            "WARNING: Fewer than 50 events collected. "
            "More pagination investigation may be needed."
        )


if __name__ == "__main__":
    asyncio.run(main())
