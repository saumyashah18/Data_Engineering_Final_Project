"""Mirror a local data folder into HDFS (resume-safe).
Usage: python crawler/upload_to_hdfs.py <local_root> [hdfs_target=/data/raw]
"""
import os
import sys
from dotenv import load_dotenv
from hdfs import InsecureClient

load_dotenv()
client = InsecureClient(f"http://{os.environ['MASTER_IP']}:9870",
                        user=os.environ.get("HDFS_USER", "hadoop"))

root = sys.argv[1]
target = sys.argv[2] if len(sys.argv) > 2 else "/data/raw"
SKIP = {".py", ".pyc", ".log", ".zip", ".ds_store"}
done = skipped = failed = 0

for folder, _, files in os.walk(root):
    for name in files:
        if os.path.splitext(name)[1].lower() in SKIP or name.startswith("."):
            continue
        local = os.path.join(folder, name)
        rel = os.path.relpath(local, root).replace(os.sep, "/")
        dest = f"{target}/{rel}"
        try:
            st = client.status(dest, strict=False)
            if st and st["length"] == os.path.getsize(local):
                skipped += 1
                continue
            with open(local, "rb") as fh:
                client.write(dest, data=fh, overwrite=True)
            done += 1
        except Exception as e:
            failed += 1
            print("FAILED", rel, e)
        if (done + skipped + failed) % 100 == 0:
            print(f"uploaded={done} skipped={skipped} failed={failed}")

print(f"finished: uploaded={done} skipped={skipped} failed={failed}")