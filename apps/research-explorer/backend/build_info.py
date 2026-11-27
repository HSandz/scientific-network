"""Identify the backend code a process is running.

The id is a hash of the backend sources, taken once at import, so a server started before
an edit keeps reporting the old value. The frontend computes the same hash from the
checkout (``frontend/scripts/api-build.mjs``); keep the two file rules identical.
"""

import hashlib
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
# (directory, recurse). Tests and offline scripts do not change what the API serves.
SOURCE_DIRS: tuple[tuple[str, bool], ...] = (
    ("apps/research-explorer/backend", False),
    ("apps/research-explorer/backend/api", False),
    ("apps/research-explorer/backend/models", False),
    ("apps/research-explorer/backend/repositories", False),
    ("apps/research-explorer/backend/services", False),
    ("src/scientific_network/rag", True),
)


def compute_api_build(root: Path = REPO_ROOT) -> str:
    """Return 12 hex characters over the sorted (path, content) pairs, or "" if unknown."""
    files: list[tuple[str, Path]] = []
    for directory, recurse in SOURCE_DIRS:
        base = root / directory
        if not base.is_dir():
            return ""
        found = base.rglob("*.py") if recurse else base.glob("*.py")
        files.extend((path.relative_to(root).as_posix(), path) for path in found)
    digest = hashlib.sha256()
    for relative, path in sorted(files):
        digest.update(relative.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()[:12]


API_BUILD = compute_api_build()
