"""Build and verify the Desktop reference consumer against the Chronos Node SDK."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
DEFAULT_CHRONOS_ROOT = ROOT.parents[2]


def _find_darwin_asan_dylib() -> str | None:
    if platform.system() != "Darwin":
        return None
    cxx = shutil.which("clang++")
    if cxx:
        res = subprocess.run([cxx, "-print-resource-dir"], capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            cand = Path(res.stdout.strip()) / "lib" / "darwin" / "libclang_rt.asan_osx_dynamic.dylib"
            if cand.is_file():
                return str(cand)
    return None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chronos", "--ni2", dest="chronos", default=DEFAULT_CHRONOS_ROOT, type=Path)
    p.add_argument("--strict-lock", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--test", action="store_true")
    args = p.parse_args()

    source = args.chronos.resolve()
    lock = json.loads((ROOT / "sdk-source.json").read_text(encoding="utf-8"))
    if args.strict_lock:
        rev = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if rev != lock["revision"]:
            raise SystemExit(f"Chronos revision mismatch: {rev} != {lock['revision']}")
        if subprocess.run(
            ["git", "-C", str(source), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip():
            raise SystemExit("Chronos source checkout must be clean")

    contract = source / "contracts" / "version_contract.v1.json"
    if hashlib.sha256(contract.read_bytes()).hexdigest() != lock["contract_sha256"]:
        raise SystemExit("scaffold/SDK version contract mismatch")

    node = shutil.which("node")
    cmake = shutil.which("cmake")
    if not node or not cmake:
        raise SystemExit("node and cmake are required")
    node_inc = Path(node).resolve().parents[1] / "include" / "node"

    build_dir = source / ".local" / "build" / "apps" / "scaffold-desktop" / ("sanitize" if args.sanitize else "release")
    build_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            cmake,
            "-S",
            str(source / lock["sdk_path"]),
            "-B",
            str(build_dir),
            "-DCMAKE_BUILD_TYPE=" + ("RelWithDebInfo" if args.sanitize else "Release"),
            "-DV9_SANITIZE=" + ("ASAN_UBSAN" if args.sanitize else "OFF"),
            f"-DNODE_INCLUDE_DIR={node_inc}",
        ],
        check=True,
    )
    subprocess.run([cmake, "--build", str(build_dir), "-j8"], check=True)
    addon = build_dir / "chronos_v9_napi.node"
    if not addon.is_file():
        raise SystemExit("chronos_v9_napi.node missing after build")

    if args.test:
        env = dict(os.environ, CHRONOS_V9_NODE_ADDON=str(addon))
        if args.sanitize:
            env["ASAN_OPTIONS"] = "detect_leaks=0:halt_on_error=1"
            env["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
            asan_dylib = _find_darwin_asan_dylib()
            if asan_dylib:
                env["DYLD_INSERT_LIBRARIES"] = asan_dylib
        caller_work = build_dir / "work"
        shutil.rmtree(caller_work, ignore_errors=True)
        caller_work.mkdir(parents=True, exist_ok=True)
        sentinel = caller_work / "caller_sentinel.txt"
        sentinel.write_text("preserve_caller_data\n", encoding="utf-8")
        subprocess.run(
            [
                node,
                str(ROOT / "src" / "desktop_consumer.mjs"),
                "--learn-only",
                "--chronos",
                str(source),
                "--contract",
                str(contract),
                "--work-dir",
                str(caller_work),
                "--output",
                str(build_dir / "smoke.json"),
            ],
            env=env,
            check=True,
        )
        if sentinel.read_text(encoding="utf-8") != "preserve_caller_data\n" or sorted(
            p.name for p in caller_work.iterdir()
        ) != ["caller_sentinel.txt"]:
            raise SystemExit("caller --work-dir sentinel or private run cleanup failed on success")
        fail_res = subprocess.run(
            [
                node,
                str(ROOT / "src" / "desktop_consumer.mjs"),
                "--learn-only",
                "--chronos",
                str(source),
                "--contract",
                str(build_dir / "missing_contract.json"),
                "--work-dir",
                str(caller_work),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if fail_res.returncode == 0 or sentinel.read_text(encoding="utf-8") != "preserve_caller_data\n" or sorted(
            p.name for p in caller_work.iterdir()
        ) != ["caller_sentinel.txt"]:
            raise SystemExit("caller --work-dir sentinel or private run cleanup failed on error")


if __name__ == "__main__":
    main()
