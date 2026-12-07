import json, time, subprocess, datetime, pathlib
from playwright.sync_api import sync_playwright

URL = "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender"
COMPOSE = ["docker", "compose", "-f", "cluster/docker-compose.yml"]
MAX_EVENTS = 30          # small for the trial
OUT = pathlib.Path("data")
OUT.mkdir(exist_ok=True)

def txt(card, selector):
    loc = card.locator(selector)
    return loc.first.inner_text().strip() if loc.count() else None

def main():
    records = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent="DE1-student-project (contact: your@email.com)")
        page.goto(URL)
        page.wait_for_timeout(5000)

        cards = page.locator("CSS_FOR_EVENT_CARD")      # <- replace
        n = min(cards.count(), MAX_EVENTS)
        print("cards found:", cards.count())
        for i in range(n):
            c = cards.nth(i)
            link = c.locator("a").first
            img = c.locator("img")
            records.append({
                "title": txt(c, "CSS_TITLE"),            # <- replace
                "date_text": txt(c, "CSS_DATE"),         # <- replace
                "venue": txt(c, "CSS_VENUE"),            # <- replace
                "category": txt(c, "CSS_CATEGORY"),      # <- replace
                "url": link.get_attribute("href") if link.count() else None,
                "image_url": img.first.get_attribute("src") if img.count() else None,
                "source": "heidelberg_marketing",
                "scraped_at": datetime.datetime.utcnow().isoformat(),
            })
            time.sleep(0.3)
        browser.close()

    out_file = OUT / "events_hm.jsonl"
    with open(out_file, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"saved {len(records)} records to {out_file}")

    day = datetime.date.today().isoformat()
    dest = f"/data/raw/heidelberg_marketing/events/dt={day}"
    subprocess.run(COMPOSE + ["cp", str(out_file), "namenode:/tmp/events_hm.jsonl"], check=True)
    subprocess.run(COMPOSE + ["exec", "namenode", "hdfs", "dfs", "-mkdir", "-p", dest], check=True)
    subprocess.run(COMPOSE + ["exec", "namenode", "hdfs", "dfs", "-put", "-f",
                              "/tmp/events_hm.jsonl", dest], check=True)
    print("uploaded to HDFS:", dest)

if __name__ == "__main__":
    main()