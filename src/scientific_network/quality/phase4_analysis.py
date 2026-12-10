"""Assemble completed D054 analysis stages and freshly measured candidate S1."""
from __future__ import annotations

import argparse
import ast
import gzip
import json
from hashlib import file_digest, sha256
from importlib.metadata import version
import math
from pathlib import Path
import shutil
import subprocess
import yaml

from scientific_network.analysis import fx_cli, fx_report
from scientific_network.collect.storage import read_config, write_json
from scientific_network.quality.phase1 import require
from scientific_network.quality.phase3 import ENRICHED, load, verify
from scientific_network.quality.phase4_binding import BASE_SHA, BASE_VERSION, GRAPH, GRAPH_SHA, GRAPH_VERSION
from scientific_network.quality.provenance import execution_receipt, sha256_file

PHASE3_RUN = Path("reports/runs/WORK-2026-12-10-001")
ORIGINAL = Path("configs/analysis-final-exam-v3.yaml")
FROZEN_FX = Path("reports/final-exam/analysis-v3")
HISTORICAL_COMMIT = "45b070b"
VERSION = "analysis-final-exam-phase4-v1"
S1_FILES = {"smallworld.json", "degree-tail.json", "evolution.json", "summary.csv",
            "path-length-histograms.svg", "degree-distributions.svg", "evolution.svg"}
METHOD_KEYS = ("networks", "random_seed", "small_world", "ranking", "communities", "cores",
               "rising_researchers", "groups", "trends")


def methods(config):
    # YAML 1.1 parses the descriptive key "on" as True. Phase 3 recorded it as JSON "true".
    return json.loads(json.dumps({k: config[k] for k in METHOD_KEYS}))


def validate_s1(root, config, structure, graph_version, graph_sha):
    metadata = load(root / "run-metadata.json")
    require((metadata["graph_version"], metadata["graph_sha256"], metadata["config"])
            == (graph_version, graph_sha, config["version"]) and "smallworld" in metadata["stages"],
            "S1 run metadata does not bind the requested graph and configuration")
    small = root / "smallworld"
    require({p.name for p in small.iterdir()} == S1_FILES, "incomplete S1 artifact inventory")
    sw, tails, evolution = (load(small / name) for name in ("smallworld.json", "degree-tail.json", "evolution.json"))
    seed = config["random_seed"]
    names = config["small_world"]["networks"]
    require((sw["graph_version"], sw["config_version"], sw["seed"]) == (graph_version, config["version"], seed)
            and set(sw["networks"]) == set(tails) == set(names), "S1 graph, config, seed or networks differ")
    for i, name in enumerate(names):
        row, tail, observed = sw["networks"][name], tails[name], structure[name]
        require(row["full_nodes"] == observed["nodes"] and row["full_edges"] == observed["edges"]
                and row["lcc_nodes"] == observed["largest_weak_component"]
                and row["real"]["histogram"] == observed["exact_unweighted_paths_lcc"]["histogram"]
                and math.isclose(row["real"]["clustering"]["average_local"], observed["average_local_clustering_lcc"],
                                 rel_tol=1e-12)
                and tail["degree_counts"] == {k: v for k, v in observed["degree_distribution"].items() if k != "0"}
                and set(tail["comparisons"]) == {"exponential", "lognormal", "truncated_power_law"},
                f"S1 projection or tail differs: {name}")
        for j, kind in enumerate(("erdos_renyi_gnm", "degree_preserving_rewiring")):
            reps = row["baselines"][kind]["replicates"]
            count = config["small_world"]["baselines"][kind]
            start = seed + 100000 * i + 1000 * j
            require([r["seed"] for r in reps] == list(range(start, start + count))
                    and all(math.isfinite(r["L"]) and math.isfinite(r["C"]) for r in reps),
                    f"S1 replicate inventory differs: {name} {kind}")
    require(set(evolution) == set(config["small_world"]["evolution"]["networks"]), "S1 evolution inventory differs")
    for name, rows in evolution.items():
        require([r["year"] for r in rows[:-1]] == config["small_world"]["evolution"]["years"]
                and rows[-1]["match"] and rows[-2]["edges"] == structure[name]["edges"],
                f"S1 cumulative edges differ: {name}")
    return sw, tails


def historical_bytes(path):
    return subprocess.check_output(["git", "show", f"{HISTORICAL_COMMIT}:{path}"])


