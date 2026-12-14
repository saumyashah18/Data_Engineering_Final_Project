
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urljoin, unquote
from datetime import datetime, timezone
from html import unescape
import json
import re

URL = "https://www.weinheim.de/veranstaltungskalender.html"

OUTPUT = Path("crawler/output/weinheim")
OUTPUT_FILE = OUTPUT / "common_recent.jsonl"

MAX_EVENTS = 300
MAX_BATCHES = 40

START_DATE = "01.01.2025"
END_DATE = "31.12.2027"

completed = set()
image_count = 0

# Resume support
if OUTPUT_FILE.exists():
    with OUTPUT_FILE.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                record = json.loads(line)
                completed.add(record["event_url"])
                image_count += bool(record["image_url"])


def convert_date(value):
    return datetime.strptime(
        value, "%d.%m.%Y"
    ).strftime("%Y-%m-%d")


with sync_playwright() as p:

    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    response = page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=60000
    )

    if not response or response.status != 200:
        raise RuntimeError("Website unavailable")

    page.wait_for_timeout(3000)

    cookie = page.locator(
        ".ccm--decline-cookies"
    ).first

    if cookie.is_visible():
        cookie.click()

    # Set date filters
    page.evaluate("""
    ([startDate, endDate]) => {
        const start = document.querySelector("#von");
        const end = document.querySelector("#bis");

        start.value = startDate;
        end.value = endDate;

        for (const el of [start, end]) {
            el.dispatchEvent(
                new Event("input", {bubbles: true})
            );
            el.dispatchEvent(
                new Event("change", {bubbles: true})
            );
        }
    }
    """, [START_DATE, END_DATE])

    print("Start date:", page.locator("#von").input_value())
    print("End date:", page.locator("#bis").input_value())

    if (
        page.locator("#von").input_value() != START_DATE
        or page.locator("#bis").input_value() != END_DATE
    ):
        raise RuntimeError("Date filters are incorrect")

    page.locator("#filtersuche").click()
    page.wait_for_timeout(4000)

    with OUTPUT_FILE.open("a", encoding="utf-8") as out:

        for batch in range(1, MAX_BATCHES + 1):

            # Extract all visible cards in one browser operation
            cards = page.locator(".zmitemx").evaluate_all("""
            cards => cards.map(card => {
                const text = selector =>
                    card.querySelector(selector)
                        ?.innerText?.trim() || null;

                return {
                    id: card.querySelector(
                        "button.mehr[value]"
                    )?.value,

                    title: text(".titel"),
                    date: text(".zeit"),
                    time: text(".uhr"),
                    venue: text(".ort"),

                    category: Array.from(
                        card.querySelectorAll(".kat")
                    ).map(e => e.innerText.trim())
                     .filter(Boolean).join(", "),

                    images: Array.from(
                        card.querySelectorAll("img")
                    ).flatMap(img => [
                        img.getAttribute("src"),
                        img.getAttribute("data-src"),
                        img.currentSrc
                    ]).filter(Boolean)
                };
            })
            """)

            print(f"\n--- BATCH {batch} ---")
            print("Visible cards:", len(cards))

            for card in cards:

                if not card.get("id") or not card["title"]:
                    continue

                event_url = URL + "#event-" + card["id"]

                if event_url in completed:
                    continue

                dates = re.findall(
                    r"\d{2}\.\d{2}\.\d{4}",
                    card["date"] or ""
                )

                if not dates:
                    continue

                try:
                    start_date = convert_date(dates[0])

                    end_date = (
                        convert_date(dates[1])
                        if len(dates) > 1 else None
                    )
                except ValueError:
                    continue

                # Reject events outside the requested period
                if not (
                    "2025-01-01" <= start_date <= "2027-12-31"
                ):
                    continue

                times = re.findall(
                    r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\b",
                    card["time"] or ""
                )

                times = [
                    t.replace(".", ":").zfill(5)
                    for t in times
                ]

                start_time = times[0] if times else None

                end_time = None

                if len(times) == 2 and re.search(
                    r"\d\s*[-–]\s*\d",
                    card["time"] or ""
                ):
                    end_time = times[1]

                image_url = None

                for src in card["images"]:

                    src = unescape(src)

                    if "/bild/veran/" in unquote(src).lower():
                        image_url = urljoin(URL, src)
                        break

                record = {
                    "source": "Weinheim",
                    "source_url": URL,
                    "event_url": event_url,
                    "title": card["title"],
                    "description": None,
                    "start_date": start_date,
                    "end_date": end_date,
                    "start_time": start_time,
                    "end_time": end_time,
                    "venue": card["venue"],
                    "address": None,
                    "city": None,
                    "category": card["category"] or None,
                    "price": None,
                    "booking_url": None,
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
                image_count += bool(image_url)

                print(
                    f"[{len(completed)}/{MAX_EVENTS}] "
                    f"{card['title']} | "
                    f"Image: {'YES' if image_url else 'NO'}",
                    flush=True
                )

                if len(completed) >= MAX_EVENTS:
                    break

            if len(completed) >= MAX_EVENTS:
                print("Target reached!")
                break

            more = page.locator(
                "button.weitere:visible"
            ).first

            if not more.count():
                print("No more events available")
                break

            old_count = page.locator(".zmitemx").count()

            more.scroll_into_view_if_needed()
            more.click(timeout=10000)

            try:
                page.wait_for_function(
                    """old => document.querySelectorAll(
                        '.zmitemx'
                    ).length > old""",
                    arg=old_count,
                    timeout=15000
                )
            except Exception:
                print("No additional events loaded")
                break

            page.wait_for_timeout(2000)

    browser.close()

print("\n========== FINAL SUMMARY ==========")
print("Total records:", len(completed))
print("Events with images:", image_count)
print("Events without images:", len(completed) - image_count)
print("Output:", OUTPUT_FILE)
