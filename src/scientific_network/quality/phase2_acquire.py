"""Fetch an explicit, bounded list of public sources for offline Phase 2."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def acquire(plan, output):
    rows = json.loads(plan.read_bytes())
    urls = [row["url"] for row in rows]
    if len(urls) > 30 or len(set(urls)) != len(urls):
        raise ValueError("request budget is 30 unique public URLs per acquisition")
    if any(urlsplit(url).scheme != "https" or urlsplit(url).username for url in urls):
        raise ValueError("public HTTPS URLs required")
    output.mkdir(parents=True)
    (output / "objects").mkdir()
    failures = {}
    with (output / "requests.jsonl").open("x", encoding="utf-8") as stream:
        for row in rows:
            route = row["route"]
            status, sha, error = None, None, None
            timestamp = datetime.now(timezone.utc).isoformat()
            if failures.get(route, 0) >= 2:
                error = "route_stopped_after_two_failures"
            else:
                try:
                    request = Request(row["url"], headers={"User-Agent": "ScientificNetworkCoursework/1.0"})
                    with urlopen(request, timeout=15) as response:
                        status = response.status
                        body = response.read(8_000_001)
                    if len(body) > 8_000_000:
                        raise ValueError("response_exceeds_byte_budget")
                    sha = hashlib.sha256(body).hexdigest()
                    path = output / "objects" / sha
                    if not path.exists():
                        with path.open("xb") as saved:
                            saved.write(body)
                except (URLError, ValueError, TimeoutError) as exc:
                    status = exc.code if isinstance(exc, HTTPError) else status
                    error = type(exc).__name__
                    failures[route] = failures.get(route, 0) + (2 if status == 429 else 1)
                time.sleep(1)
            print(json.dumps({**row, "retrieved_at": timestamp, "status": status,
                              "sha256": sha, "error": error}, sort_keys=True), file=stream, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    acquire(args.plan, args.output)
