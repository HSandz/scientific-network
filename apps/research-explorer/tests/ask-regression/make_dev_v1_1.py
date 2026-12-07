"""Derive the four R9 expectation corrections from the frozen dev questions."""
import json
from pathlib import Path


def main():
    directory = Path(__file__).resolve().parent
    with (directory / "dev-v1.jsonl").open(encoding="utf-8") as src:
        with (directory / "dev-v1.1.jsonl").open("x", encoding="utf-8") as dst:
            for line in src:
                case = json.loads(line)
                expect = case["expect"]
                match case["id"]:
                    case "count-1":
                        expect["collection_total"] = True
                    case "entity-2":
                        expect["row_kind"] = ["Excerpt", "Task"]
                    case "sector-1":
                        expect["entities_per_series"] = expect.pop("filters")["sector"]
                    case "conv-C-3":
                        expect["prior_authors"] = True
                    case _:
                        dst.write(line)
                        continue
                print(json.dumps(case, ensure_ascii=False), file=dst)


if __name__ == "__main__":
    main()
