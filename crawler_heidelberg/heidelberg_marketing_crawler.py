
import json
import re
import time
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlparse, urldefrag

from playwright.sync_api import sync_playwright


# ==========================================
# CONFIGURATION
# ==========================================

SOURCE = "Heidelberg Marketing"
BASE_URL = "https://www.heidelberg-marketing.de"

LISTING_URLS = [
    "https://www.heidelberg-marketing.de/veranstaltungen",
    "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender",
]

OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "heidelberg_marketing_events.jsonl"

MAX_RECORDS = 800
MAX_SCROLLS = 15
DELAY_SECONDS = 2

EXCLUDED_SLUGS = {
    "veranstaltungskalender",
    "partner-werden",
    "faq",
    "bewerbungsformulare",
    "veranstaltungen",
}


# ==========================================
# COMMON FUNCTIONS
# ==========================================

def clean_text(value):
    if not value:
        return None

    return re.sub(r"\s+", " ", str(value)).strip() or None


def normalize_url(url):
    if not url:
        return None

    url = urljoin(BASE_URL, url)
    url, _ = urldefrag(url)

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        return None

    if parsed.netloc.lower() not in (
        "www.heidelberg-marketing.de",
        "heidelberg-marketing.de",
    ):
        return None

    return parsed._replace(
        query="",
        fragment=""
    ).geturl().rstrip("/")


def is_event_url(url):
    if not url:
        return False

    parsed = urlparse(url)
    path = parsed.path.lower().rstrip("/")

    if not path.startswith("/veranstaltungen/"):
        return False

    slug = path.split("/")[-1]

    if slug in EXCLUDED_SLUGS:
        return False

    if any(word in path for word in (
        "partner-werden",
        "bewerbungsformulare",
        "/faq",
        "veranstaltungskalender",
    )):
        return False

    return True


# ==========================================
# COLLECT EVENT URLS
# ==========================================

def collect_links_from_frame(frame, event_urls):

    try:
        links = frame.locator("a[href]").evaluate_all(
            """
            elements => elements.map(a => ({
                href: a.href,
                text: (a.innerText || a.textContent || '').trim()
            }))
            """
        )

        for item in links:

            url = normalize_url(item["href"])

            if url and is_event_url(url):
                event_urls.add(url)

    except Exception:
        pass


def collect_all_frame_links(page, event_urls):

    # Main page and all available embedded frames.
    for frame in page.frames:
        collect_links_from_frame(frame, event_urls)


def extract_urls_from_json(data, event_urls):

    if isinstance(data, dict):

        for value in data.values():
            extract_urls_from_json(value, event_urls)

    elif isinstance(data, list):

        for value in data:
            extract_urls_from_json(value, event_urls)

    elif isinstance(data, str):

        matches = re.findall(
            r"""https?://[^\s"'<>]+|/veranstaltungen/[^\s"'<>]+""",
            data
        )

        for match in matches:

            url = normalize_url(match)

            if url and is_event_url(url):
                event_urls.add(url)


# ==========================================
# DYNAMIC CALENDAR LOADING
# ==========================================

def load_dynamic_content(page, event_urls):

    previous_count = -1

    for scroll_number in range(1, MAX_SCROLLS + 1):

        # Scroll to the bottom to trigger lazy loading.
        page.evaluate(
            "window.scrollTo(0, document.body.scrollHeight)"
        )

        page.wait_for_timeout(2000)

        collect_all_frame_links(page, event_urls)

        # Check for common load-more / pagination controls.
        buttons = page.locator("button").all()

        for button in buttons:

            try:
                if not button.is_visible():
                    continue

                text = clean_text(button.inner_text(timeout=1000))

                if not text:
                    continue

                if re.search(
                    r"load more|mehr laden|weitere anzeigen|"
                    r"mehr anzeigen|nächste|weiter",
                    text,
                    re.IGNORECASE
                ):

                    print("Clicking calendar button:", text)

                    button.click(timeout=3000)
                    page.wait_for_timeout(2000)

                    collect_all_frame_links(page, event_urls)

            except Exception:
                continue

        print(
            f"Scroll {scroll_number}/{MAX_SCROLLS}: "
            f"{len(event_urls)} event links found"
        )

        if len(event_urls) == previous_count:
            print("No additional links found on this scroll.")

        previous_count = len(event_urls)

    page.evaluate("window.scrollTo(0, 0)")


# ==========================================
# OPEN LISTING AND CALENDAR
# ==========================================

def open_listing(page, url, event_urls):

    print("\nOpening:", url)

    try:

        page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=60000
        )

        page.wait_for_timeout(5000)

        print("Page title:", page.title())

        print("Frames found:")

        for frame in page.frames:
            print("  ", frame.url)

        # Collect normal and embedded-frame links.
        collect_all_frame_links(page, event_urls)

        # Scroll to trigger dynamically loaded content.
        load_dynamic_content(page, event_urls)

    except Exception as error:

        print("Listing error:", error)


