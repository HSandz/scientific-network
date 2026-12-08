"""Shared blind pooling, verdict reading, and paired scoring helpers for Ask evaluations."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import random
from typing import Any

VERDICTS = ("correct_and_complete", "partial", "incorrect", "unverifiable")


def write_json(path: Path, data: Any, *, indent: int | None = None, overwrite: bool = False) -> None:
    mode = "w" if overwrite else "x"
    with path.open(mode, encoding="utf-8") as stream:
        if indent is None:
            json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(data, stream, ensure_ascii=False, indent=indent)
        stream.write("\n")


def make_pool(bundles: dict[str, list[dict[str, Any]]], seed: int) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Shuffle matching cases and export only the evidence visible to each evaluator."""
    entries = []
    questions_by_case = None
    for system, items in bundles.items():
        questions = {item["id"]: item["question"] for item in items}
        if not questions or len(questions) != len(items):
            raise ValueError(f"{system}: missing or duplicate cases")
        if questions_by_case is None:
            questions_by_case = questions
        if questions != questions_by_case:
            raise ValueError(f"{system}: cases or questions differ from the reference")
        entries.extend((system, item) for item in items)

    rng = random.Random(seed)
    rng.shuffle(entries)
    pool, key = [], {}
    for system, item in entries:
        opaque = f"{rng.getrandbits(96):024x}"
        if opaque in key:
            raise ValueError("duplicate opaque ID")
        key[opaque] = {"system": system, "case": item["id"]}
        pool.append({"id": opaque, **{k: item[k] for k in ("question", "answer", "returned_rows")}})
    return pool, key


def write_pool_chunks(
    entries: list[dict[str, Any]],
    key: dict[str, dict[str, Any]],
    *,
    blind_dir: Path,
    private_dir: Path,
    chunk_size: int = 27,
    indent: int | None = None,
    overwrite: bool = False,
) -> int:
    blind_dir.mkdir(parents=True, mode=0o700, exist_ok=overwrite)
    private_dir.mkdir(parents=True, mode=0o700, exist_ok=overwrite)
    write_json(private_dir / "key.json", key, indent=indent, overwrite=overwrite)
    chunks = 0
    for start in range(0, len(entries), chunk_size):
        chunks += 1
        write_json(
            blind_dir / f"chunk-{chunks:02}.json",
            entries[start:start + chunk_size],
            indent=indent,
            overwrite=overwrite,
        )
    return chunks


def read_verdicts(paths: list[Path], key: dict[str, Any]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for path in paths:
        for item in json.loads(path.read_text(encoding="utf-8"))["verdicts"]:
            opaque, verdict, reason = (item[k] for k in ("id", "verdict", "reason"))
            if opaque not in key or opaque in result or verdict not in VERDICTS or not reason.strip():
                raise ValueError(f"invalid or duplicate verdict for {opaque}")
            result[opaque] = {"verdict": verdict, "reason": reason.strip()}
    if result.keys() != key.keys():
        raise ValueError(f"missing {len(key.keys() - result.keys())} verdicts")
    return result


def paired_stats(a: list[str], b: list[str]) -> dict[str, Any]:
    n = len(a)
    agreed = sum(x == y for x, y in zip(a, b, strict=True))
    counts_a, counts_b = Counter(a), Counter(b)
    chance = sum(counts_a[v] * counts_b[v] for v in VERDICTS) / (n * n)
    return {
        "a": {v: counts_a[v] for v in VERDICTS},
        "b": {v: counts_b[v] for v in VERDICTS},
        "agreed": agreed,
        "items": n,
        "agreement": agreed / n,
        "kappa": (agreed / n - chance) / (1 - chance) if chance < 1 else None,
    }


def paired_changes(
    baseline: dict[str, dict[str, dict[str, str]]],
    candidate: dict[str, dict[str, dict[str, str]]],
    system: str,
    *,
    reference: str = "r9",
) -> dict[str, Any]:
    complete = VERDICTS[0]
    changes: dict[str, Any] = {}
    for case, before in sorted(baseline.items()):
        after = candidate[case]
        previous = [before[g]["verdict"] for g in ("a", "b")]
        current = [after[g]["verdict"] for g in ("a", "b")]
        if previous == current:
            continue
        flip = [(y == complete) - (x == complete) for x, y in zip(previous, current)]
        if flip[0] == flip[1] == 1:
            agreement = "gain"
        elif flip[0] == flip[1] == -1:
            agreement = "loss"
        elif previous[0] == previous[1] and current[0] == current[1]:
            agreement = "other agreed transition"
        else:
            agreement = None
        changes[case] = {"agreement": agreement, reference: before, system: after}
    return changes


def score_systems(
    key: dict[str, dict[str, Any]],
    judges: dict[str, dict[str, dict[str, str]]],
    system_names: tuple[str, ...] | list[str],
    *,
    subset_ids: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    pool_ids = subset_ids if subset_ids is not None else list(key)
    counts = {
        name: paired_stats(
            *([result[i]["verdict"] for i in pool_ids if key[i]["system"] == name] for result in judges.values())
        )
        for name in system_names
    }
    paired = paired_stats(*([result[i]["verdict"] for i in pool_ids] for result in judges.values()))
    return counts, paired


def per_case_verdicts(
    key: dict[str, dict[str, Any]],
    judges: dict[str, dict[str, dict[str, str]]],
    system_names: tuple[str, ...] | list[str],
) -> dict[str, dict[str, Any]]:
    return {
        name: {
            entry["case"]: {g: judges[g][opaque] for g in judges}
            for opaque, entry in key.items() if entry["system"] == name
        }
        for name in system_names
    }