def frozen_baseline(config, frozen_structure, compressed):
    original = read_config(ORIGINAL)
    require(methods(config) == methods(original), "candidate analysis methods differ from v3")
    # Use the exact historical release member. Later public exports have different redaction metadata.
    compressed_hash = sha256_file(compressed)
    require(compressed_hash == original["input"]["release"]["member_sha256"], "frozen release member differs")
    with gzip.open(compressed, "rb") as stream:
        public_hash = file_digest(stream, "sha256").hexdigest()
    require(public_hash == original["input"]["graph_sha256"]
            and sha256_file(ENRICHED) == original["input"]["source_graph_sha256"],
            "frozen source or decompressed graph differs")

    dependencies = {"numpy": "2.5.4", "powerlaw": "2.0.0", "igraph": "1.0.0"}
    require(all(version(p) == v for p, v in dependencies.items()), "frozen S1 dependency version differs")
    pins = {}
    historical_config = yaml.safe_load(historical_bytes(ORIGINAL))
    require(all(historical_config[k] == original[k] for k in (*METHOD_KEYS, "input", "version")),
            "historical S1 config methods or binding differ")
    pins[str(ORIGINAL)] = sha256_file(ORIGINAL)
    for path in (FROZEN_FX / "run-metadata.json",
                 *(FROZEN_FX / "smallworld" / n for n in sorted(S1_FILES)),
                 Path("src/scientific_network/analysis/smallworld.py"),
                 Path("src/scientific_network/analysis/fx_data.py")):
        digest = sha256(historical_bytes(path)).hexdigest()
        require(sha256_file(path) == digest, f"frozen input or S1 source differs from {HISTORICAL_COMMIT}: {path}")
        pins[str(path)] = digest
    path = Path("src/scientific_network/analysis/fx_cli.py")
    def functions(data):
        return {n.name: ast.dump(n) for n in ast.parse(data).body if isinstance(n, ast.FunctionDef)}
    historical, actual = functions(historical_bytes(path)), functions(path.read_bytes())
    require(all(historical[k] == actual[k] for k in ("stage_smallworld", "_json", "_csv")),
            "frozen S1 stage or serializer differs")
    sw, tails = validate_s1(FROZEN_FX, original, frozen_structure, original["input"]["graph_version"], public_hash)
    return sw, tails, {"historical_commit": HISTORICAL_COMMIT, "frozen_graph_sha256": sha256_file(ENRICHED),
                       "frozen_public_graph_sha256": public_hash, "files": pins, "numeric_dependencies": dependencies,
                       "public_graph_member": str(compressed), "public_graph_member_sha256": compressed_hash,
                       "historical_config_sha256": sha256(historical_bytes(ORIGINAL)).hexdigest(),
                       "seed": original["random_seed"], "s1_stage_ast_equivalent": True}


def validate_phase3():
    phase3_fx = PHASE3_RUN / "final-exam-analysis-v4"
    manifest_path = phase3_fx / "input-manifest.json"
    manifest = load(manifest_path)
    receipt = load(Path("reports/data-quality-phase3-v1/replay-receipt.json"))
    verify(manifest["inputs"])
    verify({str(phase3_fx / file): digest for file, digest in manifest["output_sha256"].items()})
    require({file.removeprefix("candidate/"): digest for file, digest in manifest["output_sha256"].items()
             if file.startswith("candidate/")} == receipt["final_exam_candidate_sha256"],
            "Phase 3 candidate analysis differs from replay receipt")
    release = PHASE3_RUN / "analysis-v1/candidate-release.json"
    derived = PHASE3_RUN / "analysis-v1/candidate-explorer.json"
    verify({str(release): receipt["release_analyses"]["candidate_release_sha256"],
            str(derived): receipt["release_analyses"]["candidate_explorer_byte_identical_sha256"]})
    return phase3_fx, manifest_path, release, derived


