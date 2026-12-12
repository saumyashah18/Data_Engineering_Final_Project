
"""Upload a local folder into HDFS, preserving its directory structure.

Usage:
    python crawler/upload_to_hdfs.py <local_root> [hdfs_target]

Example:
    python crawler/upload_to_hdfs.py ~/project_data/crawler/output /data/raw
"""

import os
import sys
from hdfs import InsecureClient
from dotenv import load_dotenv

load_dotenv()

# 1. Check configuration
master_ip = os.getenv("MASTER_IP")
hdfs_user = os.getenv("HDFS_USER", "hadoop")

if not master_ip:
    print("ERROR: MASTER_IP is missing from your .env file.")
    sys.exit(1)

# 2. Check command-line arguments
if len(sys.argv) < 2:
    print("Usage: python crawler/upload_to_hdfs.py <local_root> [hdfs_target]")
    sys.exit(1)

root = os.path.abspath(os.path.expanduser(sys.argv[1]))
target = sys.argv[2] if len(sys.argv) > 2 else "/data/raw"
target = "/" + target.strip("/")

if not os.path.isdir(root):
    print(f"ERROR: Local folder does not exist: {root}")
    sys.exit(1)

# 3. Connect to WebHDFS
webhdfs_url = f"http://{master_ip}:9870"
print(f"Connecting to: {webhdfs_url}")
print(f"Local folder: {root}")
print(f"HDFS destination: {target}")

try:
    client = InsecureClient(webhdfs_url, user=hdfs_user)
    client.status("/")
    client.makedirs(target)
except Exception as e:
    print("ERROR: Could not connect to HDFS or create destination.")
    print(e)
    sys.exit(1)

# 4. Find files
skip_extensions = {".py", ".pyc", ".log", ".zip"}
uploaded = 0
skipped = 0
failed = 0
total = 0

for folder, dirs, files in os.walk(root):
    # Ignore hidden directories
    dirs[:] = [d for d in dirs if not d.startswith(".")]

    for name in files:
        if name.startswith("."):
            continue

        if os.path.splitext(name)[1].lower() in skip_extensions:
            continue

        local_path = os.path.join(folder, name)
        relative_path = os.path.relpath(local_path, root).replace(os.sep, "/")
        hdfs_path = f"{target}/{relative_path}"

        total += 1

        try:
            # Create the required HDFS parent directory
            parent = hdfs_path.rsplit("/", 1)[0]
            client.makedirs(parent)

            local_size = os.path.getsize(local_path)
            remote_status = client.status(hdfs_path, strict=False)

            # Skip only when an existing file has the same size
            if remote_status and remote_status.get("length") == local_size:
                skipped += 1
                continue

            # Upload or replace a file with a different size
            with open(local_path, "rb") as file_handle:
                client.write(
                    hdfs_path,
                    data=file_handle,
                    overwrite=True
                )

            uploaded += 1

        except Exception as e:
            failed += 1
            print(f"FAILED: {relative_path}: {e}")

        if total % 50 == 0:
            print(
                f"Checked={total} uploaded={uploaded} "
                f"skipped={skipped} failed={failed}"
            )

print("\n========== UPLOAD SUMMARY ==========")
print(f"Local files checked: {total}")
print(f"Uploaded: {uploaded}")
print(f"Skipped (same size): {skipped}")
print(f"Failed: {failed}")
print(f"HDFS destination: {target}")
print("====================================")
