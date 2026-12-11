from playwright.sync_api import sync_playwright
import json
import os

URL = "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender"

os.makedirs("output", exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()

    captured = []

    def handle_response(response):
        if "eventDates" in response.url:
            print("\nEVENT API FOUND!")
            print("Status:", response.status)
            print("URL:", response.url)

            try:
                data = response.json()
                captured.append(data)

                filename = f"output/event_api_{len(captured)}.json"
                with open(filename, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)

                print("Saved:", filename)
                print("Response type:", type(data).__name__)

                if isinstance(data, dict):
                    print("Keys:", list(data.keys()))

                print("Preview:")
                print(json.dumps(data, ensure_ascii=False, indent=2)[:2500])

            except Exception as e:
                print("Could not read JSON:", e)

    page.on("response", handle_response)

    print("Opening Heidelberg Marketing calendar...")
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)

    print("\nWait for the calendar to load.")
    print("If a cookie banner appears, accept cookies in the browser.")
    page.wait_for_timeout(15000)

    print("\nCaptured event API responses:", len(captured))
    print("Press Enter in this terminal when finished.")
    input()

    browser.close()
