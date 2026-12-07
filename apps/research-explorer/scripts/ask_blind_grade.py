"""Run two independent, tool-disabled Codex passes on an opaque item pool."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory


def grade(job):
    label, chunk, dest, command, prompt = job
    for attempt in (1, 2):
        try:
            proc = subprocess.run(command, input=prompt.read_bytes(), capture_output=True, timeout=600)
            exit_code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as error:
            exit_code, stdout, stderr = 124, error.stdout or b"", error.stderr or b""
        observed, invoked = [], []
        for line in stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") in {"thread.started", "turn.started", "turn.completed", "turn.failed", "error"}:
                observed.append(event)
            kind = (event.get("item") or {}).get("type")
            if kind and kind not in {"reasoning", "agent_message"}:
                invoked.append(kind)
        (dest / f"events-{attempt}.json").write_text(json.dumps(observed, indent=2) + "\n")
        (dest / f"stderr-{attempt}.log").write_bytes(stderr)
        (dest / f"exit-{attempt}").write_text(f"{exit_code}\n")
        reply = dest / "verdicts.json"
        valid = False
        if not invoked and exit_code == 0:
            try:
                output = json.loads(reply.read_bytes())["verdicts"]
                expected = {row["id"] for row in json.loads(chunk.read_bytes())}
                valid = len(output) == len(expected) and {r["id"] for r in output} == expected
            except (ValueError, OSError, KeyError, TypeError):
                pass
        print(f"{label} {chunk.stem} attempt={attempt} exit={exit_code} clean={not invoked} complete={valid}", flush=True)
        if valid:
            return True
        if reply.exists():
            reply.rename(dest / f"incomplete-{attempt}.json")
        if invoked:
            return False
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    root = args.root.resolve()
    rubric = (root / "rubric.txt").read_text(encoding="utf-8")
    chunks = sorted((root / "pool" / "blind").glob("chunk-*.json"))
    if not chunks:
        parser.error("no blinded chunks")
    version = subprocess.check_output(["codex", "--version"], text=True).strip()
    with TemporaryDirectory(prefix="ask-blind-") as scratch:
        jobs = []
        for chunk in chunks:
            for label in ("a", "b"):
                dest = root / "eval" / label / chunk.stem
                dest.mkdir(parents=True)
                prompt = dest / "stdin.txt"
                prompt.write_text(f"{rubric}\n<items>\n{chunk.read_text(encoding='utf-8')}</items>\n", encoding="utf-8")
                cwd = Path(scratch) / f"{label}-{chunk.stem}"
                cwd.mkdir()
                command = [
                    "codex", "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral",
                    "--skip-git-repo-check", "--sandbox", "read-only", "-C", str(cwd),
                    "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "memories",
                    "-m", "gpt-6.2-sol", "-c", 'model_reasoning_effort="medium"', "-c", 'web_search="disabled"',
                    "--json", "--color", "never", "--output-schema", str(root / "schema.json"),
                    "--output-last-message", str(dest / "verdicts.json"), "-",
                ]
                jobs.append((label, chunk, dest, command, prompt))
        (root / "commands.txt").write_text(version + "\n" + "\n".join(
            f"{shlex.join(command)} < {shlex.quote(str(prompt))}" for _, _, _, command, prompt in jobs
        ) + "\n", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            return 0 if all(list(executor.map(grade, jobs))) else 1


if __name__ == "__main__":
    raise SystemExit(main())
