
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urljoin
from datetime import datetime, timezone
import json
import re

# ================= CONFIGURATION =================

SOURCE = "Heidelberg Marketing"

SOURCE_URL = (
    "https://www.heidelberg-marketing.de/"
    "veranstaltungen/veranstaltungskalender"
)

OUTPUT = Path("crawler/output/heidelberg_marketing")
OUTPUT.mkdir(parents=True, exist_ok=True)

INPUT_FILE = OUTPUT / "event_links.jsonl"
OUTPUT_FILE = OUTPUT / "common.jsonl"
ERROR_FILE = OUTPUT / "errors.jsonl"

# Test with 10 records first
# Set to None later to scrape all records
MAX_EVENTS = None

# ================= HELPER FUNCTIONS =================

def get_text(page, selector):

    element = page.locator(selector).first

    if element.count():
        text = element.inner_text().strip()
        return text or None

    return None


def get_dates(page):

    text = get_text(page, ".tb-w-card__content")

    if not text:
        return None, None, None, None

    dates = re.findall(
        r"\b\d{2}\.\d{2}\.\d{4}\b", text
    )

    times = re.findall(
        r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\b(?![.\d])",
        re.sub(r"\d{2}\.\d{2}\.\d{4}", "", text)
    )

    def convert_date(value):
        try:
            return datetime.strptime(
                value, "%d.%m.%Y"
            ).strftime("%Y-%m-%d")
        except ValueError:
            return None

    def convert_time(value):
        return value.replace(".", ":").zfill(5)

    start_date = convert_date(dates[0]) if dates else None

    end_date = (
        convert_date(dates[1])
        if len(dates) > 1 else None
    )

    start_time = (
        convert_time(times[0])
        if times else None
    )

    end_time = (
        convert_time(times[1])
        if len(times) > 1 else None
    )

    return start_date, end_date, start_time, end_time


def get_location(page):

    venue = get_text(
        page,
        ".tb-w-event-location "
        ".tb-w-event__location .font-bold"
    )

    address = get_text(
        page,
        ".tb-w-event-location .tb-w-article-address"
    )

    if not address:
        address = get_text(
            page, ".tb-w-article-address"
        )

    city = None

    if address:

        address = " ".join(address.split())

        match = re.search(
            r"\b\d{5}\s+(.+)$", address
        )

        if match:
            city = match.group(1).strip()

    return venue, address, city


def get_description(page):

    return get_text(
        page,
        ".tb-w-readmore__content"
    )


def get_category(page):

    return get_text(
        page,
        ".tb-w-category"
    )


def get_price(page):

    text = get_text(
        page,
        ".tb-w-price"
    )

    if not text:
        return None

    if re.search(
        r"kostenlos|eintritt frei",
        text,
        re.I
    ):
        return 0.0

    match = re.search(
        r"(\d+(?:[.,]\d{1,2})?)\s*€",
        text
    )

    if match:
        return float(
            match.group(1).replace(",", ".")
        )

    return None


def get_booking_url(page):

    links = page.locator("a[href]").all()

    keywords = [
        "ticket kaufen",
        "tickets kaufen",
        "jetzt buchen",
        "zur buchung",
        "karten kaufen",
        "ticket buchen"
    ]

    for link in links:

        text = (
            link.text_content() or ""
        ).strip().lower()

        href = link.get_attribute("href") or ""

        if any(word in text for word in keywords):

            if href.startswith(("mailto:", "javascript:", "#")):
                continue

            if href:
                return urljoin(page.url, href)

    return None


# ================= IMAGE EXTRACTION =================

def get_image(page):

    images = page.locator(
        'img[src*="/api/v1/media/"], '
        'img[data-src*="/api/v1/media/"]'
    ).all()

    for img in images:

        src = (
            img.get_attribute("src")
            or img.get_attribute("data-src")
        )

        if not src or src.startswith("data:"):
            continue

        image_url = urljoin(page.url, src)

        try:

            response = page.request.head(
                image_url,
                timeout=10000
            )

            content_type = response.headers.get(
                "content-type", ""
            )

            valid = (
                response.ok
                and content_type.startswith("image/")
            )

            response.dispose()

            if valid:
                return image_url

        except Exception:
            continue

    return None


