"""Build and verify the Android JNI/Kotlin reference consumer against the Chronos Android SDK."""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
DEFAULT_CHRONOS_ROOT = ROOT.parents[2]


def _resolve_openjdk_tools() -> tuple[str, str, Path]:
    candidates: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        candidates.append(Path(os.environ["JAVA_HOME"]) / "bin")
    for pat in (
        "/opt/homebrew/opt/openjdk/bin",
        "/opt/homebrew/opt/openjdk@*/bin",
        "/Library/Java/JavaVirtualMachines/*/Contents/Home/bin",
    ):
        for m in sorted(glob.glob(pat)):
            candidates.append(Path(m))
    for bin_dir in candidates:
        jc = bin_dir / "javac"
        jv = bin_dir / "java"
        if jc.is_file() and os.access(jc, os.X_OK) and jv.is_file() and os.access(jv, os.X_OK):
            return str(jc), str(jv), jc.resolve().parents[1]
    jc_w = shutil.which("javac")
    jv_w = shutil.which("java")
    if not jc_w or not jv_w:
        raise SystemExit("OpenJDK (javac/java) required")
    return jc_w, jv_w, Path(jc_w).resolve().parents[1]


def _resolve_android_sdk_root() -> Path:
    for env_k in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env_k, "").strip()
        if val and Path(val).is_dir():
            return Path(val)
    mac_default = Path.home() / "Library/Android/sdk"
    if mac_default.is_dir():
        return mac_default
    linux_default = Path.home() / "Android/Sdk"
    if linux_default.is_dir():
        return linux_default
    raise SystemExit("Android SDK root not found (set ANDROID_HOME)")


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


