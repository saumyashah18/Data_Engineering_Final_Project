"""ETL: raw JSONL on HDFS -> cleaned PostgreSQL tables.
Run from the repo root:  python etl/load.py
"""
import datetime as dt
import json
import os
import re

import psycopg2
from dotenv import load_dotenv
from hdfs import InsecureClient

load_dotenv()
HDFS = InsecureClient(f"http://{os.environ['MASTER_IP']}:9870",
                      user=os.environ.get("HDFS_USER", "hadoop"))
PG = dict(host=os.environ.get("PG_HOST", "127.0.0.1"),
          port=int(os.environ.get("PG_PORT", "5432")),
          user="de1", password=os.environ["PG_PASSWORD"], dbname="events")

# HDFS folder -> (name in database, calendar URL, fallback city)
SOURCES = {
    "heidelberg_marketing": ("Heidelberg Marketing",
        "https://www.heidelberg-marketing.de/veranstaltungen/veranstaltungskalender", "Heidelberg"),
    "weinheim": ("Weinheim", "https://www.weinheim.de/veranstaltungskalender.html", "Weinheim"),
    "rhein_neckar": ("Rhein-Neckar-Kreis",
        "https://www.rhein-neckar-kreis.de/veranstaltungskalender", None),
}

CAT_EN = {
    "Vortrag": "Lecture", "Sonstiges": "Other", "Waldexkursion": "Forest excursion",
    "Konzert": "Concert", "Sitzung": "Meeting", "Führung": "Guided tour",
    "Ausstellung": "Exhibition", "Theater, Kleinkunst": "Theatre & cabaret",
    "Kinder, Jugend, Theater, Kleinkunst": "Children & youth theatre",
    "Andere, Festivals, Events": "Festivals & other events",
}
KEYWORDS = [  # heuristic, used only when the source gives no category
    (r"weihnachtsmarkt|christmas|markt", "Market"),
    (r"konzert|chor|orchester|band\b|musik|jazz|rock", "Concert"),
    (r"führung|rundgang|tour|spaziergang|schiff|bootsfahrt|kreuzfahrt", "Guided tour"),
    (r"ausstellung|museum|galerie", "Exhibition"),
    (r"theater|kabarett|comedy|lesung|film|kino", "Theatre & cabaret"),
    (r"meditation|yoga|workshop|kurs\b|seminar|vortrag", "Workshop & talk"),
]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+49|0)[\d /()-]{7,}\d")
CITY_RE = re.compile(r"\b\d{5}\s+([A-ZÄÖÜ][^,\d]+?)\s*$")


def read_jsonl(path):
    try:
        with HDFS.read(path, encoding="utf-8") as r:
            text = r.read()
    except Exception as e:
        print("  cannot read", path, "->", e)
        return []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def space(s):
    return re.sub(r"\s+", " ", s).strip() if isinstance(s, str) and s.strip() else None


def fix_city(c):
    c = space(c)
    return c.capitalize() if c and c.isupper() else c


def city_from_address(a):
    m = CITY_RE.search(a or "")
    return m.group(1).strip() if m else None


def infer_category(title, venue):
    text = f"{title} {venue}".lower()
    for pattern, cat in KEYWORDS:
        if re.search(pattern, text):
            return cat
    return "Unspecified"


def scrub(text):
    if not text:
        return None
    text = EMAIL.sub("[email removed]", text)
    return PHONE.sub("[phone removed]", text).strip()


def to_date(s):
    try:
        return dt.date.fromisoformat(s) if s else None
    except ValueError:
        return None


def to_time(s):
    try:
        return dt.time.fromisoformat(s) if s else None
    except ValueError:
        return None


