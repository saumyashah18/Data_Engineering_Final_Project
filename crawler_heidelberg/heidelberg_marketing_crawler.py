
import json
import os
import re
import time
from datetime import datetime
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

from playwright.sync_api import sync_playwright


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

SOURCE = "Heidelberg Marketing"

BASE_URL = "https://www.heidelberg-marketing.de"

CALENDAR_URL = (
    "https://www.heidelberg-marketing.de/"
    "veranstaltungen/veranstaltungskalender"
)

OUTPUT_FILE = "output/heidelberg_marketing_events.jsonl"

RAW_FOLDER = "output/api_pages"

PAGE_SIZE = 12

WAIT_SECONDS = 3

MAX_PAGES = 500


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def get_text(value):
    """Convert strings or nested API values into readable text."""

    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()
        return value if value else None

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, list):
        values = [get_text(v) for v in value]
        return "; ".join(v for v in values if v) or None

    if isinstance(value, dict):
        for key in [
            "name", "title", "text", "value",
            "description", "label", "url"
        ]:
            if value.get(key) is not None:
                result = get_text(value[key])
                if result:
                    return result

    return None


def get_first(obj, keys):
    """Return the first available value from a dictionary."""

    if not isinstance(obj, dict):
        return None

    for key in keys:
        value = obj.get(key)

        if value is not None and value != "":
            return value

    return None


def normalize_date(value):
    """Convert common API date formats to YYYY-MM-DD."""

    if value is None:
        return None

    if isinstance(value, dict):
        value = get_first(value, ["date", "value", "start", "$date"])

    if not isinstance(value, str):
        return None

    value = value.strip()

    if not value:
        return None

    # ISO date or datetime
    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date().isoformat()
    except ValueError:
        pass

    # Other common date formats
    for fmt in [
        "%d.%m.%Y",
        "%Y/%m/%d",
        "%d-%m-%Y"
    ]:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue

    return None


def normalize_time(value):
    """Convert time values to HH:MM."""

    if value is None:
        return None

    if not isinstance(value, str):
        return None

    value = value.strip()

    match = re.search(r"\b(\d{1,2}):(\d{2})", value)

    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"

    return None


def get_event_list(data):
    """
    Find the list of event-date records in the API response.
    Event-date records contain a nested 'event' object.
    """

    matches = []

    def search(obj):
        if isinstance(obj, dict):

            for value in obj.values():
                search(value)

        elif isinstance(obj, list):

            if obj and all(
                isinstance(item, dict) and
                isinstance(item.get("event"), dict)
                for item in obj
            ):
                matches.append(obj)

            for item in obj:
                search(item)

    search(data)

    if not matches:
        return []

    return max(matches, key=len)


def make_absolute_url(value):
    if not value:
        return None

    value = get_text(value)

    if not value:
        return None

    if value.startswith("//"):
        return "https:" + value

    if value.startswith("/"):
        return BASE_URL + value

    if value.startswith("http://") or value.startswith("https://"):
        return value

    return None


def extract_image(event):
    image = get_first(
        event,
        ["mainImage", "image", "imageUrl", "images"]
    )

    if isinstance(image, list):
        image = image[0] if image else None

    if isinstance(image, dict):
        image = get_first(
            image,
            ["url", "src", "original", "large", "preview"]
        )

    return make_absolute_url(image)


# --------------------------------------------------
# MAP API EVENT TO COMMON JSONL SCHEMA
# --------------------------------------------------

