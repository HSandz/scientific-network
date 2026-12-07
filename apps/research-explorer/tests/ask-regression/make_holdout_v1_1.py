"""Derive the 7 December 2026 mechanical correction without displaying questions."""
import json
from pathlib import Path


def main():
    directory = Path(__file__).resolve().parent
    cases = keys_removed = empty_objects_removed = 0
    with (directory / "holdout-v1.jsonl").open(encoding="utf-8") as src:
        with (directory / "holdout-v1.1.jsonl").open("x", encoding="utf-8") as dst:
            for line in src:
                case = json.loads(line)
                cases += 1
                filters = case["expect"].get("filters")
                if filters and "is_core" in filters:
                    del filters["is_core"]
                    keys_removed += 1
                    if not filters:
                        del case["expect"]["filters"]
                        empty_objects_removed += 1
                print(json.dumps(case, ensure_ascii=False, separators=(",", ":")), file=dst)
    print(json.dumps({
        "cases": cases, "keys_removed": keys_removed, "empty_filter_objects_removed": empty_objects_removed,
    }))


if __name__ == "__main__":
    main()
