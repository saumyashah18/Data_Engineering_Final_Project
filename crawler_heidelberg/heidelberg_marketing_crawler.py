
import json
import re
import time
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlparse, urldefrag

from playwright.sync_api import sync_playwright


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

SOURCE = "Heidelberg Marketing"

BASE_URL = "https://www.heidelberg-marketing.de"

LISTING_URLS = [
    "https://www.heidelberg-marketing.de/veranstaltungen",
    "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender",
]

OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "heidelberg_marketing_events.jsonl"

# Maximum number of genuine event pages to process.
# This is a limit, NOT a guarantee that the website has 800.
MAX_RECORDS = 800

PAGE_TIMEOUT = 60000
WAIT_AFTER_LOAD = 2000


# --------------------------------------------------
# TEXT AND URL HELPERS
# --------------------------------------------------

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

    # Remove query parameters to avoid duplicate URLs.
    return parsed._replace(
        query="",
        fragment=""
    ).geturl().rstrip("/")


def is_event_url(url):
    if not url:
        return False

    parsed = urlparse(url)

    # Only individual Heidelberg Marketing event pages.
    return bool(
        re.match(
            r"^/veranstaltungen/[^/]+/?$",
            parsed.path,
            re.IGNORECASE
        )
    )


# --------------------------------------------------
# DISCOVER EVENT LINKS
# --------------------------------------------------

def extract_urls_from_json(data, found_urls):
    """
    Recursively inspect JSON responses for event URLs.
    """

    if isinstance(data, dict):
        for value in data.values():
            extract_urls_from_json(value, found_urls)

    elif isinstance(data, list):
        for value in data:
            extract_urls_from_json(value, found_urls)

    elif isinstance(data, str):
        matches = re.findall(
            r"""https?://[^\s"'<>]+|/veranstaltungen/[^\s"'<>]+""",
            data
        )

        for match in matches:
            url = normalize_url(match)

            if url and is_event_url(url):
                found_urls.add(url)


def collect_links(page, discovered_urls):
    """
    Collect event links from visible page anchors.
    """

    try:
        links = page.locator("a[href]").evaluate_all(
            """
            anchors => anchors.map(a => ({
                href: a.href,
                text: (a.innerText || a.textContent || '').trim()
            }))
            """
        )

        for item in links:
            url = normalize_url(item.get("href"))

            if url and is_event_url(url):
                discovered_urls.add(url)

    except Exception as error:
        print("Could not collect page links:", error)


def open_listing_page(page, listing_url, discovered_urls):
    print("\nOpening listing:", listing_url)

    try:
        page.goto(
            listing_url,
            wait_until="domcontentloaded",
            timeout=PAGE_TIMEOUT
        )

        page.wait_for_timeout(WAIT_AFTER_LOAD)

        print("Page title:", page.title())

        # Print iframe URLs for diagnosis.
        iframe_urls = page.locator("iframe").evaluate_all(
            "frames => frames.map(frame => frame.src)"
        )

        for iframe_url in iframe_urls:
            print("Iframe found:", iframe_url)

        # Collect links from the main page.
        collect_links(page, discovered_urls)

        # Inspect same-domain iframes.
        for frame in page.frames:
            if frame == page.main_frame:
                continue

            frame_url = normalize_url(frame.url)

            if not frame_url:
                continue

            try:
                frame_links = frame.locator("a[href]").evaluate_all(
                    """
                    anchors => anchors.map(a => a.href)
                    """
                )

                for link in frame_links:
                    url = normalize_url(link)

                    if url and is_event_url(url):
                        discovered_urls.add(url)

            except Exception:
                pass

        # Give dynamically loaded content another moment.
        page.wait_for_timeout(3000)
        collect_links(page, discovered_urls)

    except Exception as error:
        print("Could not open listing:", error)


# --------------------------------------------------
# OPTIONAL METADATA
# --------------------------------------------------

def optional_meta(page, selector, attribute="content"):
    try:
        return page.locator(selector).first.get_attribute(
            attribute,
            timeout=5000
        )
    except Exception:
        return None


# --------------------------------------------------
# EXTRACT EVENT DETAILS
# --------------------------------------------------

