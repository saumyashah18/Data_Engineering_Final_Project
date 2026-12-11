import requests
import json
import os

url = "https://mein.toubiz.de/api/v1/eventDates?include%5B0%5D=mainImage&include%5B1%5D=price&sorting%5Bproperty%5D=date&unlicensed=1&includeRangeDates=0&includeDateIntervals=0&filter%5BclientIncludingManaged%5D=current&filter%5Belement%5D=&filter%5Bdate%5D%5Bafter%5D=today&filter%5Bdate%5D%5Bbefore%5D=&filter%5Bdate%5D%5BincludeOnDemand%5D=1&preview=266x312&pagination%5BpageSize%5D=12&pagination%5Bpage%5D=1&withChannelContext=1&language=de"

headers = {
    "User-Agent": "Mozilla/5.0"
}

response = requests.get(url, headers=headers, timeout=30)

print("Status:", response.status_code)
print("Content-Type:", response.headers.get("content-type"))

response.raise_for_status()

data = response.json()

os.makedirs("output", exist_ok=True)

with open("output/api_page1.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

print("\nTop-level JSON type:", type(data).__name__)

if isinstance(data, dict):
    print("Top-level keys:", list(data.keys()))

    for key, value in data.items():
        if isinstance(value, list):
            print(f"\nList found under '{key}'")
            print("Number of items:", len(value))

            if value:
                print("\nFirst event:")
                print(json.dumps(value[0], ensure_ascii=False, indent=2)[:5000])

elif isinstance(data, list):
    print("Number of items:", len(data))
    if data:
        print(json.dumps(data[0], ensure_ascii=False, indent=2)[:5000])

print("\nFull response saved to output/api_page1.json")