"""Setuptools build script for standalone `chronos-infer` wheel.

Bundles ONLY:
  - symbol-stripped `libchronos_infer.{dylib,so,dll}`
  - public inference headers (`chronos_infer.h`, `edge_native_infer.h`, multimodal headers)
  - embedded Phase-1 lockless model catalog `v9_phase1_lockless_models.v1.json`

Physically excludes `libchronos_learn*`, internal test bridges, and `core/python/**`.
All staging occurs exclusively inside `self.build_lib` so the source tree stays clean.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil

import setuptools
from setuptools import Distribution, find_packages, setup
from setuptools.command.build_py import build_py as _build_py
from setuptools.command.install import install as _install

try:
    from wheel.bdist_wheel import bdist_wheel as _bdist_wheel
except ImportError:  # pragma: no cover
    _bdist_wheel = None


PKG_DIR = Path(__file__).resolve().parent
REPO_ROOT = (
    Path(os.environ["CHRONOS_REPO_ROOT"]).expanduser().resolve()
    if os.environ.get("CHRONOS_REPO_ROOT", "").strip()
    else PKG_DIR.parents[4]
)

FORBIDDEN_NATIVE_SUBSTRINGS = ("v9_python", "chronos_learn")


def _shared_lib_name(stem: str) -> str:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return f"lib{stem}.dylib"
    if sys_name == "Windows":
        return f"{stem}.dll"
    return f"lib{stem}.so"


def _resolve_infer_lib() -> Path:
    for env_key in (
        "CHRONOS_INFER_WHEEL_LIB",
        "CHRONOS_INFER_CABI_LIBRARY",
        "CHRONOS_INFER_LIBRARY",
    ):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if not p.is_file():
                raise FileNotFoundError(f"{env_key} points to missing file: {p}")
            return p

    lib_name = _shared_lib_name("chronos_infer")
    candidates = [
        REPO_ROOT / ".local" / "build" / "core" / "inference" / lib_name,
        REPO_ROOT / ".local" / "build" / "core" / "inference" / "Release" / lib_name,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()

    raise FileNotFoundError(
        "Compiled libchronos_infer shared library not found. "
        "Build via `./harness/chronos build core` or set CHRONOS_INFER_WHEEL_LIB."
    )


def _collect_public_headers() -> list[Path]:
    infer_root = REPO_ROOT / "core" / "native" / "inference"
    inc_dir = infer_root / "include"
    headers: dict[str, Path] = {}

    if inc_dir.is_dir():
        for h in sorted(inc_dir.glob("*.h")):
            if h.is_file() and not h.is_symlink():
                headers[h.name] = h

    fallback_relpaths = [
        infer_root / "modalities" / "vlm" / "v9_vlm_pipeline.h",
        infer_root / "modalities" / "asr" / "v9_asr_pipeline.h",
        infer_root / "modalities" / "tts" / "v9_tts_pipeline.h",
        infer_root / "backends" / "metal" / "v9_apple_multimodal.h",
        infer_root / "backends" / "openvino" / "v9_openvino_vlm.h",
        infer_root / "backends" / "openvino" / "v9_openvino_asr.h",
        infer_root / "backends" / "openvino" / "v9_openvino_tts.h",
    ]
    for cand in fallback_relpaths:
        if cand.name not in headers and cand.is_file() and not cand.is_symlink():
            headers[cand.name] = cand

    if "chronos_infer.h" not in headers:
        raise FileNotFoundError("Required public header chronos_infer.h not found")
    return [headers[k] for k in sorted(headers)]


class ChronosInferBuildPy(_build_py):
    def run(self) -> None:
        super().run()
        build_pkg = Path(self.build_lib) / "chronos_infer"
        native_dir = build_pkg / "_native"
        include_dir = native_dir / "include"
        data_dir = build_pkg / "_data"
        include_dir.mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)

        lib_path = _resolve_infer_lib()
        low_name = lib_path.name.lower()
        if any(bad in low_name for bad in FORBIDDEN_NATIVE_SUBSTRINGS):
            raise RuntimeError(f"Refusing to bundle forbidden native binary: {lib_path.name}")
        shutil.copy2(lib_path, native_dir / lib_path.name)

        extra_dir_raw = os.environ.get("CHRONOS_INFER_WHEEL_EXTRA_DIR", "").strip()
        if extra_dir_raw:
            extra_dir = Path(extra_dir_raw).expanduser().resolve()
            if not extra_dir.is_dir():
                raise FileNotFoundError(f"CHRONOS_INFER_WHEEL_EXTRA_DIR missing: {extra_dir}")
            for item in sorted(extra_dir.iterdir()):
                if item.is_symlink() or not item.is_file():
                    continue
                if item.name == lib_path.name:
                    continue
                if any(bad in item.name.lower() for bad in FORBIDDEN_NATIVE_SUBSTRINGS):
                    raise RuntimeError(f"Refusing to bundle forbidden extra file: {item.name}")
                shutil.copy2(item, native_dir / item.name)

        for hdr in _collect_public_headers():
            shutil.copy2(hdr, include_dir / hdr.name)

        catalog_src = REPO_ROOT / "docs" / "releases" / "v9_phase1_lockless_models.v1.json"
        if catalog_src.is_file():
            shutil.copy2(catalog_src, data_dir / "v9_phase1_lockless_models.v1.json")


class ChronosInferInstall(_install):
    def finalize_options(self) -> None:
        super().finalize_options()
        if self.distribution.has_ext_modules():
            self.install_lib = self.install_platlib


cmdclass: dict[str, type] = {"build_py": ChronosInferBuildPy, "install": ChronosInferInstall}

if _bdist_wheel is not None:
    class ChronosInferBdistWheel(_bdist_wheel):
        def finalize_options(self) -> None:
            super().finalize_options()
            self.root_is_pure = False

        def get_tag(self) -> tuple[str, str, str]:
            _, _, plat = super().get_tag()
            if plat == "linux_x86_64":
                plat = "manylinux_2_38_x86_64"
            elif plat == "linux_aarch64":
                plat = "manylinux_2_34_aarch64"
            return ("py3", "none", plat)

    cmdclass["bdist_wheel"] = ChronosInferBdistWheel


class BinaryDistribution(Distribution):
    def has_ext_modules(self) -> bool:
        return True


_LEGACY_SETUP_KWARGS: dict[str, object] = {}
if int(setuptools.__version__.split(".", 1)[0]) < 61:
    _LEGACY_SETUP_KWARGS = {
        "name": "chronos-infer",
        "version": "0.8.0",
        "description": "Chronos Infer SDK: standalone native multimodal inference (LLM, VLM, ASR, TTS) with dual-stream hidden tap.",
        "license": "LicenseRef-MITNC-1.1-NoClaude",
        "author": "AtomGradient",
        "python_requires": ">=3.10",
        "packages": find_packages(where=str(PKG_DIR), include=["chronos_infer*"]),
        "extras_require": {"learn": ["chronos-learn>=0.8.0"]},
    }

setup(cmdclass=cmdclass, distclass=BinaryDistribution, **_LEGACY_SETUP_KWARGS)