def extract_event(page, event_url):
    page.goto(
        event_url,
        wait_until="domcontentloaded",
        timeout=PAGE_TIMEOUT
    )

    page.wait_for_timeout(1500)

    body_text = page.locator("body").inner_text(timeout=15000)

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
        or optional_meta(page, 'meta[property="og:description"]')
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

    # Date: DD.MM.YYYY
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

    # Time: 18:00 or 18.00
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

    # Try to find a venue/address from structured metadata.
    venue = (
        optional_meta(page, 'meta[property="event:location"]')
        or optional_meta(page, 'meta[itemprop="location"]')
    )

    address = optional_meta(
        page,
        'meta[itemprop="streetAddress"]'
    )

    # Keep the team's shared JSONL schema.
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
        "venue": clean_text(venue),
        "address": clean_text(address),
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


# --------------------------------------------------
# SAVE RECORDS
# --------------------------------------------------

def save_record(record, saved_urls):
    """
    Append each successful record immediately.
    Avoid saving the same event URL twice.
    """

    event_url = record["event_url"]

    if event_url in saved_urls:
        return False

    with OUTPUT_FILE.open(
        "a",
        encoding="utf-8"
    ) as file:

        file.write(
            json.dumps(record, ensure_ascii=False) + "\n"
        )

    saved_urls.add(event_url)
    return True


# --------------------------------------------------
# MAIN CRAWLER
# --------------------------------------------------

def main():

    OUTPUT_DIR.mkdir(exist_ok=True)

    # Read existing records to avoid duplicates on reruns.
    saved_urls = set()

    if OUTPUT_FILE.exists():
        with OUTPUT_FILE.open(
            "r",
            encoding="utf-8"
        ) as file:

            for line in file:
                try:
                    record = json.loads(line)

                    if record.get("event_url"):
                        saved_urls.add(record["event_url"])

                except json.JSONDecodeError:
                    continue

    print("Existing records:", len(saved_urls))

    discovered_urls = set()

    # Capture event URLs returned in network JSON responses.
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

        def handle_response(response):
            try:
                content_type = response.headers.get(
                    "content-type", ""
                ).lower()

                if (
                    "json" in content_type
                    or "javascript" in content_type
                    or "text" in content_type
                ):
                    body = response.text()

                    # Only inspect responses that might contain event data.
                    if any(word in response.url.lower() for word in (
                        "event",
                        "veranstaltung",
                        "calendar",
                        "ajax",
                        "api",
                        "json"
                    )):
                        try:
                            data = json.loads(body)
                            extract_urls_from_json(
                                data,
                                network_urls
                            )
                        except Exception:
                            # Also inspect plain text/HTML responses.
                            matches = re.findall(
                                r"""https?://[^\s"'<>]+|/veranstaltungen/[^\s"'<>]+""",
                                body
                            )

                            for match in matches:
                                url = normalize_url(match)

                                if url and is_event_url(url):
                                    network_urls.add(url)

            except Exception:
                pass

        page.on("response", handle_response)

        print("\nStarting Heidelberg Marketing crawler...")

        # Step 1: Open both official listing pages.
        for listing_url in LISTING_URLS:
            open_listing_page(
                page,
                listing_url,
                discovered_urls
            )

        # Step 2: Add links found in network responses.
        discovered_urls.update(network_urls)

        print("\n--------------------------------")
        print("Event links discovered:", len(discovered_urls))
        print("--------------------------------")

        # Step 3: Visit each genuine event page.
        processed = 0

        while discovered_urls and processed < MAX_RECORDS:

            event_url = discovered_urls.pop()

            if event_url in saved_urls:
                continue

            processed += 1

            print(
                f"\n[{processed}/{MAX_RECORDS}] Reading:",
                event_url
            )

            try:
                record = extract_event(
                    page,
                    event_url
                )

                if not record["title"] and not record["description"]:
                    print("Skipped: no usable event information.")
                    continue

                if save_record(record, saved_urls):
                    print("Saved:", record["title"])

                else:
                    print("Duplicate skipped.")

                # Some event pages link to related event pages.
                collect_links(page, discovered_urls)

                # Add any new network-discovered links.
                discovered_urls.update(network_urls)

            except Exception as error:
                print("Could not read event:", error)

        browser.close()

    print("\n================================")
    print("CRAWL FINISHED")
    print("================================")
    print("New pages attempted:", processed)
    print("Total unique records saved:", len(saved_urls))
    print("Unprocessed discovered links:", len(discovered_urls))
    print("Output file:", OUTPUT_FILE.resolve())

    if len(saved_urls) < 800:
        print(
            "\nThe website did not provide 800 unique event pages "
            "through the listing pages discovered."
        )
        print(
            "Do not duplicate records to reach 800. "
            "Additional legitimate sources would be needed."
        )


if __name__ == "__main__":
    main()
