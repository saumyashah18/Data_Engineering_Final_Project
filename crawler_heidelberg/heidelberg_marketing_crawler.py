
import os
import re
import json
import time
from datetime import datetime
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

from playwright.sync_api import sync_playwright


# ==================================================
# CONFIGURATION
# ==================================================

SOURCE = "Heidelberg Marketing"

CALENDAR_URL = (
    "https://www.heidelberg-marketing.de/"
    "veranstaltungen/veranstaltungskalender"
)

API_URL = (
    "https://mein.toubiz.de/api/v1/eventDates?"
    "include%5B0%5D=mainImage&"
    "include%5B1%5D=price&"
    "sorting%5Bproperty%5D=date&"
    "unlicensed=1&"
    "includeRangeDates=0&"
    "includeDateIntervals=0&"
    "filter%5BclientIncludingManaged%5D=current&"
    "filter%5Belement%5D=&"
    "filter%5Bdate%5D%5Bafter%5D=today&"
    "filter%5Bdate%5D%5Bbefore%5D=&"
    "filter%5Bdate%5D%5BincludeOnDemand%5D=1&"
    "preview=266x312&"
    "pagination%5BpageSize%5D=12&"
    "pagination%5Bpage%5D=1&"
    "withChannelContext=1&"
    "language=de"
)

OUTPUT_FILE = "output/heidelberg_marketing_events.jsonl"
RAW_FOLDER = "output/api_pages"

PAGE_SIZE = 12
MAX_PAGES = 500
WAIT_SECONDS = 2


# ==================================================
# GENERAL HELPERS
# ==================================================

def get_text(value):

    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()
        return value or None

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, list):
        parts = [get_text(x) for x in value]
        return "; ".join(x for x in parts if x) or None

    if isinstance(value, dict):
        for key in [
            "name", "title", "text", "value",
            "label", "description", "url"
        ]:
            if value.get(key) is not None:
                result = get_text(value[key])
                if result:
                    return result

    return None


def first_value(data, keys):

    if not isinstance(data, dict):
        return None

    for key in keys:
        value = data.get(key)

        if value is not None and value != "":
            return value

    return None


def absolute_url(value):

    value = get_text(value)

    if not value:
        return None

    if value.startswith("//"):
        return "https:" + value

    if value.startswith("/"):
        return "https://www.heidelberg-marketing.de" + value

    if value.startswith("http://") or value.startswith("https://"):
        return value

    return None


def normalize_date(value):

    if isinstance(value, dict):
        value = first_value(
            value, ["date", "value", "start", "$date"]
        )

    if not isinstance(value, str):
        return None

    value = value.strip()

    if not value:
        return None

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date().isoformat()
    except ValueError:
        pass

    for fmt in ["%d.%m.%Y", "%Y/%m/%d", "%d-%m-%Y"]:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass

    return None


def normalize_time(value):

    if not isinstance(value, str):
        return None

    match = re.search(r"\b(\d{1,2}):(\d{2})", value)

    if match:
        return (
            f"{int(match.group(1)):02d}:"
            f"{match.group(2)}"
        )

    return None


# ==================================================
# FIND EVENT RECORDS IN API RESPONSE
# ==================================================

def find_event_records(data):

    candidates = []

    def walk(obj):

        if isinstance(obj, dict):

            for value in obj.values():
                walk(value)

        elif isinstance(obj, list):

            if obj and all(
                isinstance(item, dict)
                and isinstance(item.get("event"), dict)
                for item in obj
            ):
                candidates.append(obj)

            for item in obj:
                walk(item)

    walk(data)

    if not candidates:
        return []

    return max(candidates, key=len)


# ==================================================
# MAP API RECORD TO COMMON JSONL SCHEMA
# ==================================================