def assemble(config_path, s1, output, frozen_public):
    require(not output.exists() and not output.is_symlink(), "analysis output already exists")
    phase3_fx, phase3_manifest, release, derived = validate_phase3()
    config = read_config(config_path)
    require(config["version"] == VERSION and config["input"]["graph"] == str(GRAPH)
            and config["input"]["graph_version"] == GRAPH_VERSION and config["input"]["graph_sha256"] == GRAPH_SHA
            and Path(config["input"]["v4_analysis_for_sanity_check"]) == release, "candidate config binding differs")
    original = read_config(ORIGINAL)
    prior = read_config(phase3_fx / "candidate/analysis-config.json")
    require(methods(config) == methods(original) == methods(prior), "Phase 3/4 methods differ")
    s1_sw, s1_tails = validate_s1(s1, config, load(phase3_fx / "candidate/structural-summary.json")["structure"],
                                   GRAPH_VERSION, GRAPH_SHA)
    frozen, frozen_tails, frozen_proof = frozen_baseline(
        config, load(phase3_fx / "frozen/structural-summary.json")["structure"], frozen_public)
    output.mkdir(parents=True)
    for directory in ("ranking", "communities", "cores", "trends"):
        shutil.copytree(phase3_fx / "candidate" / directory, output / directory)
    shutil.copytree(s1 / "smallworld", output / "smallworld")
    shutil.copyfile(config_path, output / "analysis-config.json")
    shutil.copyfile(phase3_fx / "candidate/structural-summary.json", output / "structural-summary.json")
    phase3_meta = load(phase3_fx / "candidate/run-metadata.json")
    meta = load(s1 / "run-metadata.json")
    meta["stages"] = {**phase3_meta["stages"], **meta["stages"]}
    meta["peak_rss_mb"] = max(meta["peak_rss_mb"], phase3_meta["peak_rss_mb"])
    write_json(output / "run-metadata.json", meta)
    ctx = fx_cli.Context(argparse.Namespace(config=config_path, output=output, graph=GRAPH, v4_analysis=release))
    sanity = fx_cli.stage_sanity(ctx)
    sanity["note"] = "N1–N3 in the candidate enriched graph reconciled against the candidate base analysis."
    (output / "sanity-v4.json").write_text(json.dumps(sanity, indent=1) + "\n")
    fx_report.figures(output)
    comparison = {}
    for name, row in s1_sw["networks"].items():
        old = frozen["networks"][name]
        comparison[name] = {
            "candidate": {"real": row["real"], "baselines": row["baselines"], "decision": row["decision"],
                          "omega": row["omega"], "tail": s1_tails[name]},
            "frozen": {"real": old["real"], "baselines": old["baselines"], "decision": old["decision"],
                       "omega": old["omega"], "tail": frozen_tails[name]},
        }
    write_json(output / "smallworld-comparison.json", comparison)
    lines = ["# Candidate coursework analysis", "",
             f"Graph `{GRAPH_VERSION}`, SHA-256 `{GRAPH_SHA}`. Configuration `{VERSION}`.", "",
             "## S1 results", "",
             "| Network | L candidate / frozen | C candidate / frozen | σ from rewired means candidate / frozen | Rule passes candidate / frozen | Power-law rule passes candidate / frozen |",
             "| --- | --- | --- | --- | --- | --- |"]
    for n, v in comparison.items():
        a, b = v["candidate"], v["frozen"]
        lines.append(f"| {n} | {a['real']['L']:.4f} / {b['real']['L']:.4f} | "
                     f"{a['real']['clustering']['average_local']:.5f} / {b['real']['clustering']['average_local']:.5f} | "
                     f"{a['baselines']['degree_preserving_rewiring']['sigma_from_means']:.3f} / "
                     f"{b['baselines']['degree_preserving_rewiring']['sigma_from_means']:.3f} | "
                     f"{a['decision']['small_world_holds']} / {b['decision']['small_world_holds']} | "
                     f"{a['tail']['power_law_claim_allowed']} / {b['tail']['power_law_claim_allowed']} |")
    lines += ["", "The analysis uses the largest connected component per network and exact observed shortest paths. "
              "Each comparison uses 20 G(n,m) and 20 degree-preserving randomizations. "
              "The latter uses ten rewiring attempts per edge. All graphs use their own null models. "
              "The seeded 2,000-pivot estimate applies to null paths above 30,000 nodes. "
              "Analytic lattice ω is approximate. Degree fits use positive degrees and discrete likelihood-ratio comparisons. "
              "A goodness-of-fit bootstrap was omitted under the declared method.", "",
              "Small-world conclusions depend on the chosen nulls, path bound, and all-replicate clustering rule. "
              "N4 combines different node and edge types, so its clustering and tails describe that projection. "
              "The comparison measures sensitivity to graph corrections within the same corpus.", "",
              "## S2, S3 and trends", "",
              "The verified Phase 3 ranking, personalized PageRank, communities, cores, and trend files are carried forward. "
              "The candidate base sanity check, analysis figures, and stage metadata accompany the tables. "
              "The manifest records the input graph and both runs. Candidate semantic quality is unmeasured.", ""]
    (output / "README.md").write_text("\n".join(lines))
    inputs = {str(p): sha256_file(p) for p in (config_path, phase3_manifest, release, derived,
                                                s1 / "run-metadata.json", *(s1 / "smallworld" / n for n in S1_FILES))}
    write_json(output / "manifest.json", {
        "format": VERSION, "status": "complete", "graph_version": GRAPH_VERSION, "graph_sha256": GRAPH_SHA,
        "base_graph_version": BASE_VERSION, "base_graph_sha256": BASE_SHA, "seed": config["random_seed"],
        "frozen_s1": frozen_proof, "inputs": dict(sorted(inputs.items())),
        "execution": execution_receipt(__spec__.name, configs=(config_path, ORIGINAL)),
        "output_sha256": {str(p.relative_to(output)): sha256_file(p) for p in sorted(output.rglob("*")) if p.is_file()},
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("config", "s1", "output", "frozen-public"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    assemble(args.config, args.s1, args.output, args.frozen_public)
