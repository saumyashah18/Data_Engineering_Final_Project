# Data Engineering Final Project
## Data Collection Handover

Contributor: Ayaan
Group: B-06
Date: 12 December 2026

## Data Sources

1. Heidelberg Marketing
2. Rhein-Neckar-Kreis
3. Weinheim

## Final Results

| Source | Records | Image Mappings | Image Files |
|---|---:|---:|---:|
| Heidelberg Marketing | 875 | 647 | 141 |
| Rhein-Neckar-Kreis | 472 | 216 | 127 |
| Weinheim | 300 | 239 | 119 |
| Total | 1647 | 1102 | 387 |

Total image storage: 61.25 MiB.

## Technologies Used

- Python
- Playwright
- Requests
- Pillow
- JSONL
- SHA-256 image deduplication
- Ubuntu
- VS Code Remote SSH

## Dataset Structure

Each source contains:

- common.jsonl: Event records
- image_manifest.jsonl: Event-to-image mappings
- images/: Downloaded image files

All event records follow the agreed 17-field schema.

## Validation Results

- Valid schema records: 1647
- Invalid schema records: 0
- Missing image files: 0
- Unmatched manifest entries: 0
- Duplicate event URLs within each source: 0

## Known Limitations

- Two Heidelberg event pages failed scraping.
- 545 events do not contain image URLs.
- Some event fields are unavailable and stored as null.
- Heidelberg contains recurring or potentially duplicate events.
- Cross-source deduplication is required during ETL.
- Weinheim event URLs use generated internal identifiers.
- Image redistribution requires appropriate permission.
- Manifest local paths may need updating on another machine.

## Next Pipeline Stages

- Upload datasets and permitted images to HDFS.
- Perform data cleaning and deduplication using PySpark.
- Transform data into PostgreSQL tables.
- Execute business analytics queries.
