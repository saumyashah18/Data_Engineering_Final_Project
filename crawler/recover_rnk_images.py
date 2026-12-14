
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urljoin
import json
import shutil

FOLDER = Path("crawler/output/rhein_neckar")

INPUT = FOLDER / "common.jsonl"
BACKUP = FOLDER / "common_before_images.jsonl"
OUTPUT = FOLDER / "common_with_images.jsonl"

# Protect existing data
if not BACKUP.exists():
    shutil.copy2(INPUT, BACKUP)

with INPUT.open(encoding="utf-8") as f:
    events = [
        json.loads(line)
        for line in f
        if line.strip()
    ]

found = 0
missing = 0
failed = 0

with sync_playwright() as p:

    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    with OUTPUT.open("w", encoding="utf-8") as out:

        for i, event in enumerate(events, 1):

            try:
                if not event.get("image_url"):

                    response = page.goto(
                        event["event_url"],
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

                    for img in detail.locator("img").all():

                        src = img.get_attribute("src")

                        if not src:
                            continue

                        # Select actual event photographs
                        if "/bild/Veran/" not in src:
                            continue

                        event["image_url"] = urljoin(
                            page.url, src
                        )

                        break

                    page.wait_for_timeout(2000)

                if event.get("image_url"):
                    found += 1
                    status = "IMAGE FOUND"
                else:
                    missing += 1
                    status = "NO IMAGE"

            except Exception as e:
                failed += 1
                status = f"ERROR: {e}"

            out.write(
                json.dumps(event, ensure_ascii=False)
                + "\n"
            )

            out.flush()

            print(
                f"[{i}/{len(events)}] "
                f"{status}: {event['title']}"
            )

    browser.close()

print("\n========== IMAGE SUMMARY ==========")
print("Total events:", len(events))
print("Events with images:", found)
print("Events without images:", missing)
print("Failed requests:", failed)
print("Output:", OUTPUT)
print("Original data preserved:", INPUT)
print("Backup:", BACKUP)