def _run_physical_android_art_smoke(
    *,
    adb_serial: str,
    arm64_so: Path,
    source: Path,
    lock: dict,
    contract: Path,
    javac: str,
    java_home: Path,
    build_dir: Path,
    smoke_output: Path | None,
) -> None:
    if not arm64_so.is_file():
        raise SystemExit(f"Missing arm64-v8a libchronos_v9.so: {arm64_so}")
    sdk_root = _resolve_android_sdk_root()
    bt_dirs = sorted((sdk_root / "build-tools").glob("*"))
    plat_jars = sorted((sdk_root / "platforms").glob("android-*/android.jar"))
    if not bt_dirs or not plat_jars:
        raise SystemExit("Android SDK build-tools and platforms/android-*/android.jar required")
    d8 = bt_dirs[-1] / "d8"
    android_jar = plat_jars[-1]
    adb = shutil.which("adb") or str(sdk_root / "platform-tools/adb")

    dex_work = build_dir / "device_dex"
    shutil.rmtree(dex_work, ignore_errors=True)
    dex_classes = dex_work / "classes"
    dex_out = dex_work / "dex"
    dex_classes.mkdir(parents=True, exist_ok=True)
    dex_out.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [
            javac,
            "--release",
            "11",
            "-d",
            str(dex_classes),
            str(source / lock["sdk_path"] / "src/main/java/com/atomgradient/chronos/ChronosV9JniRunner.java"),
            str(ROOT / "src/main/java/com/atomgradient/chronos/scaffold/ChronosV9AndroidConsumer.java"),
        ],
        check=True,
    )
    class_files = [str(p) for p in sorted(dex_classes.rglob("*.class"))]
    tool_env = dict(os.environ)
    tool_env["JAVA_HOME"] = str(java_home)
    subprocess.run(
        [str(d8), "--min-api", "28", "--lib", str(android_jar), "--output", str(dex_out), *class_files],
        env=tool_env,
        check=True,
    )

    remote_dir = f"/data/local/tmp/chronos_and_smoke_{secrets.token_hex(6)}"
    ephemeral_wrap_hex = secrets.token_hex(32)
    try:
        subprocess.run(
            [adb, "-s", adb_serial, "shell", f"mkdir -p {remote_dir}/work && echo preserve_caller_data > {remote_dir}/work/caller_sentinel.txt"],
            check=True,
        )
        subprocess.run(
            [
                adb,
                "-s",
                adb_serial,
                "push",
                str(arm64_so),
                str(dex_out / "classes.dex"),
                str(contract),
                str(source / "core/tests/fixtures/slice_a6_b1_lease_vectors.json"),
                f"{remote_dir}/",
            ],
            check=True,
            capture_output=True,
        )
        remote_cmd = (
            f"set -e; "
            f"export TMPDIR={remote_dir}; "
            f"export CHRONOS_V9_KEYSTORE_WRAP_KEY_HEX={ephemeral_wrap_hex}; "
            f"export CHRONOS_V9_TEST_B1_FIXTURE_PATH={remote_dir}/slice_a6_b1_lease_vectors.json; "
            f"dalvikvm64 -Djava.io.tmpdir={remote_dir} -Djava.library.path={remote_dir} "
            f"-cp {remote_dir}/classes.dex com.atomgradient.chronos.scaffold.ChronosV9AndroidConsumer "
            f"--learn-only --contract {remote_dir}/version_contract.v1.json "
            f"--work-dir {remote_dir}/work --output {remote_dir}/smoke.json; "
            f'test "$(ls -1A {remote_dir}/work)" = "caller_sentinel.txt"; '
            f"cat {remote_dir}/smoke.json"
        )
        run_res = subprocess.run(
            [adb, "-s", adb_serial, "shell", remote_cmd],
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(run_res.stdout)
        props = subprocess.run(
            [
                adb,
                "-s",
                adb_serial,
                "shell",
                "getprop ro.product.model; getprop ro.build.version.release; getprop ro.build.version.sdk; uname -srm",
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        report["device_model"] = props[0].strip() if len(props) > 0 else ""
        report["android_release"] = props[1].strip() if len(props) > 1 else ""
        report["android_sdk_int"] = int(props[2].strip()) if len(props) > 2 and props[2].strip().isdigit() else 0
        report["kernel"] = props[3].strip() if len(props) > 3 else ""
        report["execution_surface"] = "android_art_dalvikvm64_arm64_v8a_jni"
        report["keystore_surface"] = "Posix0600KeyEnvelopeAEAD (APK AndroidKeyStore gated by ColorOS InstallGuideActivity)"
        if smoke_output is not None:
            smoke_output.parent.mkdir(parents=True, exist_ok=True)
            smoke_output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    finally:
        subprocess.run([adb, "-s", adb_serial, "shell", f"rm -rf {remote_dir}"], check=False, capture_output=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chronos", "--ni2", dest="chronos", default=DEFAULT_CHRONOS_ROOT, type=Path)
    p.add_argument("--strict-lock", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--test", action="store_true")
    p.add_argument("--adb-serial", default="", help="Optional ADB serial for live Android ART arm64-v8a JNI smoke")
    p.add_argument("--prebuilt-arm64-so", type=Path, default=None)
    p.add_argument("--device-smoke-output", type=Path, default=None)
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

    cmake = shutil.which("cmake")
    if not cmake:
        raise SystemExit("cmake required")
    javac, java, java_home = _resolve_openjdk_tools()

    build_dir = source / ".local" / "build" / "apps" / "scaffold-android" / ("sanitize" if args.sanitize else "release")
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
            f"-DJAVA_HOME={java_home}",
        ],
        check=True,
    )
    subprocess.run([cmake, "--build", str(build_dir), "-j8"], check=True)

    classes = build_dir / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            javac,
            "-Xlint:all,-restricted",
            "-Werror",
            "-d",
            str(classes),
            str(source / lock["sdk_path"] / "src/main/java/com/atomgradient/chronos/ChronosV9JniRunner.java"),
            str(ROOT / "src/main/java/com/atomgradient/chronos/scaffold/ChronosV9AndroidConsumer.java"),
        ],
        check=True,
    )

    if args.test:
        env = dict(os.environ)
        env["CHRONOS_V9_TEST_B1_FIXTURE_PATH"] = str(
            source / "core/tests/fixtures/slice_a6_b1_lease_vectors.json"
        )
        if args.sanitize:
            env["ASAN_OPTIONS"] = "detect_leaks=0:halt_on_error=1:handle_segv=0:allow_user_segv_handler=1"
            env["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
            asan_dylib = _find_darwin_asan_dylib()
            if asan_dylib:
                env["DYLD_INSERT_LIBRARIES"] = asan_dylib
        caller_work = build_dir / "work"
        shutil.rmtree(caller_work, ignore_errors=True)
        caller_work.mkdir(parents=True, exist_ok=True)
        sentinel = caller_work / "caller_sentinel.txt"
        sentinel.write_text("preserve_caller_data\n", encoding="utf-8")
        java_base_cmd = [
            java,
            "--enable-native-access=ALL-UNNAMED",
            "-Xcheck:jni",
            f"-Djava.library.path={build_dir}",
            "-cp",
            str(classes),
            "com.atomgradient.chronos.scaffold.ChronosV9AndroidConsumer",
            "--learn-only",
        ]
        subprocess.run(
            [
                *java_base_cmd,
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
                *java_base_cmd,
                "--contract",
                str(build_dir / "missing_contract.json"),
                "--work-dir",
                str(caller_work),
                "--output",
                str(build_dir / "smoke_fail.json"),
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

    if args.adb_serial:
        if args.prebuilt_arm64_so is None:
            raise SystemExit("--prebuilt-arm64-so required with --adb-serial")
        _run_physical_android_art_smoke(
            adb_serial=args.adb_serial,
            arm64_so=args.prebuilt_arm64_so.resolve(),
            source=source,
            lock=lock,
            contract=contract,
            javac=javac,
            java_home=java_home,
            build_dir=build_dir,
            smoke_output=args.device_smoke_output,
        )


if __name__ == "__main__":
    main()
