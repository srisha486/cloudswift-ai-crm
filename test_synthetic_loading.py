from src.score_risk_ui import _load_common_synthetic_records

print("\n========== SYNTHETIC LOADING TEST ==========")

try:
    records = _load_common_synthetic_records()

    print("Records successfully loaded:", len(records))

    if records:
        print("\nFields in the first record:")
        print(list(records[0].keys()))

        print("\nFirst 5 records - selected fields only:")
        for record in records[:5]:
            print({
                key: record.get(key)
                for key in ["deal_name", "company", "stage", "value"]
                if key in record
            })
    else:
        print("No deal records were generated from the synthetic dataset.")

except Exception as error:
    print("ERROR:", repr(error))

print("\n========== TEST COMPLETE ==========")