"""Build and verify the iOS / Apple Swift reference consumer against the Chronos Apple SDK."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import secrets
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
DEFAULT_CHRONOS_ROOT = ROOT.parents[2]
DEFAULT_DEVICE_BUNDLE_ID = "com.atomgradient.edgescaffolding"


def _find_darwin_clang_rt_dir() -> Path | None:
    if platform.system() != "Darwin":
        return None
    cxx = shutil.which("clang++")
    if cxx:
        res = subprocess.run([cxx, "-print-resource-dir"], capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            cand = Path(res.stdout.strip()) / "lib" / "darwin"
            if (cand / "libclang_rt.asan_osx_dynamic.dylib").is_file():
                return cand
    return None


def _discover_ios_signing_for_device(device_id: str) -> tuple[str, str, Path, dict, dict]:
    with tempfile.NamedTemporaryFile(suffix=".json") as tf:
        subprocess.run(
            [
                "xcrun",
                "devicectl",
                "device",
                "info",
                "details",
                "--device",
                device_id,
                "--timeout",
                "12",
                "--json-output",
                tf.name,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        dev_info = json.loads(Path(tf.name).read_text(encoding="utf-8"))["result"]

    udid = dev_info["hardwareProperties"]["udid"]
    ids_out = subprocess.run(
        ["security", "find-identity", "-v", "-p", "codesigning"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    local_sha1s = {
        m.group(1).upper()
        for m in re.finditer(r"([0-9A-Fa-f]{40})\s+\"[^\"]+\"", ids_out)
    }
    if not local_sha1s:
        raise SystemExit("No valid local codesigning identity found for --device")

    installed_out = subprocess.run(
        ["xcrun", "devicectl", "device", "info", "apps", "--device", device_id, "--timeout", "12"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout

    now = datetime.now(timezone.utc)
    profile_dirs = [
        Path.home() / "Library/Developer/Xcode/UserData/Provisioning Profiles",
        Path.home() / "Library/MobileDevice/Provisioning Profiles",
    ]
    candidates: list[tuple[int, str, str, Path, dict]] = []
    for prof_dir in profile_dirs:
        if not prof_dir.is_dir():
            continue
        for prof_path in sorted(prof_dir.glob("*.mobileprovision")):
            cms = subprocess.run(["security", "cms", "-D", "-i", str(prof_path)], check=False, capture_output=True)
            if cms.returncode != 0:
                continue
            pl = plistlib.loads(cms.stdout)
            exp = pl.get("ExpirationDate")
            if exp and exp.replace(tzinfo=timezone.utc) <= now:
                continue
            if udid not in pl.get("ProvisionedDevices", []):
                continue
            ent = dict(pl.get("Entitlements", {}))
            app_id = str(ent.get("application-identifier", ""))
            if "." not in app_id:
                continue
            raw_bid = app_id.split(".", 1)[1]
            resolved_bid = DEFAULT_DEVICE_BUNDLE_ID if raw_bid == "*" else raw_bid
            if resolved_bid in installed_out:
                continue
            for cert_der in pl.get("DeveloperCertificates", []):
                c_sha1 = hashlib.sha1(bytes(cert_der)).hexdigest().upper()
                if c_sha1 in local_sha1s:
                    prio = 0 if resolved_bid == DEFAULT_DEVICE_BUNDLE_ID else (1 if raw_bid == "*" else 2)
                    candidates.append((prio, c_sha1, resolved_bid, prof_path, pl))
                    break
    if candidates:
        candidates.sort(key=lambda t: t[0])
        _, c_sha1, resolved_bid, prof_path, pl = candidates[0]
        return c_sha1, resolved_bid, prof_path, pl, dev_info
    raise SystemExit(
        f"No matching unexpired provisioning profile + identity with uninstalled bundle ID found for device {device_id}"
    )


def _run_physical_ios_device_smoke(
    *,
    device_id: str,
    ios_sdk: str,
    xcfw_dir: Path,
    ios_hdrs: Path,
    session_swift: Path,
    consumer_swift: Path,
    source: Path,
    contract: Path,
    build_dir: Path,
    smoke_output: Path | None,
) -> None:
    cert_sha1, bundle_id, prof_path, prof_plist, dev_info = _discover_ios_signing_for_device(device_id)
    app_dir = build_dir / "ChronosV9IOSConsumer.app"
    shutil.rmtree(app_dir, ignore_errors=True)
    app_dir.mkdir(parents=True, exist_ok=True)

    ios_bin = app_dir / "ChronosV9IOSConsumer"
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-O",
            "-parse-as-library",
            "-strict-concurrency=complete",
            "-warnings-as-errors",
            "-DCHRONOS_V9_LIBRARY_ONLY",
            "-sdk",
            ios_sdk,
            "-target",
            "arm64-apple-ios18.0",
            "-import-objc-header",
            str(ios_hdrs / "ChronosV9Kit-Bridging-Header.h"),
            "-I",
            str(ios_hdrs),
            str(session_swift),
            str(consumer_swift),
            str(xcfw_dir / "ios-arm64" / "libchronos_v9_core.a"),
            "-lc++",
            "-framework",
            "Foundation",
            "-framework",
            "CryptoKit",
            "-framework",
            "Metal",
            "-framework",
            "QuartzCore",
            "-framework",
            "Accelerate",
            "-framework",
            "CoreGraphics",
            "-framework",
            "ImageIO",
            "-framework",
            "Security",
            "-o",
            str(ios_bin),
        ],
        check=True,
    )

    info_plist = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleExecutable": "ChronosV9IOSConsumer",
        "CFBundleIdentifier": bundle_id,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "ChronosV9IOSConsumer",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleVersion": "1",
        "LSRequiresIPhoneOS": True,
        "MinimumOSVersion": "18.0",
    }
    (app_dir / "Info.plist").write_bytes(plistlib.dumps(info_plist))
    shutil.copy2(prof_path, app_dir / "embedded.mobileprovision")
    shutil.copy2(contract, app_dir / "chronos_v9_version_contract.json")
    shutil.copy2(
        source / "core/tests/fixtures/slice_a6_b1_lease_vectors.json",
        app_dir / "slice_a6_b1_lease_vectors.json",
    )

    team_id = prof_plist["TeamIdentifier"][0]
    raw_ent = dict(prof_plist.get("Entitlements", {}))
    entitlements = {
        "application-identifier": f"{team_id}.{bundle_id}",
        "com.apple.developer.team-identifier": team_id,
        "get-task-allow": bool(raw_ent.get("get-task-allow", True)),
        "keychain-access-groups": [f"{team_id}.*"],
    }
    ent_path = build_dir / "ios_device_entitlements.plist"
    ent_path.write_bytes(plistlib.dumps(entitlements))
    subprocess.run(
        ["codesign", "--force", "--sign", cert_sha1, "--entitlements", str(ent_path), str(app_dir)],
        check=True,
    )

    try:
        subprocess.run(
            ["xcrun", "devicectl", "device", "install", "app", "--device", device_id, "--timeout", "30", str(app_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
        launch = subprocess.run(
            [
                "xcrun",
                "devicectl",
                "device",
                "process",
                "launch",
                "--device",
                device_id,
                "--timeout",
                "45",
                "--console",
                "--terminate-existing",
                bundle_id,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        combined = launch.stdout + "\n" + launch.stderr
        marker = "CHRONOS_IOS_CONSUMER_SMOKE_JSON:"
        line = next((ln.split(marker, 1)[1].strip() for ln in combined.splitlines() if marker in ln), None)
        if not line:
            raise SystemExit(f"Missing {marker} in device launch output:\n{combined}")
        report = json.loads(line)
        if report.get("os_keystore_provider") != "AppleKeychain" or report.get("b1_fa_unlock_kernel_active") is not True:
            raise SystemExit(f"Unexpected iOS device smoke payload: {report}")
        report["device_marketing_name"] = dev_info["hardwareProperties"].get("marketingName", "iOS Device")
        report["device_product_type"] = dev_info["hardwareProperties"].get("productType", "iPhone")
        report["device_os_version"] = dev_info["deviceProperties"].get("osVersionNumber", "")
        if smoke_output is not None:
            smoke_output.parent.mkdir(parents=True, exist_ok=True)
            smoke_output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    finally:
        subprocess.run(
            ["xcrun", "devicectl", "device", "uninstall", "app", "--device", device_id, "--timeout", "20", bundle_id],
            check=False,
            capture_output=True,
            text=True,
        )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chronos", "--ni2", dest="chronos", default=DEFAULT_CHRONOS_ROOT, type=Path)
    p.add_argument("--strict-lock", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--test", action="store_true")
    p.add_argument("--device", default="", help="Optional CoreDevice UUID/identifier for live iOS hardware smoke")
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

    if platform.system() != "Darwin" or not shutil.which("xcrun"):
        raise SystemExit("macOS with Xcode command line tools (xcrun) is required")

    apple_dir = source / lock["sdk_path"]
    xcfw_dir = source / ".local" / "build" / "apple" / "ChronosV9Kit.xcframework"
    if not (xcfw_dir / "macos-arm64" / "libchronos_v9_core.a").is_file():
        subprocess.run([str(source / "harness" / "chronos"), "build", "apple"], check=True)
    ios_hdrs = xcfw_dir / "ios-arm64" / "Headers"
    mac_hdrs = xcfw_dir / "macos-arm64" / "Headers"
    session_swift = apple_dir / "ChronosV9Kit" / "ChronosV9Session.swift"
    consumer_swift = ROOT / "Sources" / "ChronosV9IOSConsumer.swift"

    ios_sdk = subprocess.run(
        ["xcrun", "--sdk", "iphoneos", "--show-sdk-path"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-typecheck",
            "-parse-as-library",
            "-strict-concurrency=complete",
            "-warnings-as-errors",
            "-DCHRONOS_V9_LIBRARY_ONLY",
            "-sdk",
            ios_sdk,
            "-target",
            "arm64-apple-ios18.0",
            "-import-objc-header",
            str(ios_hdrs / "ChronosV9Kit-Bridging-Header.h"),
            "-I",
            str(ios_hdrs),
            str(session_swift),
            str(consumer_swift),
        ],
        check=True,
    )

    build_dir = source / ".local" / "build" / "apps" / "scaffold-ios" / ("sanitize" if args.sanitize else "release")
    build_dir.mkdir(parents=True, exist_ok=True)
    swift_cmd = [
        "xcrun",
        "swiftc",
        "-O",
        "-parse-as-library",
        "-strict-concurrency=complete",
        "-warnings-as-errors",
        "-DCHRONOS_V9_LIBRARY_ONLY",
        "-import-objc-header",
        str(mac_hdrs / "ChronosV9Kit-Bridging-Header.h"),
        "-I",
        str(mac_hdrs),
        str(session_swift),
        str(consumer_swift),
    ]
    if args.sanitize:
        cmake = shutil.which("cmake")
        if not cmake:
            raise SystemExit("cmake required for --sanitize")
        rt_bld = build_dir / "v9_rt_asan"
        subprocess.run(
            [
                cmake,
                "-S",
                str(source / "core/native/runtime"),
                "-B",
                str(rt_bld),
                "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
                "-DV9_SANITIZE=ASAN_UBSAN",
            ],
            check=True,
        )
        subprocess.run([cmake, "--build", str(rt_bld), "-j8", "--target", "v9_native_runtime"], check=True)
        rt_dir = _find_darwin_clang_rt_dir()
        if rt_dir is None:
            raise SystemExit("Darwin clang ASan runtime not found")
        swift_cmd.extend(
            [
                "-sanitize=address",
                str(rt_bld / "libv9_native_runtime.a"),
                str(rt_dir / "libclang_rt.asan_osx_dynamic.dylib"),
                str(rt_dir / "libclang_rt.ubsan_osx_dynamic.dylib"),
            ]
        )
    else:
        swift_cmd.append(str(xcfw_dir / "macos-arm64" / "libchronos_v9_core.a"))

    bin_path = build_dir / "chronos_v9_ios_consumer"
    swift_cmd.extend(
        [
            "-lc++",
            "-framework",
            "Foundation",
            "-framework",
            "CryptoKit",
            "-framework",
            "Metal",
            "-framework",
            "QuartzCore",
            "-framework",
            "Accelerate",
            "-framework",
            "CoreGraphics",
            "-framework",
            "ImageIO",
            "-framework",
            "Security",
            "-o",
            str(bin_path),
        ]
    )
    subprocess.run(swift_cmd, check=True)

    if args.test:
        env = dict(os.environ)
        env.setdefault("CHRONOS_V9_KEYSTORE_WRAP_KEY_HEX", secrets.token_hex(32))
        env["CHRONOS_V9_TEST_B1_FIXTURE_PATH"] = str(
            source / "core/tests/fixtures/slice_a6_b1_lease_vectors.json"
        )
        if args.sanitize:
            env["ASAN_OPTIONS"] = "detect_leaks=0:halt_on_error=1"
            env["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
        caller_work = build_dir / "work"
        shutil.rmtree(caller_work, ignore_errors=True)
        caller_work.mkdir(parents=True, exist_ok=True)
        sentinel = caller_work / "caller_sentinel.txt"
        sentinel.write_text("preserve_caller_data\n", encoding="utf-8")
        subprocess.run(
            [
                str(bin_path),
                "--learn-only",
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
                str(bin_path),
                "--learn-only",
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

    if args.device:
        _run_physical_ios_device_smoke(
            device_id=args.device,
            ios_sdk=ios_sdk,
            xcfw_dir=xcfw_dir,
            ios_hdrs=ios_hdrs,
            session_swift=session_swift,
            consumer_swift=consumer_swift,
            source=source,
            contract=contract,
            build_dir=build_dir,
            smoke_output=args.device_smoke_output,
        )


if __name__ == "__main__":
    main()