# ==========================================
# OPTIONAL METADATA
# ==========================================

def optional_meta(page, selector):

    try:

        return page.locator(selector).first.get_attribute(
            "content",
            timeout=3000
        )

    except Exception:
        return None


# ==========================================
# EXTRACT EVENT DETAILS
# ==========================================

def extract_event(page, event_url):

    page.goto(
        event_url,
        wait_until="domcontentloaded",
        timeout=60000
    )

    page.wait_for_timeout(1500)

    body_text = page.locator("body").inner_text(
        timeout=15000
    )

    # Title
    title = None

    try:

        if page.locator("h1").count():

            title = clean_text(
                page.locator("h1").first.inner_text()
            )

    except Exception:
        pass

    if not title:
        title = clean_text(page.title())

    # Description
    description = (
        optional_meta(page, 'meta[name="description"]')
        or optional_meta(
            page,
            'meta[property="og:description"]'
        )
    )

    description = clean_text(description)

    if not description:
        description = clean_text(body_text[:1500])

    # Image
    image_url = optional_meta(
        page,
        'meta[property="og:image"]'
    )

    if image_url:
        image_url = urljoin(event_url, image_url)

    # Date
    date_match = re.search(
        r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b",
        body_text
    )

    start_date = None

    if date_match:

        day, month, year = date_match.groups()

        start_date = (
            f"{year}-{int(month):02d}-{int(day):02d}"
        )

    # Time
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

    # Category and price: basic text-based extraction.
    category = None
    price = None

    price_match = re.search(
        r"(?:ab\s*)?\d+(?:[,.]\d{2})?\s*€",
        body_text,
        re.IGNORECASE
    )

    if price_match:
        price = price_match.group(0)

    record = {

        "source": SOURCE,

        "source_url": LISTING_URLS[0],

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

        "category": category,

        "price": price,

        "booking_url": None,

        "image_url": image_url,

        "scraped_at": datetime.now().astimezone().isoformat(
            timespec="seconds"
        )
    }

    return record


# ==========================================
# SAVE JSONL
# ==========================================

def load_existing_records():

    existing = {}

    if not OUTPUT_FILE.exists():
        return existing

    with OUTPUT_FILE.open(
        "r",
        encoding="utf-8"
    ) as file:

        for line in file:

            try:

                record = json.loads(line)

                url = record.get("event_url")

                if url:
                    existing[url] = record

            except json.JSONDecodeError:
                continue

    return existing


def save_record(record, existing):

    url = record["event_url"]

    if url in existing:
        return False

    with OUTPUT_FILE.open(
        "a",
        encoding="utf-8"
    ) as file:

        file.write(
            json.dumps(record, ensure_ascii=False) + "\n"
        )

    existing[url] = record

    return True


# ==========================================
# MAIN
# ==========================================

def main():

    OUTPUT_DIR.mkdir(exist_ok=True)

    existing = load_existing_records()

    print("Existing records:", len(existing))

    event_urls = set()
    network_urls = set()

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=True
        )

        context = browser.new_context(
            locale="de-DE",
            ignore_https_errors=True
        )

        page = context.new_page()

        # Capture JSON API responses.
        def handle_response(response):

            try:

                content_type = response.headers.get(
                    "content-type", ""
                ).lower()

                if "json" not in content_type:
                    return

                if response.status >= 400:
                    return

                data = response.json()

                extract_urls_from_json(
                    data,
                    network_urls
                )

            except Exception:
                pass

        page.on("response", handle_response)

        print("\nStarting Heidelberg Marketing crawler...")

        # Open both listing pages.
        for listing_url in LISTING_URLS:

            open_listing(
                page,
                listing_url,
                event_urls
            )

        event_urls.update(network_urls)

        print("\nTotal discovered event URLs:", len(event_urls))

        # Process event pages.
        processed = 0

        for event_url in sorted(event_urls):

            if len(existing) >= MAX_RECORDS:
                break

            if event_url in existing:
                continue

            processed += 1

            print(
                f"\n[{processed}] Reading event:",
                event_url
            )

            try:

                record = extract_event(
                    page,
                    event_url
                )

                # Avoid navigation pages and empty pages.
                if not record["title"]:
                    print("Skipped: no event title.")
                    continue

                if save_record(record, existing):

                    print("Saved:", record["title"])

                else:

                    print("Duplicate skipped.")

            except Exception as error:

                print("Event error:", error)

            time.sleep(DELAY_SECONDS)

        browser.close()

    print("\n================================")
    print("CRAWLER FINISHED")
    print("================================")

    print("New pages attempted:", processed)

    print("Total unique records:", len(existing))

    print("Remaining discovered links:", len(event_urls))

    print("Output:", OUTPUT_FILE.resolve())

    if len(existing) < MAX_RECORDS:

        print(
            "\nThe discovered website pages did not provide "
            "800 unique event records."
        )

        print(
            "More event sources or a confirmed calendar API "
            "may be required."
        )


if __name__ == "__main__":
    main()
