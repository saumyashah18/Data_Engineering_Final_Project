
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime, timezone
from PIL import Image
from io import BytesIO
import requests
import hashlib
import json
import time

# ================= CONFIGURATION =================

OUTPUT = Path("crawler/output/heidelberg_marketing")

INPUT_FILE = OUTPUT / "common.jsonl"
IMAGE_DIR = OUTPUT / "images"
MANIFEST_FILE = OUTPUT / "image_manifest.jsonl"
ERROR_FILE = OUTPUT / "image_errors.jsonl"

IMAGE_DIR.mkdir(parents=True, exist_ok=True)

# Test with 10 images first
MAX_IMAGES = None

# Enable only after confirming image usage permissions
DOWNLOAD_ALLOWED = True

if not DOWNLOAD_ALLOWED:
    raise SystemExit(
        "Confirm image permissions before enabling downloads."
    )

# ================= LOAD DATA =================

with INPUT_FILE.open(encoding="utf-8") as f:
    records = [
        json.loads(line)
        for line in f
        if line.strip()
    ]

events = [
    record for record in records
    if record.get("image_url")
]

print("Total events:", len(records))
print("Events with images:", len(events))

# ================= RESUME SUPPORT =================

completed = set()

if MANIFEST_FILE.exists():

    with MANIFEST_FILE.open(encoding="utf-8") as f:

        for line in f:

            if line.strip():

                record = json.loads(line)

                if Path(record["local_path"]).is_file():
                    completed.add(record["event_url"])

pending = [
    event for event in events
    if event["event_url"] not in completed
]

if MAX_IMAGES is not None:
    pending = pending[:MAX_IMAGES]

print("Already completed:", len(completed))
print("Images to process:", len(pending))

# ================= DOWNLOAD SETTINGS =================

session = requests.Session()

session.headers.update({
    "User-Agent": "SRH-Data-Engineering-Student-Project"
})

extensions = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "GIF": ".gif"
}

downloaded = 0
reused = 0
failed = 0

# ================= DOWNLOAD LOOP =================

with MANIFEST_FILE.open(
    "a", encoding="utf-8"
) as manifest, ERROR_FILE.open(
    "a", encoding="utf-8"
) as errors:

    for index, event in enumerate(pending, 1):

        image_url = event["image_url"]

        try:

            if urlparse(image_url).scheme not in ("http", "https"):
                raise ValueError("Invalid image URL")

            response = session.get(
                image_url,
                timeout=30
            )

            response.raise_for_status()

            content_type = response.headers.get(
                "Content-Type", ""
            )

            if not content_type.startswith("image/"):
                raise ValueError("Response is not an image")

            # Validate actual image content
            with Image.open(BytesIO(response.content)) as img:

                image_format = img.format
                width, height = img.size

                img.verify()

            if image_format not in extensions:
                raise ValueError("Unsupported image format")

            # Generate unique filename from image content
            checksum = hashlib.sha256(
                response.content
            ).hexdigest()

            extension = extensions[image_format]

            filename = checksum + extension

            image_path = IMAGE_DIR / filename

            # Avoid duplicate image files
            if not image_path.exists():

                image_path.write_bytes(response.content)
                downloaded += 1

                status = "DOWNLOADED"

            else:

                reused += 1
                status = "REUSED"

            # Link image to event
            record = {
                "source": event["source"],
                "event_url": event["event_url"],
                "title": event["title"],
                "image_url": image_url,
                "filename": filename,
                "local_path": str(image_path),
                "size_bytes": image_path.stat().st_size,
                "width": width,
                "height": height,
                "format": image_format,
                "sha256": checksum,
                "downloaded_at": datetime.now(
                    timezone.utc
                ).isoformat()
            }

            manifest.write(
                json.dumps(
                    record,
                    ensure_ascii=False
                ) + "\n"
            )

            manifest.flush()

            completed.add(event["event_url"])

            print(
                f"[{index}/{len(pending)}] "
                f"{status}: {event['title']} | "
                f"{width}x{height}",
                flush=True
            )

        except Exception as e:

            failed += 1

            errors.write(
                json.dumps({
                    "event_url": event["event_url"],
                    "image_url": image_url,
                    "error": str(e)
                }, ensure_ascii=False) + "\n"
            )

            errors.flush()

            print(
                f"[{index}/{len(pending)}] ERROR: {e}",
                flush=True
            )

        time.sleep(2)

session.close()

# ================= FINAL SUMMARY =================

print("\n========== DOWNLOAD SUMMARY ==========")
print("New images downloaded:", downloaded)
print("Duplicate images reused:", reused)
print("Failed downloads:", failed)
print("Total events linked to images:", len(completed))
print("Image folder:", IMAGE_DIR)
print("Manifest:", MANIFEST_FILE)
print("Download process completed!")
