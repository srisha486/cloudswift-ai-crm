import json

with open("data/synthetic/expected_extractions.json", encoding="utf-8") as f:
    data = json.load(f)

for i, item in enumerate(data.get("extractions", [])[:3], 1):
    print(f"\nRECORD {i}")
    print("DEALS:", item.get("deals"))
    print("STAGE SIGNAL:", item.get("stage_signal"))
    print("NULL FIELDS:", item.get("null_fields"))