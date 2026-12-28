"""Setuptools build script for standalone `chronos-learn` wheel.

Bundles ONLY:
  - symbol-stripped `libchronos_learn.{dylib,so,dll}` (42 C ABI symbols)
  - public header `chronos_learn.h`
  - embedded Phase-1 lockless model catalog `v9_phase1_lockless_models.v1.json`

Physically excludes `libchronos_infer*`, internal test bridges, and `core/python/**`.
All staging occurs exclusively inside `self.build_lib` so the source tree stays clean.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import sys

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

FORBIDDEN_NATIVE_SUBSTRINGS = ("v9_python", "chronos_infer")


def _shared_lib_name(stem: str) -> str:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return f"lib{stem}.dylib"
    if sys_name == "Windows":
        return f"{stem}.dll"
    return f"lib{stem}.so"


def _resolve_learn_lib() -> Path:
    for env_key in (
        "CHRONOS_LEARN_WHEEL_LIB",
        "CHRONOS_LEARN_CABI_LIBRARY",
        "CHRONOS_LEARN_LIBRARY",
    ):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if not p.is_file():
                raise FileNotFoundError(f"{env_key} points to missing file: {p}")
            return p

    lib_name = _shared_lib_name("chronos_learn")
    candidates = [
        REPO_ROOT / ".local" / "build" / "core" / "learn" / lib_name,
        REPO_ROOT / ".local" / "build" / "core" / "learn" / "Release" / lib_name,
        REPO_ROOT / ".local" / "build" / "core" / "runtime" / "chronos_v9_core" / lib_name,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()

    raise FileNotFoundError(
        "Compiled libchronos_learn shared library not found. "
        "Build via `./harness/chronos build core` or set CHRONOS_LEARN_WHEEL_LIB."
    )


class ChronosLearnBuildPy(_build_py):
    def run(self) -> None:
        super().run()
        build_pkg = Path(self.build_lib) / "chronos_learn"
        native_dir = build_pkg / "_native"
        include_dir = native_dir / "include"
        data_dir = build_pkg / "_data"
        include_dir.mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)

        lib_path = _resolve_learn_lib()
        low_name = lib_path.name.lower()
        if any(bad in low_name for bad in FORBIDDEN_NATIVE_SUBSTRINGS):
            raise RuntimeError(f"Refusing to bundle forbidden native binary: {lib_path.name}")
        shutil.copy2(lib_path, native_dir / lib_path.name)

        header_src = REPO_ROOT / "core" / "native" / "chronos_v9_core" / "include" / "chronos_learn.h"
        if not header_src.is_file():
            raise FileNotFoundError(f"Public header missing: {header_src}")
        shutil.copy2(header_src, include_dir / "chronos_learn.h")

        catalog_src = REPO_ROOT / "docs" / "releases" / "v9_phase1_lockless_models.v1.json"
        if not catalog_src.is_file():
            raise FileNotFoundError(f"Lockless model catalog missing: {catalog_src}")
        shutil.copy2(catalog_src, data_dir / "v9_phase1_lockless_models.v1.json")


class ChronosLearnInstall(_install):
    def finalize_options(self) -> None:
        super().finalize_options()
        if self.distribution.has_ext_modules():
            self.install_lib = self.install_platlib


cmdclass: dict[str, type] = {"build_py": ChronosLearnBuildPy, "install": ChronosLearnInstall}

if _bdist_wheel is not None:
    class ChronosLearnBdistWheel(_bdist_wheel):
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

    cmdclass["bdist_wheel"] = ChronosLearnBdistWheel


class BinaryDistribution(Distribution):
    def has_ext_modules(self) -> bool:
        return True


_LEGACY_SETUP_KWARGS: dict[str, object] = {}
if int(setuptools.__version__.split(".", 1)[0]) < 61:
    _LEGACY_SETUP_KWARGS = {
        "name": "chronos-learn",
        "version": "0.8.0",
        "description": "Chronos Learn SDK: lightweight standalone on-device continual learning (H/C) with zero inference dependency.",
        "license": "LicenseRef-MITNC-1.1-NoClaude",
        "author": "AtomGradient",
        "python_requires": ">=3.10",
        "packages": find_packages(where=str(PKG_DIR), include=["chronos_learn*"]),
        "entry_points": {"console_scripts": ["chronos-learn-demo = chronos_learn.demo:main"]},
    }

setup(cmdclass=cmdclass, distclass=BinaryDistribution, **_LEGACY_SETUP_KWARGS)