def main():
    conn = psycopg2.connect(**PG)
    cur = conn.cursor()
    cur.execute("TRUNCATE event_media, ticket_prices, events, venues, cities, "
                "categories, sources RESTART IDENTITY CASCADE")
    cache = {"city": {}, "cat": {}, "venue": {}}

    def city_id(name):
        if name not in cache["city"]:
            cur.execute("INSERT INTO cities(name) VALUES (%s) ON CONFLICT (name) "
                        "DO UPDATE SET name = EXCLUDED.name RETURNING city_id", (name,))
            cache["city"][name] = cur.fetchone()[0]
        return cache["city"][name]

    def category_id(name_en, name_de):
        if name_en not in cache["cat"]:
            cur.execute("INSERT INTO categories(name_en, name_de) VALUES (%s,%s) "
                        "ON CONFLICT (name_en) DO UPDATE SET name_en = EXCLUDED.name_en "
                        "RETURNING category_id", (name_en, name_de))
            cache["cat"][name_en] = cur.fetchone()[0]
        return cache["cat"][name_en]

    def venue_id(name, address, cid):
        key = (name, cid)
        if key not in cache["venue"]:
            cur.execute("INSERT INTO venues(name, address, city_id) VALUES (%s,%s,%s) "
                        "ON CONFLICT (name, city_id) DO UPDATE SET name = EXCLUDED.name "
                        "RETURNING venue_id", (name, address, cid))
            cache["venue"][key] = cur.fetchone()[0]
        return cache["venue"][key]

    event_ids = {}
    total = {"events": 0, "dups": 0, "skipped": 0, "media": 0, "media_unmatched": 0}

    for folder, (src_name, base_url, default_city) in SOURCES.items():
        print(f"\n== {src_name}")
        cur.execute("INSERT INTO sources(name, base_url) VALUES (%s,%s) RETURNING source_id",
                    (src_name, base_url))
        source_id = cur.fetchone()[0]

        rows = read_jsonl(f"/data/raw/{folder}/common.jsonl")
        print("  rows read from HDFS:", len(rows))
        for r in rows:
            title, url = space(r.get("title")), r.get("event_url")
            if not title or not url:
                total["skipped"] += 1
                continue
            address = space(r.get("address"))
            city = (fix_city(r.get("city")) or city_from_address(address)
                    or default_city or "Unspecified")
            venue = space(r.get("venue")) or "Unknown venue"
            cat_de = space(r.get("category"))
            inferred = False
            if cat_de:
                cat_en = CAT_EN.get(cat_de, cat_de)
            else:
                cat_en = infer_category(title, venue)
                inferred = cat_en != "Unspecified"
            start = to_date(r.get("start_date"))
            price = r.get("price")
            price = float(price) if isinstance(price, (int, float)) else None
            dedup = (re.sub(r"[^a-z0-9]+", "", title.lower()) + "|" + str(start) + "|"
                     + re.sub(r"[^a-z0-9]+", "", venue.lower()))

            cid = city_id(city)
            cur.execute(
                """INSERT INTO events (source_id, venue_id, category_id, title, description,
                     start_date, end_date, start_time, end_time, is_free, category_inferred,
                     url, dedup_key, scraped_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (source_id, url) DO NOTHING RETURNING event_id""",
                (source_id, venue_id(venue, address, cid), category_id(cat_en, cat_de),
                 title, scrub(r.get("description")), start, to_date(r.get("end_date")),
                 to_time(r.get("start_time")), to_time(r.get("end_time")),
                 None if price is None else price == 0, inferred, url, dedup,
                 r.get("scraped_at")))
            res = cur.fetchone()
            if not res:
                total["dups"] += 1
                continue
            event_ids[(folder, url)] = res[0]
            total["events"] += 1
            if price is not None:
                cur.execute("INSERT INTO ticket_prices(event_id, price_min, price_max) "
                            "VALUES (%s,%s,%s)", (res[0], price, price))

        for m in read_jsonl(f"/data/raw/{folder}/image_manifest.jsonl"):
            eid = event_ids.get((folder, m.get("event_url")))
            if not eid or not m.get("filename"):
                total["media_unmatched"] += 1
                continue
            cur.execute("INSERT INTO event_media(event_id, hdfs_path, sha256, width, height, bytes) "
                        "VALUES (%s,%s,%s,%s,%s,%s)",
                        (eid, f"/data/raw/{folder}/images/{m['filename']}", m.get("sha256"),
                         m.get("width"), m.get("height"), m.get("size_bytes")))
            total["media"] += 1

    conn.commit()
    print("\nSUMMARY", total)
    for table in ["sources", "cities", "categories", "venues", "events",
                  "ticket_prices", "event_media"]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        print(f"  {table:14s} {cur.fetchone()[0]}")
    cur.execute("SELECT COUNT(*) FROM events WHERE start_date IS NULL")
    print("  events without a date:", cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM events WHERE category_inferred")
    print("  events with inferred category:", cur.fetchone()[0])
    conn.close()


if __name__ == "__main__":
    main()