import collections
import json
import os

root = os.path.expanduser("~/project_data/crawler/output")


def read(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


for src in sorted(os.listdir(root)):
    p = f"{root}/{src}/common.jsonl"
    if not os.path.exists(p):
        continue
    rows = read(p)
    print(f"\n=== {src}: {len(rows)} rows")
    keys = sorted({k for r in rows for k in r})
    for k in keys:
        filled = sum(1 for r in rows if r.get(k) not in (None, "", []))
        print(f"  {k:15s} filled {filled:5d} / {len(rows)}")
    print("  unique event_url:", len({r.get("event_url") for r in rows}))
    for k in ("city", "category", "venue"):
        c = collections.Counter(r.get(k) for r in rows)
        print(f"  top {k}:", c.most_common(5))
    dates = sorted(d for d in (r.get("start_date") for r in rows) if d)
    if dates:
        print("  start_date range:", dates[0], "->", dates[-1])
    print("  price examples:", [r.get("price") for r in rows if r.get("price")][:5])
    m = f"{root}/{src}/image_manifest.jsonl"
    if os.path.exists(m):
        mm = read(m)
        print("  image manifest rows:", len(mm),
              "| unique sha256:", len({x.get("sha256") for x in mm}))