def map_event(record):

    event = record.get("event", {})

    if not isinstance(event, dict):
        event = {}

    title = get_text(
        first_value(event, ["name", "title", "headline"])
    )

    if not title:
        title = get_text(
            first_value(record, ["name", "title"])
        )

    if not title:
        return None

    description = get_text(
        first_value(
            event,
            [
                "description",
                "shortDescription",
                "teaser",
                "text"
            ]
        )
    )

    start_date = normalize_date(
        first_value(
            record,
            ["date", "startDate", "dateFrom", "start"]
        )
    )

    end_date = normalize_date(
        first_value(
            record,
            ["endDate", "dateTo", "end"]
        )
    )

    start_time = normalize_time(
        first_value(record, ["startAt", "startTime"])
    )

    end_time = normalize_time(
        first_value(record, ["endAt", "endTime"])
    )

    venue = get_text(
        first_value(
            record,
            ["eventLocationName", "venue", "locationName"]
        )
    )

    if not venue:
        venue = get_text(
            first_value(
                event,
                ["eventLocationName", "venue", "locationName"]
            )
        )

    address = get_text(
        first_value(
            record,
            ["eventLocationAddress", "address"]
        )
    )

    if not address:
        address = get_text(
            first_value(event, ["eventLocationAddress", "address"])
        )

    category = get_text(
        first_value(event, ["category", "categories"])
    )

    price = get_text(
        first_value(
            record,
            ["price", "prices", "marketingPrices",
             "marketingPriceComment"]
        )
    )

    if not price:
        price = get_text(
            first_value(event, ["price", "prices"])
        )

    booking_url = absolute_url(
        first_value(
            event,
            ["bookingUrl", "bookingURL", "voucherUrl"]
        )
    )

    event_url = absolute_url(
        first_value(
            event,
            ["url", "requestUrl", "eventUrl", "canonicalUrl"]
        )
    )

    if not event_url:
        event_url = absolute_url(
            first_value(record, ["url", "eventUrl"])
        )

    client = event.get("client", {})

    if not isinstance(client, dict):
        client = {}

    city = get_text(first_value(client, ["name"]))

    image = first_value(
        event, ["mainImage", "image", "imageUrl", "images"]
    )

    if isinstance(image, list):
        image = image[0] if image else None

    if isinstance(image, dict):
        image = first_value(
            image, ["url", "src", "original", "large", "preview"]
        )

    image_url = absolute_url(image)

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


# ==================================================
# LOAD EXISTING JSONL RECORDS
# ==================================================

def record_key(record):

    if record.get("event_url"):
        return record["event_url"].rstrip("/").lower()

    return "|".join([
        str(record.get("title") or "").strip().lower(),
        str(record.get("start_date") or ""),
        str(record.get("start_time") or ""),
        str(record.get("venue") or "").strip().lower()
    ])


def load_existing():

    records = {}

    if not os.path.exists(OUTPUT_FILE):
        return records

    with open(OUTPUT_FILE, "r", encoding="utf-8") as file:

        for line in file:

            try:
                record = json.loads(line)

                if not isinstance(record, dict):
                    continue

                if not record.get("title"):
                    continue

                records[record_key(record)] = record

            except json.JSONDecodeError:
                print("Warning: Skipping an invalid JSONL line.")

    return records


# ==================================================
# UPDATE PAGE NUMBER IN API URL
# ==================================================

def make_page_url(page_number):

    parsed = urlparse(API_URL)

    params = parse_qsl(
        parsed.query,
        keep_blank_values=True
    )

    updated = []
    found = False

    for key, value in params:

        if key == "pagination[page]":
            updated.append((key, str(page_number)))
            found = True
        else:
            updated.append((key, value))

    if not found:
        updated.append(("pagination[page]", str(page_number)))

    return urlunparse(
        parsed._replace(query=urlencode(updated))
    )


# ==================================================
# LOAD PREVIOUSLY CAPTURED API JSON
# ==================================================

def load_saved_api_page():

    import glob

    files = sorted(
        glob.glob("output/event_api_*.json")
    )

    candidates = []

    for filename in files:

        try:
            with open(filename, "r", encoding="utf-8") as file:
                data = json.load(file)

            records = find_event_records(data)

            print(
                f"Saved response: {filename} "
                f"({len(records)} event-date records)"
            )

            if records:
                candidates.append((data, len(records)))

        except (json.JSONDecodeError, OSError) as error:
            print("Could not read", filename, error)

    if not candidates:
        return None

    return max(candidates, key=lambda x: x[1])[0]