# ================= LOAD EVENT LINKS =================

with INPUT_FILE.open(encoding="utf-8") as f:

    events = [
        json.loads(line)
        for line in f
        if line.strip()
    ]

print("Total crawled events:", len(events))


# ================= RESUME SUPPORT =================

completed = set()

if OUTPUT_FILE.exists():

    with OUTPUT_FILE.open(encoding="utf-8") as f:

        for line in f:

            if line.strip():

                record = json.loads(line)

                completed.add(record["event_url"])

print("Already scraped:", len(completed))

pending = [
    event for event in events
    if event["url"] not in completed
]

if MAX_EVENTS is not None:
    pending = pending[:MAX_EVENTS]

print("Events to scrape:", len(pending))

success = 0
failed = 0
image_count = 0


# ================= MAIN SCRAPING LOOP =================

with sync_playwright() as p:

    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    with OUTPUT_FILE.open(
        "a", encoding="utf-8"
    ) as out, ERROR_FILE.open(
        "a", encoding="utf-8"
    ) as errors:

        for index, event in enumerate(pending, 1):

            event_url = event["url"]

            try:

                response = page.goto(
                    event_url,
                    wait_until="domcontentloaded",
                    timeout=60000
                )

                if not response or response.status != 200:
                    raise RuntimeError(
                        "Event page unavailable"
                    )

                page.wait_for_timeout(1000)

                cookie = page.locator(
                    "#CybotCookiebotDialogBodyButtonDecline"
                )

                if cookie.is_visible():
                    cookie.click()

                page.locator(
                    ".tb-w-event__location, "
                    ".tb-w-event-date-wrapper"
                ).first.wait_for(
                    state="attached",
                    timeout=10000
                )

                title = page.title().strip()

                if not title:
                    raise RuntimeError("Missing title")

                description = get_description(page)

                (
                    start_date,
                    end_date,
                    start_time,
                    end_time
                ) = get_dates(page)

                venue, address, city = get_location(page)

                category = get_category(page)
                price = get_price(page)
                booking_url = get_booking_url(page)
                image_url = get_image(page)

                # Common 17-field schema
                record = {
                    "source": SOURCE,
                    "source_url": SOURCE_URL,
                    "event_url": event_url,
                    "title": title,
                    "description": description,
                    "start_date": start_date,
                    "end_date": end_date,
                    "start_time": start_time,
                    "end_time": end_time,
                    "venue": venue,
                    "address": address,
                    "city": city,
                    "category": category,
                    "price": price,
                    "booking_url": booking_url,
                    "image_url": image_url,
                    "scraped_at": datetime.now(
                        timezone.utc
                    ).isoformat()
                }

                out.write(
                    json.dumps(
                        record,
                        ensure_ascii=False
                    ) + "\n"
                )

                out.flush()

                completed.add(event_url)
                success += 1

                if image_url:
                    image_count += 1

                print(
                    f"[{index}/{len(pending)}] "
                    f"SAVED: {title} | "
                    f"Image: {'YES' if image_url else 'NO'}",
                    flush=True
                )

            except Exception as e:

                failed += 1

                errors.write(
                    json.dumps({
                        "event_url": event_url,
                        "error": str(e)
                    }, ensure_ascii=False) + "\n"
                )

                errors.flush()

                print(
                    f"[{index}/{len(pending)}] ERROR: {e}",
                    flush=True
                )

            page.wait_for_timeout(1000)

    browser.close()


# ================= SUMMARY =================

print("\n========== SCRAPING SUMMARY ==========")
print("Successfully scraped:", success)
print("Failed:", failed)
print("Events with validated images:", image_count)
print("Total saved records:", len(completed))
print("Output file:", OUTPUT_FILE)
print("Scraping completed!")
