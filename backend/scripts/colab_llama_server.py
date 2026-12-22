"""Khởi chạy nhanh `llama-server` (GGUF) trên Google Colab T4 cho benchmark End-to-End."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download

DEFAULT_HF_REPO = "tmtdev/Qwen3-4B-Instruct-2507-Legal-Multitask-V3-gguf"


def _find_llama_server(custom_bin: str = "") -> str | None:
    if custom_bin and Path(custom_bin).exists():
        return str(Path(custom_bin).resolve())
    for candidate in (
        shutil.which("llama-server"),
        "/content/llama.cpp/build/bin/llama-server",
        "/usr/local/bin/llama-server",
    ):
        if candidate and Path(candidate).exists():
            return str(candidate)
    return None


def _build_llama_server_cuda(build_root: Path) -> str:
    repo_dir = build_root / "llama.cpp"
    if not repo_dir.exists():
        print(f"[llama.cpp] Cloning ggml-org/llama.cpp into {repo_dir}...", flush=True)
        subprocess.run(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "https://github.com/ggml-org/llama.cpp.git",
                str(repo_dir),
            ],
            check=True,
        )

    build_dir = repo_dir / "build"
    print("[llama.cpp] Configuring CMake (CUDA sm_75 for T4)...", flush=True)
    subprocess.run(
        [
            "cmake",
            "-S",
            str(repo_dir),
            "-B",
            str(build_dir),
            "-DGGML_CUDA=ON",
            "-DCMAKE_CUDA_ARCHITECTURES=75",
            "-DLLAMA_CURL=OFF",
            "-DBUILD_SHARED_LIBS=OFF",
        ],
        check=True,
    )
    jobs = str(max(2, os.cpu_count() or 4))
    print(f"[llama.cpp] Building target llama-server (-j{jobs})...", flush=True)
    subprocess.run(
        [
            "cmake",
            "--build",
            str(build_dir),
            "--config",
            "Release",
            "--target",
            "llama-server",
            "-j",
            jobs,
        ],
        check=True,
    )
    server_bin = build_dir / "bin" / "llama-server"
    if not server_bin.exists():
        raise FileNotFoundError(f"Không tìm thấy binary sau khi build: {server_bin}")
    return str(server_bin)


def _download_gguf(hf_repo: str, filename: str, models_dir: Path) -> Path:
    models_dir.mkdir(parents=True, exist_ok=True)
    chosen = filename.strip()
    if not chosen:
        files = HfApi().list_repo_files(repo_id=hf_repo)
        ggufs = [f for f in files if f.lower().endswith(".gguf")]
        if not ggufs:
            raise FileNotFoundError(f"Không tìm thấy file .gguf trong repo {hf_repo}")
        q4 = [f for f in ggufs if "q4_k_m" in f.lower()]
        chosen = q4[0] if q4 else ggufs[0]

    print(f"[HF] Downloading {hf_repo}/{chosen} -> {models_dir}...", flush=True)
    local_path = hf_hub_download(
        repo_id=hf_repo,
        filename=chosen,
        local_dir=str(models_dir),
    )
    return Path(local_path)


def _wait_for_health(port: int, timeout_s: int = 120) -> bool:
    url = f"http://127.0.0.1:{port}/health"
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build/tải GGUF và khởi chạy llama-server chạy nền trên Colab T4."
    )
    parser.add_argument("--hf-repo", type=str, default=DEFAULT_HF_REPO)
    parser.add_argument("--filename", type=str, default="")
    parser.add_argument("--model-path", type=str, default="")
    parser.add_argument("--models-dir", type=str, default="/content/models")
    parser.add_argument("--build-root", type=str, default="/content")
    parser.add_argument("--llama-bin", type=str, default="")
    parser.add_argument("--port", type=int, default=8085)
    parser.add_argument("--ctx-size", type=int, default=8192)
    parser.add_argument("--ngl", type=int, default=99)
    parser.add_argument("--alias", type=str, default="Qwen3-4b-Instruct-2507-Legal-V3")
    parser.add_argument("--log-file", type=str, default="/content/llama_server.log")
    args = parser.parse_args()

    if _wait_for_health(args.port, timeout_s=2):
        print(
            f"[OK] llama-server đã chạy sẵn tại http://127.0.0.1:{args.port}/v1",
            flush=True,
        )
        return

    server_bin = _find_llama_server(args.llama_bin)
    if not server_bin:
        server_bin = _build_llama_server_cuda(Path(args.build_root))
    print(f"[OK] Dùng llama-server: {server_bin}", flush=True)

    if args.model_path and Path(args.model_path).exists():
        gguf_path = Path(args.model_path)
    else:
        gguf_path = _download_gguf(args.hf_repo, args.filename, Path(args.models_dir))
    print(f"[OK] Model GGUF: {gguf_path}", flush=True)

    log_path = Path(args.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = open(log_path, "w", encoding="utf-8")

    cmd = [
        server_bin,
        "-m",
        str(gguf_path),
        "--host",
        "127.0.0.1",
        "--port",
        str(args.port),
        "-ngl",
        str(args.ngl),
        "-c",
        str(args.ctx_size),
        "--parallel",
        "1",
        "--alias",
        args.alias,
    ]
    print("[Start]", " ".join(cmd), flush=True)
    proc = subprocess.Popen(
        cmd,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )

    if not _wait_for_health(args.port, timeout_s=120):
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
        print(
            f"[ERROR] llama-server không lên sau 120s. Log cuối:\n{tail}",
            file=sys.stderr,
        )
        proc.terminate()
        sys.exit(1)

    print(
        f"[READY] llama-server PID={proc.pid} đang chạy tại http://127.0.0.1:{args.port}/v1 (log: {log_path})",
        flush=True,
    )


if __name__ == "__main__":
    main()