# ==================================================
# FETCH API PAGE THROUGH BROWSER SESSION
# ==================================================

def fetch_page(page, page_number):

    url = make_page_url(page_number)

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

                return {
                    status: response.status,
                    text: await response.text()
                };

            } catch (error) {
                return {
                    status: 0,
                    text: String(error)
                };
            }
        }
        """,
        url
    )

    if result["status"] != 200:
        print("API status:", result["status"])
        print("Response:", result["text"][:500])
        return None

    try:
        return json.loads(result["text"])
    except json.JSONDecodeError:
        print("API response was not valid JSON.")
        return None


# ==================================================
# MAIN
# ==================================================

def main():

    os.makedirs("output", exist_ok=True)
    os.makedirs(RAW_FOLDER, exist_ok=True)

    existing = load_existing()

    print("Existing valid records:", len(existing))
    print("Starting Heidelberg Marketing API crawler...")

    captured = []

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)

        context = browser.new_context()

        page = context.new_page()

        # Capture event API responses if the page loads them.
        def on_response(response):

            if "eventDates" not in response.url:
                return

            if response.status != 200:
                print("Captured API status:", response.status)
                return

            try:
                data = response.json()
                count = len(find_event_records(data))

                captured.append(data)

                print(
                    "Captured API response:",
                    count,
                    "event-date records"
                )

            except Exception as error:
                print("Could not parse captured response:", error)

        page.on("response", on_response)

        print("\nOpening calendar:", CALENDAR_URL)

        try:
            page.goto(
                CALENDAR_URL,
                wait_until="domcontentloaded",
                timeout=60000
            )

            page.wait_for_timeout(12000)

        except Exception as error:
            print("Calendar navigation warning:", error)

        # First use a response from this browser session.
        first_page = None

        if captured:
            first_page = max(
                captured,
                key=lambda data: len(find_event_records(data))
            )
            print("\nUsing live browser API response.")

        # If no live response, reuse the previously saved JSON.
        if first_page is None:
            print("\nNo live API response detected.")
            print("Trying previously captured JSON files...")

            first_page = load_saved_api_page()

        if first_page is None:
            print(
                "\nNo usable first page was found. "
                "Crawler stopped without changing the JSONL file."
            )
            browser.close()
            return

        all_records = dict(existing)
        total_api_records = 0

        for page_number in range(1, MAX_PAGES + 1):

            if page_number == 1:
                data = first_page
            else:
                data = fetch_page(page, page_number)

            if data is None:
                print("Could not fetch another page. Stopping.")
                break

            api_records = find_event_records(data)

            if not api_records:
                print("No more event records. Pagination finished.")
                break

            total_api_records += len(api_records)

            print(
                f"Page {page_number}: "
                f"{len(api_records)} event-date records"
            )

            raw_file = os.path.join(
                RAW_FOLDER,
                f"page_{page_number}.json"
            )

            with open(raw_file, "w", encoding="utf-8") as file:
                json.dump(
                    data,
                    file,
                    ensure_ascii=False,
                    indent=2
                )

            new_on_page = 0

            for item in api_records:

                mapped = map_event(item)

                if mapped is None:
                    continue

                key = record_key(mapped)

                if key not in all_records:
                    all_records[key] = mapped
                    new_on_page += 1

            print("New unique records on this page:", new_on_page)
            print("Total unique records so far:", len(all_records))

            if len(api_records) < PAGE_SIZE:
                print("Fewer than 12 records returned. Last page reached.")
                break

            time.sleep(WAIT_SECONDS)

        browser.close()

    # Save the combined JSONL file.
    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:

        for record in all_records.values():
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

    print("\n" + "=" * 50)
    print("CRAWLING FINISHED")
    print("=" * 50)

    print("API event-date records read:", total_api_records)
    print("Total unique JSONL records:", len(all_records))
    print("Output file:", OUTPUT_FILE)
    print("Raw API pages:", RAW_FOLDER)


if __name__ == "__main__":
    main()
