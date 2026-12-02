"""Read a redacted graph export bound to its public data manifest."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator

from scientific_network.contracts import EvidenceKind, EvidenceRecord, GraphArtifact


class RedactedTopicEvidence(EvidenceRecord):
    kind: Literal[EvidenceKind.INFERRED_TOPIC]
    excerpt: None = None
    excerpt_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]

    def _has_topic_support(self) -> bool:
        return bool(self.excerpt_sha256)


class PublicGraphArtifact(GraphArtifact):
    evidence: list[EvidenceRecord | RedactedTopicEvidence]

    @field_validator("evidence")
    @classmethod
    def require_redaction(cls, evidence: list[EvidenceRecord | RedactedTopicEvidence]) -> list[EvidenceRecord | RedactedTopicEvidence]:
        if any(record.excerpt for record in evidence):
            raise ValueError("public core evidence must omit excerpts")
        return evidence


def read_public_graph(path: Path, manifest_path: Path) -> tuple[dict, str, str]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("graph"), dict):
        raise ValueError("expected a public data release manifest")
    graph_info = manifest["graph"]
    asset_path = graph_info.get("path")
    files = manifest.get("files")
    if not isinstance(asset_path, str) or not isinstance(files, list):
        raise ValueError("public data manifest is missing its graph asset")
    entries = [entry for entry in files if isinstance(entry, dict) and entry.get("path") == asset_path]
    data = path.read_bytes()
    file_sha256 = sha256(data).hexdigest()
    if len(entries) != 1 or entries[0].get("sha256") != file_sha256 or entries[0].get("bytes") != len(data):
        raise ValueError("public graph size or SHA-256 does not match the manifest")
    try:
        graph = json.loads(gzip.decompress(data))
    except (OSError, EOFError) as exc:
        raise ValueError("expected a gzip-compressed public graph JSON file") from exc
    if not isinstance(graph, dict):
        raise ValueError("expected a public graph JSON object")
    metadata = graph.get("public_release")
    public_sha256 = graph_info.get("public_base_layer_sha256")
    if (
        not isinstance(metadata, dict)
        or not isinstance(public_sha256, str)
        or metadata.get("base_layer_sha256") != public_sha256
        or metadata.get("release_id") != manifest.get("release_id")
        or metadata.get("derived_from_graph_sha256") != manifest.get("source_graph_sha256")
        or graph.get("base_layer_sha256") != graph_info.get("source_base_layer_sha256")
        or graph.get("graph_version") != manifest.get("graph_version")
        or graph.get("base_graph_version") != manifest.get("base_graph_version")
    ):
        raise ValueError("public graph provenance does not match the manifest")
    return graph, file_sha256, public_sha256
