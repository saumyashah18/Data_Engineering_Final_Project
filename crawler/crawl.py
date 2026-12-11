
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from playwright.async_api import async_playwright

SOURCE = "City of Heidelberg"
SOURCE_URL = "https://www.heidelberg.de/HD/Leben/Veranstaltungskalender.html"

OUTPUT_DIR = Path("output/city_heidelberg")
OUTPUT_FILE = OUTPUT_DIR / "heidelberg_events.jsonl"

FIELDS = [
    "source", "source_url", "event_url", "title", "description",
    "start_date", "end_date", "start_time", "end_time", "venue",
    "address", "city", "category", "price", "booking_url",
    "image_url", "scraped_at"
]


def clean(value):
    return value.strip() if value else None


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%A, %d.%m.%Y").strftime("%Y-%m-%d")
    except ValueError:
        try:
            return datetime.strptime(value.strip(), "%d.%m.%Y").strftime("%Y-%m-%d")
        except ValueError:
            return None


def parse_time(value):
    if not value:
        return None, None

    value = value.strip().replace(".", ":")
    match = re.match(r"^(\d{1,2}:\d{2})(?:\s*[-–]\s*(\d{1,2}:\d{2}))?$", value)

    if not match:
        return None, None

    return match.group(1), match.group(2)


async def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    records = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            locale="de-DE",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
        )

        print("Opening Heidelberg event calendar...")
        await page.goto(SOURCE_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)

        cards = page.locator(".zmitemx")
        count = await cards.count()
        print(f"Found {count} event cards.")

        for i in range(count):
            card = cards.nth(i)

            try:
                title = clean(await card.locator(".titel").inner_text())
                category = clean(await card.locator(".kat").inner_text())

                date_text = await card.locator(
                    '.zeit [data-item="von"]'
                ).inner_text() if await card.locator(
                    '.zeit [data-item="von"]'
                ).count() else None

                venue = await card.locator(
                    '.ort [data-item="location"]'
                ).inner_text() if await card.locator(
                    '.ort [data-item="location"]'
                ).count() else None

                time_text = await card.locator(
                    '.uhr [data-item="zeit"]'
                ).inner_text() if await card.locator(
                    '.uhr [data-item="zeit"]'
                ).count() else None

                image_url = None
                image = card.locator(".zmimage img")
                if await image.count():
                    image_src = await image.first.get_attribute("src")
                    if image_src:
                        image_url = urljoin(SOURCE_URL, image_src)

                start_time, end_time = parse_time(time_text)

                event_id = await card.locator(
                    "button.mehr"
                ).get_attribute("value") if await card.locator(
                    "button.mehr"
                ).count() else None

                event_url = None

                record = {
                    "source": SOURCE,
                    "source_url": SOURCE_URL,
                    "event_url": event_url,
                    "title": title,
                    "description": None,
                    "start_date": parse_date(date_text),
                    "end_date": None,
                    "start_time": start_time,
                    "end_time": end_time,
                    "venue": clean(venue),
                    "address": None,
                    "city": "Heidelberg",
                    "category": category,
                    "price": None,
                    "booking_url": None,
                    "image_url": image_url,
                    "scraped_at": datetime.now().astimezone().isoformat()
                }

                if title:
                    key = event_id or f"{title}_{date_text}"
                    records[key] = record
                    print(f"[{i + 1}/{count}] Collected: {title}")

            except Exception as error:
                print(f"Error processing card {i + 1}: {error}")

        await browser.close()

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        for record in records.values():
            ordered_record = {field: record.get(field) for field in FIELDS}
            file.write(json.dumps(ordered_record, ensure_ascii=False) + "\n")

    print(f"\nFinished! Saved {len(records)} events.")
    print(f"Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
