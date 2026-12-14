
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urljoin
from datetime import datetime, timezone
import unicodedata
import json
import re

SOURCE = "Rhein-Neckar-Kreis"
SOURCE_URL = "https://www.rhein-neckar-kreis.de/veranstaltungskalender"

OUTPUT = Path("crawler/output/rhein_neckar")
OUTPUT.mkdir(parents=True, exist_ok=True)

INPUT_FILE = OUTPUT / "event_links.jsonl"
output_file = OUTPUT / "event_links_extended.jsonl"
ERROR_FILE = OUTPUT / "errors.jsonl"

# Test the improved scraper with 25 events
MAX_EVENTS = 472

with INPUT_FILE.open(encoding="utf-8") as f:
    events = [json.loads(line) for line in f if line.strip()]


def get_text(container, selector):
    element = container.locator(selector).first

    if element.count():
        value = element.inner_text().strip()
        return unicodedata.normalize("NFC", value) or None

    return None


def get_attribute(container, selector, attribute):
    element = container.locator(selector).first

    if element.count():
        return element.get_attribute(attribute)

    return None


def get_date(value):
    match = re.search(r"\d{4}-\d{2}-\d{2}", value or "")
    return match.group() if match else None


def get_times(value):
    pattern = (
        r"\b([01]?\d|2[0-3]):([0-5]\d)\b"
        r"|\b([01]?\d|2[0-3])\s*Uhr\b"
    )

    matches = re.findall(pattern, value or "")
    times = []

    for hour, minute, whole_hour in matches:
        if whole_hour:
            times.append(f"{int(whole_hour):02d}:00")
        else:
            times.append(f"{int(hour):02d}:{minute}")

    start = times[0] if times else None
    end = times[1] if len(times) > 1 else None

    return start, end


def get_location(detail, description):

    venue = get_text(detail, ".zmOrt .organization")
    street = get_text(detail, ".zmOrt .street-address")
    postal = get_text(detail, ".zmOrt .postal-code")
    city = get_text(detail, ".zmOrt .locality")

    # Fallback for addresses inside the description
    if not city and description:

        match = re.search(
            r"Veranstaltungsort\s*:\s*"
            r"([^\n]+)\n\s*(\d{5})\s+([^\n]+)",
            description,
            re.IGNORECASE
        )

        if match:
            street = street or match.group(1).strip()
            postal = postal or match.group(2).strip()
            city = match.group(3).strip()

    address = ", ".join(
        part for part in [
            street,
            " ".join(
                part for part in [postal, city] if part
            )
        ] if part
    ) or None

    return venue, address, city


def get_price(description):

    text = description or ""

    # Extract explicitly stated admission prices
    match = re.search(
        r"(?:Eintritt|Eintrittspreis|Ticketpreis)"
        r"\s*:?\s*(\d+(?:[.,]\d{1,2})?)"
        r"\s*(?:€|Euro)",
        text,
        re.IGNORECASE
    )

    if match:
        return float(match.group(1).replace(",", "."))

    # Explicitly free admission
    if re.search(
        r"\b(?:Eintritt frei|freier Eintritt|"
        r"Eintritt ist frei)\b",
        text,
        re.IGNORECASE
    ):
        return 0.0

    return None


def get_booking_url(detail, page_url):

    keywords = [
        "anmeldung",
        "kartenreservierung",
        "tickets",
        "ticketbuchung",
        "jetzt buchen",
        "karten bestellen",
        "zur buchung"
    ]

    for link in detail.locator(".description a").all():

        text = (link.text_content() or "").lower()
        href = link.get_attribute("href") or ""

        if href.startswith(("mailto:", "javascript:", "#")):
            continue

        if any(word in text for word in keywords):
            url = urljoin(page_url, href)

            if url.startswith(("https://", "http://")):
                return url

    return None


def get_image(detail, page_url):

    # Only actual event images, not website icons
    for img in detail.locator(".bildcss img").all():

        src = img.get_attribute("src")

        if not src or src.startswith("data:"):
            continue

        if any(word in src.lower() for word in [
            "logo", "vcard", "icon"
        ]):
            continue

        return urljoin(page_url, src)

    return None


success = 0
failed = 0

with sync_playwright() as p:

    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    with OUTPUT_FILE.open("w", encoding="utf-8") as out, \
         ERROR_FILE.open("w", encoding="utf-8") as errors:

        for i, event in enumerate(events[:MAX_EVENTS], 1):

            try:

                response = page.goto(
                    event["url"],
                    wait_until="domcontentloaded",
                    timeout=60000
                )

                if not response or response.status != 200:
                    raise ValueError("Page request failed")

                detail = page.locator(".zm-detail").first
                detail.wait_for(
                    state="attached",
                    timeout=10000
                )

                title = get_text(detail, ".titel")

                if not title:
                    raise ValueError("Missing event title")

                description = get_text(
                    detail, ".zmbeschreibung .description"
                )

                start_date = get_date(
                    get_attribute(detail, ".dtstart", "title")
                )

                end_date = get_date(
                    get_attribute(detail, ".dtend", "title")
                )

                start_time, end_time = get_times(
                    get_text(detail, ".zeit")
                )

                categories = [
                    text.strip()
                    for text in detail.locator(
                        ".zmkatLink"
                    ).all_text_contents()
                    if text.strip()
                ]

                venue, address, city = get_location(
                    detail, description
                )

                record = {
                    "source": SOURCE,
                    "source_url": SOURCE_URL,
                    "event_url": event["url"],
                    "title": title,
                    "description": description,
                    "start_date": start_date,
                    "end_date": end_date,
                    "start_time": start_time,
                    "end_time": end_time,
                    "venue": venue,
                    "address": address,
                    "city": city,
                    "category": ", ".join(categories) or None,
                    "price": get_price(description),
                    "booking_url": get_booking_url(
                        detail, page.url
                    ),
                    "image_url": get_image(
                        detail, page.url
                    ),
                    "scraped_at": datetime.now(
                        timezone.utc
                    ).isoformat()
                }

                out.write(
                    json.dumps(record, ensure_ascii=False) + "\n"
                )

                out.flush()
                success += 1

                print(f"[{i}/{MAX_EVENTS}] SAVED: {title}")

            except Exception as e:

                failed += 1

                errors.write(json.dumps({
                    "event_url": event["url"],
                    "error": str(e)
                }, ensure_ascii=False) + "\n")

                errors.flush()

                print(f"[{i}/{MAX_EVENTS}] FAILED: {e}")

            page.wait_for_timeout(2000)

    browser.close()

print("\n========== SCRAPING SUMMARY ==========")
print("Successful records:", success)
print("Failed records:", failed)
print("Output file:", OUTPUT_FILE)
print("Error file:", ERROR_FILE)
