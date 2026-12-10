"""Run the multi-hop check on Modal: the committed branch against another commit, five minutes at most.

    modal run apps/research-explorer/scripts/ask_multihop_modal.py --out reports/runs/<work-id>

``--thinking`` turns reasoning on for "new" only: with ``MULTIHOP_BASE=HEAD`` that is the one difference.
``--bench dev`` runs ``multihop-benchmark-v1`` instead, at HEAD only: "base" without reasoning, "new" with it.
``--sets v4`` runs only those question sets. ``MULTIHOP_BASE`` names the commit to compare with (default ``main``).
Uses the pinned llama.cpp image and GGUF files of ``ops/llm``. Models, graph and code go into the image, which is
built without a GPU. Only committed files and the public data release are used; no credentials are sent.
"""
import os
import subprocess
import tempfile
from pathlib import Path

import modal

LLAMA = "ghcr.io/ggml-org/llama.cpp:server-cuda@sha256:f8e7c336e3660804f6bc35a4147dbfdf1ddae9b7c3c50d412fab49b323e28fea"
HF = "https://huggingface.co/unsloth"
MODELS = {
    "qwen3.5-4b-q4_k_m": (f"{HF}/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf",
                          "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
    "qwen3.5-9b-q4_k_m": (f"{HF}/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/Qwen3.5-9B-Q4_K_M.gguf",
                          "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"),
}
DATA = "https://github.com/HSandz/scientific-network/releases/download/data-v1/research-trend-navigator-data-v1.tar.gz"
# The released file; nodes, edges and affiliations equal those the references were counted from.
GRAPH_SHA = "445bd8178d3bd5c943c7fe3b3bc582fee174c49988c1bbfe74e3196c1d5f2715"
PATHS = ["src", "configs", "reports/final-exam/rag-v1", "reports/final-exam/analysis-v2",
         "data/manifests/multihop-check-v1", "data/manifests/multihop-check-v2", "data/manifests/multihop-check-v3", "data/manifests/multihop-check-v4", "data/manifests/multihop-check-v5", "data/manifests/multihop-benchmark-v1", "apps/research-explorer/scripts/ask_multihop_eval.py"]
SCRIPT = "apps/research-explorer/scripts/ask_multihop_eval.py"
LIMIT_S = 300
SLOTS = 16

app = modal.App("navigator-multihop-check")
image = (
    modal.Image.from_registry(LLAMA, setup_dockerfile_commands=[
        "ENTRYPOINT []", "RUN apt-get update && apt-get install -y python3 python3-pip python3-venv curl",
        "ENV PIP_BREAK_SYSTEM_PACKAGES=1"])
    .run_commands(*[f"mkdir -p /m && curl -sSL --fail -o /m/{name}.gguf {url} && echo '{sha}  /m/{name}.gguf' | sha256sum -c"
                    for name, (url, sha) in MODELS.items()])
    .run_commands(
        f"curl -sSL --fail {DATA} | tar xzO research-trend-navigator-data-v1/graph/enriched-graph-v3.public.json.gz "
        f"| gunzip > /graph.json && echo '{GRAPH_SHA}  /graph.json' | sha256sum -c")
    .run_commands("ln -sf /usr/bin/python3 /usr/local/bin/python")
)
if modal.is_local():
    root = Path(__file__).resolve().parents[3]
    staged = Path(tempfile.mkdtemp())
    subprocess.run(["uv", "export", "--locked", "--no-dev", "--extra", "api", "--no-emit-project", "--no-hashes", "-q", "-o",
                    str(staged / "requirements.txt")], cwd=root, check=True, stdout=subprocess.DEVNULL)
    image = image.add_local_file(staged / "requirements.txt", "/requirements.txt", copy=True).run_commands(
        "python -m pip install -q --ignore-installed -r /requirements.txt")
    for label, ref, paths in (("new", "HEAD", PATHS), ("base", os.environ.get("MULTIHOP_BASE", "main"), ["src"])):
        subprocess.run(["git", "archive", "--format=tar", "-o", str(staged / f"{label}.tar"), ref, *paths], cwd=root, check=True)
        image = image.add_local_file(staged / f"{label}.tar", f"/{label}.tar", copy=True)
    image = image.run_commands(
        "mkdir -p /new /base && tar xf /new.tar -C /new && cp -r /new/. /base/ && rm -rf /base/src && tar xf /base.tar -C /base",
        "for v in new base; do cd /$v && PYTHONPATH=src python3 -c 'import scientific_network.rag.agent, scientific_network.rag.tools, "
        "scientific_network.rag.llm; print(scientific_network.rag.agent.AGENT_PROMPT_VERSION)'; done",
    )


@app.function(image=image, gpu=["L4", "A10"], cpu=4, memory=8192, timeout=2 * LIMIT_S, retries=0, max_containers=8)
def evaluate(model: str, labels: list[str], shard: str = "1/1", sets: str = "", thinking: bool = False, only: str = "", bench: str = "", limit: int = LIMIT_S) -> dict[str, str]:
    import os
    import time
    import urllib.request

    for old in Path("/out").glob("*.jsonl"):  # Modal may hand this machine a second shard
        old.unlink()
    started = time.monotonic()
    server = subprocess.Popen(
        ["/app/llama-server", "--model", f"/m/{model}.gguf", "--alias", model, "--n-gpu-layers", "99", "--ctx-size", str(10240 * SLOTS),
         "--parallel", str(SLOTS), "--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--jinja", "--reasoning-budget", "1024",
         "--host", "127.0.0.1", "--port", "8080"], cwd="/app", stdout=open("/server.log", "w"), stderr=subprocess.STDOUT)
    while True:
        try:
            if urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2).status == 200:
                break
        except OSError:
            if server.poll() is not None or time.monotonic() - started > 90:
                raise RuntimeError("server did not start:\n" + Path("/server.log").read_text()[-3000:]) from None
            time.sleep(1)
    used = int(subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]).split()[0])
    print(f"{model}: ready after {time.monotonic() - started:.0f} s, GPU memory {used} MiB", flush=True)
    if used < 2000:
        raise RuntimeError("the model is not on the GPU")
    left = limit - 25 - (time.monotonic() - started)
    runs = [subprocess.Popen(
        ["python3", "-m", "scientific_network.evaluation.multihop_benchmark", "run", "--split", bench, "--graph", "/graph.json", "--model", model,
         "--out", f"/out/{label}-{model[8:10]}.jsonl", "--workers", str(SLOTS), "--shard", shard, "--only", only, "--limit-s", str(left - 30),
         *(["--thinking"] if label == "new" else [])], cwd="/new", env={**os.environ, "PYTHONPATH": "src"})
        for label in labels] if bench else [subprocess.Popen(
        ["python3", SCRIPT, "run", "--graph", "/graph.json", "--model", model, "--label", f"{label}-{model[8:10]}",
         "--out", "/out", "--workers", str(SLOTS // len(labels)), "--demo-runs", "1", "--shard", shard, "--only", only, *(["--thinking"] if thinking and label == "new" else []),
         *(["--cases", *(f"data/manifests/multihop-check-{name}/cases.jsonl" for name in sets.split(","))] if sets else []), "--limit-s", str(left - 30)],
        cwd=f"/{label}", env={**os.environ, "PYTHONPATH": "src"}) for label in labels]
    for process in runs:
        try:
            process.wait(timeout=max(1.0, limit - 20 - (time.monotonic() - started)))
        except subprocess.TimeoutExpired:
            process.kill()
    print(f"{model}: finished after {time.monotonic() - started:.0f} s", flush=True)
    server.kill()
    return {p.name: p.read_text() for p in Path("/out").glob("*.jsonl")}


@app.local_entrypoint()
def main(out: str, models: str = "qwen3.5-4b-q4_k_m", sets: str = "", thinking: bool = False, shards: int = 2, only: str = "",
         labels: str = "base,new", bench: str = "", limit: int = LIMIT_S) -> None:
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [evaluate.spawn(model, [label], shard, sets, thinking, only, bench, limit) for model in models.split(",") for label in labels.split(",")
            for count in [1 if bench and label == "base" else shards] for shard in (f"{n}/{count}" for n in range(1, count + 1))]
    for old in folder.glob("*-4b.jsonl"):
        raise SystemExit(f"{old} exists; choose a new --out folder")
    for job in jobs:
        try:
            for name, text in job.get().items():
                with (folder / name).open("a") as stream:
                    stream.write(text)
        except Exception as problem:  # noqa: BLE001 - keep the other model's results
            print("FAILED:", problem)