def map_event(record):

    event = record.get("event", {})

    if not isinstance(event, dict):
        event = {}

    title = get_text(
        get_first(event, ["name", "title", "headline"])
    )

    if not title:
        title = get_text(
            get_first(record, ["name", "title"])
        )

    if not title:
        return None

    description = get_text(
        get_first(
            event,
            ["description", "shortDescription", "teaser", "text"]
        )
    )

    # Event date and time
    start_date = normalize_date(
        get_first(
            record,
            ["date", "startDate", "dateFrom", "start"]
        )
    )

    end_date = normalize_date(
        get_first(
            record,
            ["endDate", "dateTo", "end"]
        )
    )

    start_time = normalize_time(
        get_first(record, ["startAt", "startTime"])
    )

    end_time = normalize_time(
        get_first(record, ["endAt", "endTime"])
    )

    # Location
    venue = get_text(
        get_first(
            record,
            ["eventLocationName", "venue", "locationName"]
        )
    )

    if not venue:
        venue = get_text(
            get_first(
                event,
                ["eventLocationName", "venue", "locationName"]
            )
        )

    address = get_text(
        get_first(
            record,
            ["eventLocationAddress", "address"]
        )
    )

    if not address:
        address = get_text(
            get_first(event, ["eventLocationAddress", "address"])
        )

    # Category
    category = get_text(
        get_first(event, ["category", "categories"])
    )

    # Price
    price = get_text(
        get_first(
            record,
            ["price", "prices", "marketingPrices",
             "marketingPriceComment"]
        )
    )

    if not price:
        price = get_text(
            get_first(event, ["price", "prices"])
        )

    # Booking URL
    booking_url = make_absolute_url(
        get_first(
            event,
            ["bookingUrl", "bookingURL", "voucherUrl"]
        )
    )

    # Event URL
    event_url = make_absolute_url(
        get_first(
            event,
            ["url", "requestUrl", "eventUrl", "canonicalUrl"]
        )
    )

    if not event_url:
        event_url = make_absolute_url(
            get_first(record, ["url", "eventUrl"])
        )

    # City
    client = event.get("client", {})

    if not isinstance(client, dict):
        client = {}

    city = get_text(
        get_first(client, ["name"])
    )

    # Image
    image_url = extract_image(event)

    return {
        "source": SOURCE,
        "source_url": CALENDAR_URL,
        "event_url": event_url,
        "title": title,
        "description": description,
        "start_date": start_date,
        "end_date": end_date,
        "start_time": start_time,
        "end_time": end_time,
        "venue": venue,
        "address": address,
        "city": city or "Heidelberg",
        "category": category,
        "price": price,
        "booking_url": booking_url,
        "image_url": image_url,
        "scraped_at": datetime.now().astimezone().isoformat()
    }


# --------------------------------------------------
# API PAGINATION
# --------------------------------------------------

def change_page_number(url, page_number):

    parsed = urlparse(url)

    params = parse_qsl(
        parsed.query,
        keep_blank_values=True
    )

    updated = []

    for key, value in params:

        if key == "pagination[page]":
            updated.append((key, str(page_number)))
        else:
            updated.append((key, value))

    if not any(k == "pagination[page]" for k, v in updated):
        updated.append(("pagination[page]", str(page_number)))

    new_query = urlencode(updated)

    return urlunparse(parsed._replace(query=new_query))


def fetch_next_page(page, api_url, page_number):

    next_url = change_page_number(api_url, page_number)

    print(f"\nRequesting API page {page_number}...")

    result = page.evaluate(
        """
        async (url) => {
            try {
                const response = await fetch(url, {
                    method: "GET",
                    credentials: "include",
                    headers: {
                        "Accept": "application/json"
                    }
                });

                const text = await response.text();

                return {
                    status: response.status,
                    text: text
                };

            } catch (error) {
                return {
                    status: 0,
                    text: String(error)
                };
            }
        }
        """,
        next_url
    )

    if result["status"] != 200:
        print("API request failed:", result["status"])
        print(result["text"][:500])
        return None

    try:
        return json.loads(result["text"])
    except json.JSONDecodeError:
        print("API did not return valid JSON.")
        return None


# --------------------------------------------------
# LOAD EXISTING RECORDS
# --------------------------------------------------

