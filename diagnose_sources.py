
import json
from pathlib import Path

from data_bridge import load_shared_records

ROOT = Path(__file__).resolve().parent
SYNTHETIC = ROOT / "data" / "synthetic"

files = [
    SYNTHETIC / "expected_extractions.json",
    SYNTHETIC / "raw_conversations.json",
]

print("\n========== PROJECT DATA DIAGNOSTIC ==========")

for path in files:
    print(f"\nFile: {path}")
    print("Exists:", path.exists())

    if not path.exists():
        continue

    print("Size:", path.stat().st_size, "bytes")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))

        if isinstance(data, dict):
            print("JSON keys:", list(data.keys()))

            if "extractions" in data:
                print("Extraction count:", len(data["extractions"]))

            if "conversations" in data:
                print("Conversation count:", len(data["conversations"]))

        elif isinstance(data, list):
            print("Records:", len(data))

    except Exception as error:
        print("JSON reading error:", error)

print("\n========== SHARED DATABASE ==========")

try:
    records = load_shared_records()
    print("Shared CRM records:", len(records))

    if records:
        print("First record:", records[0])

except Exception as error:
    print("Database error:", error)

print("\n========== END DIAGNOSTIC ==========")