def load_existing_records():

    existing = {}

    if not os.path.exists(OUTPUT_FILE):
        return existing

    with open(OUTPUT_FILE, "r", encoding="utf-8") as file:

        for line in file:

            try:
                record = json.loads(line)

                title = record.get("title")

                # Remove the known non-event partner page
                if record.get("event_url", "").rstrip("/").endswith(
                    "/partner-werden"
                ):
                    continue

                if not title:
                    continue

                key = (
                    record.get("event_url")
                    or (
                        str(title).lower(),
                        record.get("start_date"),
                        record.get("venue")
                    )
                )

                existing[key] = record

            except (json.JSONDecodeError, AttributeError):
                continue

    return existing


# --------------------------------------------------
# MAIN CRAWLER
# --------------------------------------------------

def main():

    os.makedirs("output", exist_ok=True)
    os.makedirs(RAW_FOLDER, exist_ok=True)

    existing = load_existing_records()

    print("Existing valid records:", len(existing))
    print("Starting Heidelberg Marketing API crawler...")

    captured_responses = []

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)

        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )

        page = context.new_page()

        def capture_api(response):

            if "eventDates" not in response.url:
                return

            try:
                if response.status != 200:
                    print(
                        "Event API response status:",
                        response.status
                    )
                    return

                data = response.json()

                records = get_event_list(data)

                captured_responses.append({
                    "url": response.url,
                    "data": data,
                    "count": len(records)
                })

                print(
                    "Captured event API response:",
                    len(records),
                    "records"
                )

            except Exception as error:
                print("Could not capture API response:", error)

        page.on("response", capture_api)

        print("\nOpening calendar:", CALENDAR_URL)

        page.goto(
            CALENDAR_URL,
            wait_until="domcontentloaded",
            timeout=60000
        )

        page.wait_for_timeout(12000)

        # The website may return more than one eventDates request.
        # Choose the response containing the largest event list.
        if not captured_responses:

            print("\nNo event API response was captured.")
            print("Check whether the calendar loaded successfully.")
            browser.close()
            return

        first_response = max(
            captured_responses,
            key=lambda item: item["count"]
        )

        api_url = first_response["url"]

        print("\nSelected API response.")
        print("First page records:", first_response["count"])

        all_new_records = []
        seen_keys = set()

        for page_number in range(1, MAX_PAGES + 1):

            if page_number == 1:
                data = first_response["data"]
            else:
                data = fetch_next_page(
                    page,
                    api_url,
                    page_number
                )

            if data is None:
                break

            # Save original API response for checking/debugging
            raw_path = os.path.join(
                RAW_FOLDER,
                f"page_{page_number}.json"
            )

            with open(raw_path, "w", encoding="utf-8") as file:
                json.dump(
                    data,
                    file,
                    ensure_ascii=False,
                    indent=2
                )

            api_records = get_event_list(data)

            if not api_records:
                print("No more event records. Pagination finished.")
                break

            print(
                f"Page {page_number}: "
                f"{len(api_records)} event-date records"
            )

            for item in api_records:

                mapped = map_event(item)

                if not mapped:
                    continue

                key = (
                    mapped["event_url"]
                    or (
                        mapped["title"].lower(),
                        mapped["start_date"],
                        mapped["start_time"],
                        mapped["venue"]
                    )
                )

                if key in seen_keys or key in existing:
                    continue

                seen_keys.add(key)
                all_new_records.append(mapped)

            # Stop when the API returns fewer records than the page size.
            if len(api_records) < PAGE_SIZE:
                print("Last API page reached.")
                break

            time.sleep(WAIT_SECONDS)

        browser.close()

    # --------------------------------------------------
    # SAVE JSONL
    # --------------------------------------------------

    combined = dict(existing)

    for record in all_new_records:

        key = (
            record["event_url"]
            or (
                record["title"].lower(),
                record["start_date"],
                record["start_time"],
                record["venue"]
            )
        )

        combined[key] = record

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:

        for record in combined.values():

            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

    print("\n" + "=" * 50)
    print("CRAWLING FINISHED")
    print("=" * 50)

    print("New unique records:", len(all_new_records))
    print("Total unique records:", len(combined))
    print("Output:", OUTPUT_FILE)
    print("Raw API pages:", RAW_FOLDER)


if __name__ == "__main__":
    main()
