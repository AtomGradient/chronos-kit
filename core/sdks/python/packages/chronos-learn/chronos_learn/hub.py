# Copyright (c) 2026 AtomGradient
"""One-line auto-cache model & `.v9rk` loader (`from_pretrained`) with SHA-256 verification.

Prioritizes offline local staging (`.local/staging/models/`, `staging_dir`, or
`CHRONOS_STAGING_MODELS_DIR` / `CHRONOS_LOCAL_MODEL_STAGING_DIR`) for 100% offline
closed-loop verification, with HuggingFace / ModelScope URL resolution ready for
post-release online pulls. Zero network calls are made during offline staging loads.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
from typing import Any, Mapping
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_HF_MODEL_BASE_URL = "https://huggingface.co/AtomGradient"
DEFAULT_MODELSCOPE_MODEL_BASE_URL = "https://modelscope.cn/models/AtomGradIent"
DEFAULT_RELEASE_BASE_URL = "https://github.com/AtomGradient/chronos-kit/releases/download/v0.8.0"
DEFAULT_LOCAL_MODEL_STAGING_DIR = ".local/staging/models"
PHASE1_DEFAULT_V9RK_FILENAME = "chronos_coupling.v9rk"
PHASE1_DEFAULT_V9EK_FILENAME = "chronos_epistemic_fast_kernel.v9ek"
PHASE1_DEFAULT_V9PP_FILENAME = "chronos_polarity_port.v9pp"
PHASE1_VISION_V9RK_FILENAME = "chronos_coupling_vision.v9rk"
PHASE1_LOCKLESS_DEFAULT_MODEL_ID = "AtomGradient/Qwen3.5-Chronos-0.8B-4bit"
PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG = "Qwen3.5-Chronos-0.8B-4bit"
PHASE1_LOCKLESS_DEFAULT_VLM_MODEL_ID = "AtomGradient/Qwen3.5-Chronos-2B-VLM-4bit"
PHASE1_LOCKLESS_DEFAULT_VLM_MODEL_SLUG = "AtomGradient/Qwen3.5-Chronos-2B-VLM-4bit"

BUILTIN_PHASE1_LOCKLESS_MODALITIES: dict[str, str] = {
    "Qwen3.5-Chronos-0.8B-4bit": "llm",
    "Qwen3.5-Chronos-2B-4bit": "llm",
    "Qwen3.5-Chronos-2B-VLM-4bit": "llm_vlm",
    "Qwen3.5-Chronos-4B-4bit": "llm",
    "Qwen3.5-Chronos-4B-VLM-4bit": "llm_vlm",
    "Qwen3.5-Chronos-9B-4bit": "llm",
    "Qwen3.5-Chronos-9B-VLM-4bit": "llm_vlm",
    "Qwen3.8-Chronos-27B-8bit": "llm",
    "Qwen3.8-Chronos-27B-VLM-8bit": "llm_vlm",
    "Qwen3.5-Chronos-0.8B-OpenVINO-INT4": "llm",
    "Qwen3.5-Chronos-2B-OpenVINO-INT4": "llm",
    "Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4": "llm_vlm",
    "Qwen3.5-Chronos-4B-OpenVINO-INT4": "llm",
    "Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4": "llm_vlm",
    "Qwen3-Chronos-ASR-0.6B": "asr",
    "Qwen3-Chronos-ASR-0.6B-OpenVINO-INT8": "asr",
    "Qwen3-Chronos-TTS-0.6B": "tts",
    "Qwen3-Chronos-TTS-0.6B-OpenVINO-INT8": "tts",
    "Gemma-4-Chronos-E2B-4bit": "llm",
    "Gemma-4-Chronos-E2B-VLM-4bit": "llm_vlm",
    "Gemma-4-Chronos-E4B-4bit": "llm",
    "Gemma-4-Chronos-E4B-VLM-4bit": "llm_vlm",
    "Gemma-4-Chronos-26B-A4B-4bit": "llm",
    "Gemma-4-Chronos-26B-A4B-VLM-4bit": "llm_vlm",
    "Gemma-4-Chronos-31B-4bit": "llm",
    "Gemma-4-Chronos-31B-VLM-4bit": "llm_vlm",
}

BUILTIN_LEGACY_SLUG_ALIASES: dict[str, str] = {
    "Qwen3.5-0.8B-4bit": "Qwen3.5-Chronos-0.8B-4bit",
    "Qwen3.5-2B-4bit": "Qwen3.5-Chronos-2B-4bit",
    "Qwen3.5-2B-VLM-4bit": "Qwen3.5-Chronos-2B-VLM-4bit",
    "Qwen3.5-4B-4bit": "Qwen3.5-Chronos-4B-4bit",
    "Qwen3.5-4B-VLM-4bit": "Qwen3.5-Chronos-4B-VLM-4bit",
    "Qwen3.5-9B-4bit": "Qwen3.5-Chronos-9B-4bit",
    "Qwen3.5-9B-VLM-4bit": "Qwen3.5-Chronos-9B-VLM-4bit",
    "Qwen3.5-0.8B-OpenVINO-INT4": "Qwen3.5-Chronos-0.8B-OpenVINO-INT4",
    "Qwen3.5-2B-OpenVINO-INT4": "Qwen3.5-Chronos-2B-OpenVINO-INT4",
    "Qwen3.5-2B-VLM-OpenVINO-INT4": "Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4",
    "Qwen3.5-4B-OpenVINO-INT4": "Qwen3.5-Chronos-4B-OpenVINO-INT4",
    "Qwen3.5-4B-VLM-OpenVINO-INT4": "Qwen3.5-Chronos-4B-OpenVINO-INT4",
    "Qwen3-ASR-0.6B": "Qwen3-Chronos-ASR-0.6B",
    "Qwen3-ASR-0.6B-OpenVINO-INT8": "Qwen3-Chronos-ASR-0.6B-OpenVINO-INT8",
    "Qwen3-TTS-0.6B": "Qwen3-Chronos-TTS-0.6B",
    "Qwen3-TTS-0.6B-OpenVINO-INT8": "Qwen3-Chronos-TTS-0.6B-OpenVINO-INT8",
    "Gemma-4-E2B-4bit": "Gemma-4-Chronos-E2B-4bit",
    "gemma-4-e2b-it-4bit": "Gemma-4-Chronos-E2B-4bit",
    "Gemma-4-E4B-4bit": "Gemma-4-Chronos-E4B-4bit",
    "gemma-4-e4b-it-4bit": "Gemma-4-Chronos-E4B-4bit",
    "Gemma-4-26B-A4B-4bit": "Gemma-4-Chronos-26B-A4B-4bit",
    "gemma-4-26b-a4b-it-4bit": "Gemma-4-Chronos-26B-A4B-4bit",
    "Gemma-4-31B-4bit": "Gemma-4-Chronos-31B-4bit",
    "gemma-4-31b-it-4bit": "Gemma-4-Chronos-31B-4bit",
    "Qwen3.8-27B-8bit": "Qwen3.8-Chronos-27B-8bit",
    "Qwen3.8-27B-VLM-8bit": "Qwen3.8-Chronos-27B-VLM-8bit",
}

BUILTIN_LOCAL_STAGING_DIR_ALIASES: dict[str, tuple[str, ...]] = {
    "Gemma-4-Chronos-E2B-4bit": ("Gemma-4-E2B-4bit", "gemma-4-e2b-it-4bit"),
    "Gemma-4-Chronos-E4B-4bit": ("Gemma-4-E4B-4bit", "gemma-4-e4b-it-4bit"),
    "Gemma-4-Chronos-26B-A4B-4bit": ("Gemma-4-26B-A4B-4bit", "gemma-4-26b-a4b-it-4bit"),
}

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,126}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(?::[1-9][0-9]{0,4})?$")
_LOOPBACK_HOST_RE = re.compile(r"^(?:127\.0\.0\.1|localhost)(?::[1-9][0-9]{0,4})?$")
_RFC1918_RE = re.compile(
    r"^(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})$"
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _validate_rel_filename(name: str) -> str:
    if not isinstance(name, str) or not name or "\0" in name:
        raise ValueError(f"Invalid manifest filename: {name!r}")
    norm = name.replace("\\", "/")
    if norm.startswith("/") or ".." in norm.split("/"):
        raise ValueError(f"Unsafe path traversal in filename: {name!r}")
    return norm


def _validate_distribution_url(raw: str) -> tuple[str, str]:
    trimmed = str(raw).strip().rstrip("/")
    if not trimmed or "\0" in trimmed or len(trimmed) > 512:
        raise ValueError("base_url must be a non-empty URL <= 512 chars")
    parsed = urllib.parse.urlsplit(trimmed)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain credentials, query, or fragment")
    hostname = (parsed.hostname or "").lower()
    if not hostname or _RFC1918_RE.match(hostname):
        raise ValueError("base_url host is invalid or private LAN IP")
    if parsed.scheme == "https":
        if not _SAFE_HOST_RE.match(parsed.netloc):
            raise ValueError("base_url has unsafe https host")
        return trimmed, "external_https_override"
    if parsed.scheme == "http":
        if not _LOOPBACK_HOST_RE.match(parsed.netloc):
            raise ValueError("http:// base_url is only allowed for loopback (127.0.0.1 / localhost)")
        return trimmed, "loopback_override"
    raise ValueError("base_url must use https:// or loopback http://")


def _find_repo_root() -> Path | None:
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        if (ancestor / "docs" / "releases" / "v9_phase1_lockless_models.v1.json").is_file():
            return ancestor
    return None


def load_model_catalog(manifest_path: str | Path | None = None) -> dict[str, Any]:
    """Load the embedded (or repo-local) Phase-1 lockless model catalog JSON."""
    candidates: list[Path] = []
    if manifest_path is not None:
        candidates.append(Path(manifest_path).expanduser().resolve())
    else:
        env_override = os.environ.get("CHRONOS_MODEL_MANIFEST", "").strip()
        if env_override:
            candidates.append(Path(env_override).expanduser().resolve())
        repo_root = _find_repo_root()
        if repo_root is not None:
            candidates.append(repo_root / "docs" / "releases" / "v9_phase1_lockless_models.v1.json")
        embedded = Path(__file__).resolve().parent / "_data" / "v9_phase1_lockless_models.v1.json"
        candidates.append(embedded)

    for cand in candidates:
        if cand.is_file():
            data = json.loads(cand.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema") == "chronos.v9.phase1_lockless_model_manifest.v1":
                return data
            raise ValueError(f"Invalid lockless model catalog schema in {cand}")
    raise FileNotFoundError("Phase-1 lockless model catalog `v9_phase1_lockless_models.v1.json` not found")


def _lookup_catalog_entry(
    model_id_or_slug: str,
    catalog: Mapping[str, Any],
) -> tuple[str, dict[str, Any] | None]:
    needle = model_id_or_slug.strip()
    for entry in catalog.get("models", []):
        if not isinstance(entry, dict):
            continue
        if needle in (
            entry.get("model_id"),
            entry.get("model_slug"),
            entry.get("legacy_model_id"),
            entry.get("legacy_slug"),
        ):
            return str(entry["model_slug"]), dict(entry)
        vt = entry.get("vision_tower")
        if isinstance(vt, dict):
            v_alias = vt.get("vlm_staging_alias_slug")
            v_leg = vt.get("legacy_vlm_staging_alias_slug")
            if v_alias and needle in (v_alias, f"AtomGradient/{v_alias}", v_leg, f"AtomGradient/{v_leg}" if v_leg else None):
                e_copy = dict(entry)
                e_copy["model_slug"] = str(v_alias)
                e_copy["model_id"] = f"AtomGradient/{v_alias}"
                if v_leg:
                    e_copy["legacy_slug"] = str(v_leg)
                return str(v_alias), e_copy
        ov = entry.get("openvino_variant")
        if isinstance(ov, dict) and needle in (
            ov.get("model_id"),
            ov.get("model_slug"),
            ov.get("legacy_model_id"),
            ov.get("legacy_slug"),
        ):
            return str(ov["model_slug"]), dict(ov)
    slug = needle.split("/", 1)[-1] if "/" in needle else needle
    if not _SLUG_RE.match(slug):
        raise ValueError(f"Invalid model identifier or slug: {model_id_or_slug!r}")
    canon_slug = BUILTIN_LEGACY_SLUG_ALIASES.get(slug, slug)
    if canon_slug != slug:
        for entry in catalog.get("models", []):
            if isinstance(entry, dict) and entry.get("model_slug") == canon_slug:
                return canon_slug, dict(entry)
    return canon_slug, None


_VALID_PREFER_FORMATS = ("auto", "safetensors", "openvino", "gguf")


def _normalize_prefer_format(prefer_format: str) -> str:
    norm = str(prefer_format or "auto").strip().lower()
    if norm not in _VALID_PREFER_FORMATS:
        raise ValueError(
            f"Unsupported prefer_format: {prefer_format!r} (expected one of {', '.join(_VALID_PREFER_FORMATS)})"
        )
    return norm


def _openvino_runtime_available(env_map: Mapping[str, str]) -> bool:
    override = env_map.get("CHRONOS_OPENVINO_RUNTIME", "").strip().lower()
    if override in ("0", "false", "no", "off"):
        return False
    if override in ("1", "true", "yes", "on"):
        return True
    if importlib.util.find_spec("openvino") is not None:
        return True
    for env_key in ("CHRONOS_OPENVINO_TOKENIZER_EXT", "V9_OV_TOKENIZER_EXT", "OPENVINO_LIB_DIR"):
        raw = env_map.get(env_key, "").strip()
        if raw and Path(raw).expanduser().exists():
            return True
    for fixed_dir in (Path("/opt/openvino_runtime"), Path("/opt/openvino/lib")):
        if fixed_dir.is_dir():
            return True
    return False


def _cuda_preferred(env_map: Mapping[str, str], system_name: str) -> bool:
    if system_name == "Darwin":
        return False
    if env_map.get("EDGE_DISABLE_CUDA_GPU", "").strip() == "1":
        return False
    override = env_map.get("CHRONOS_CUDA_RUNTIME", "").strip().lower()
    if override in ("0", "false", "no", "off"):
        return False
    if override in ("1", "true", "yes", "on"):
        return True
    if Path("/dev/nvidia0").exists():
        return True
    return False


def _is_openvino_entry(slug: str, entry: Mapping[str, Any] | None) -> bool:
    if isinstance(entry, Mapping):
        wf = str(entry.get("weight_format") or "").lower()
        if "openvino" in wf:
            return True
    return "openvino" in slug.lower()


def _dir_has_openvino_ir(model_dir: Path) -> bool:
    if not model_dir.is_dir():
        return False
    return any(
        (model_dir / marker).is_file()
        for marker in (
            "openvino_language_model.xml",
            "openvino_model.xml",
            "openvino_encoder_model.xml",
            "openvino_vision_embeddings_merger_model.xml",
        )
    )


def _canonical_v9rk_filename(entry: Mapping[str, Any] | None) -> str:
    if isinstance(entry, Mapping) and isinstance(entry.get("v9rk_bridge"), Mapping):
        declared = str(entry["v9rk_bridge"].get("filename") or PHASE1_DEFAULT_V9RK_FILENAME)
        if declared != PHASE1_DEFAULT_V9RK_FILENAME:
            raise ValueError(
                f"Non-canonical V9RK filename {declared!r}; expected {PHASE1_DEFAULT_V9RK_FILENAME!r}"
            )
    return PHASE1_DEFAULT_V9RK_FILENAME


def _canonical_v9pp_spec(
    entry: Mapping[str, Any] | None,
    model_manifest: Mapping[str, Any] | None = None,
) -> tuple[str, str | None]:
    expected_sha: str | None = None
    for container in (model_manifest, entry):
        if not isinstance(container, Mapping):
            continue
        pp_meta = container.get("v9pp_polarity_port")
        if isinstance(pp_meta, Mapping):
            declared = str(pp_meta.get("filename") or PHASE1_DEFAULT_V9PP_FILENAME)
            if declared != PHASE1_DEFAULT_V9PP_FILENAME:
                raise ValueError(
                    f"Non-canonical V9PP filename {declared!r}; expected {PHASE1_DEFAULT_V9PP_FILENAME!r}"
                )
            raw_sha = str(pp_meta.get("sha256") or "").strip().lower()
            if raw_sha:
                if not _HEX64_RE.match(raw_sha):
                    raise ValueError(f"Invalid SHA-256 hex for {declared}: {raw_sha!r}")
                if expected_sha is not None and expected_sha != raw_sha:
                    raise ValueError(
                        f"Conflicting {declared} SHA-256 between manifest ({expected_sha}) and catalog ({raw_sha})"
                    )
                expected_sha = raw_sha
    return PHASE1_DEFAULT_V9PP_FILENAME, expected_sha


def resolve_model_source(
    model_id_or_slug: str = PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG,
    *,
    staging_dir: str | Path | None = None,
    base_url: str | None = None,
    mirror: str = "huggingface",
    revision: str = "main",
    prefer_format: str = "auto",
    catalog: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Resolve model location with hardware-aware variant selection and local staging priority."""
    cat = catalog if catalog is not None else load_model_catalog()
    norm_prefer = _normalize_prefer_format(prefer_format)
    slug, entry = _lookup_catalog_entry(model_id_or_slug, cat)
    env_map = os.environ if env is None else env

    sys_name = env_map.get("CHRONOS_HOST_OS", "").strip() or platform.system()
    mach_name = (env_map.get("CHRONOS_HOST_ARCH", "").strip() or platform.machine()).lower()
    is_apple_arm64 = sys_name == "Darwin" and mach_name in ("arm64", "aarch64")
    is_intel_host = sys_name != "Darwin" and mach_name in ("x86_64", "amd64", "i386", "i686")

    ov_variant = dict(entry["openvino_variant"]) if isinstance(entry, dict) and isinstance(entry.get("openvino_variant"), dict) else None
    if norm_prefer == "openvino" and ov_variant is not None:
        slug = str(ov_variant["model_slug"])
        entry = ov_variant

    v9rk_name = _canonical_v9rk_filename(entry)

    def _cand_slugs_for(target_slug: str, target_entry: Mapping[str, Any] | None) -> list[str]:
        leg = str(target_entry.get("legacy_slug") or "") if isinstance(target_entry, Mapping) else ""
        cands = [target_slug, *([leg] if leg and leg != target_slug else [])]
        for extra_alias in BUILTIN_LOCAL_STAGING_DIR_ALIASES.get(target_slug, ()):
            if extra_alias not in cands:
                cands.append(extra_alias)
        return cands

    eff_staging: str | Path | None = staging_dir
    if eff_staging is None:
        for env_key in ("CHRONOS_STAGING_MODELS_DIR", "CHRONOS_LOCAL_MODEL_STAGING_DIR"):
            raw = env_map.get(env_key, "").strip()
            if raw:
                eff_staging = raw
                break

    if eff_staging is None and (env is None or env is os.environ):
        search_roots: list[Path] = []
        repo_root = _find_repo_root()
        if repo_root is not None:
            search_roots.append(repo_root)
            search_roots.extend(list(repo_root.parents)[:4])
        cwd_resolved = Path.cwd().resolve()
        search_roots.append(cwd_resolved)
        search_roots.extend(list(cwd_resolved.parents)[:4])
        cand_slugs = _cand_slugs_for(slug, entry)
        if norm_prefer == "auto" and is_intel_host and not is_apple_arm64 and ov_variant is not None:
            if _openvino_runtime_available(env_map) and not _cuda_preferred(env_map, sys_name):
                cand_slugs = _cand_slugs_for(str(ov_variant["model_slug"]), ov_variant) + cand_slugs
        for cand_root in search_roots:
            for cs in cand_slugs:
                wt_staged = cand_root / ".local" / "runs" / "single_track_staging" / "models" / cs
                if wt_staged.is_dir():
                    eff_staging = cand_root / ".local" / "runs" / "single_track_staging" / "models"
                    break
                default_staged = cand_root / DEFAULT_LOCAL_MODEL_STAGING_DIR / cs
                if default_staged.is_dir():
                    eff_staging = cand_root / DEFAULT_LOCAL_MODEL_STAGING_DIR
                    break
            if eff_staging is not None:
                break

    if (
        norm_prefer == "auto"
        and eff_staging is not None
        and ov_variant is not None
        and is_intel_host
        and not is_apple_arm64
        and _openvino_runtime_available(env_map)
        and not _cuda_preferred(env_map, sys_name)
    ):
        st_probe = Path(str(eff_staging)).expanduser()
        ov_slug = str(ov_variant["model_slug"])
        for ov_cand in _cand_slugs_for(ov_slug, ov_variant):
            ov_dir = st_probe / ov_cand
            if _dir_has_openvino_ir(ov_dir) or (ov_dir / "manifest.json").is_file():
                slug = ov_slug
                entry = ov_variant
                v9rk_name = _canonical_v9rk_filename(entry)
                break

    if _is_openvino_entry(slug, entry):
        resolved_format = "openvino"
    elif norm_prefer == "gguf":
        resolved_format = "gguf"
    else:
        resolved_format = "safetensors"

    if eff_staging is not None:
        st_path = Path(str(eff_staging)).expanduser()
        if ".." in Path(str(eff_staging)).parts:
            raise ValueError("staging_dir must not contain '..'")
        model_dir = st_path / slug
        leg_slug = str(entry.get("legacy_slug") or "") if isinstance(entry, dict) else ""
        if not model_dir.is_dir():
            for fb_slug in ([leg_slug] if leg_slug else []) + list(BUILTIN_LOCAL_STAGING_DIR_ALIASES.get(slug, ())):
                if fb_slug and (st_path / fb_slug).is_dir():
                    model_dir = st_path / fb_slug
                    break
        if norm_prefer == "auto" and resolved_format == "safetensors" and model_dir.is_dir():
            if not any(model_dir.glob("*.safetensors")) and any(model_dir.glob("*.gguf")):
                resolved_format = "gguf"
        v9rk_file = model_dir / v9rk_name
        return {
            "kind": "local_staging_dir",
            "model_slug": slug,
            "model_id": entry.get("model_id", model_id_or_slug) if entry else model_id_or_slug,
            "target": str(model_dir),
            "v9rk_target": str(v9rk_file),
            "exists": model_dir.is_dir(),
            "v9rk_exists": v9rk_file.is_file() and not v9rk_file.is_symlink(),
            "prefer_format": norm_prefer,
            "resolved_format": resolved_format,
            "catalog_entry": entry,
        }

    eff_url = base_url if base_url is not None else env_map.get("CHRONOS_MODEL_BASE_URL", "").strip()
    if eff_url:
        clean_url, kind = _validate_distribution_url(eff_url)
        return {
            "kind": kind,
            "model_slug": slug,
            "model_id": entry.get("model_id", model_id_or_slug) if entry else model_id_or_slug,
            "target": f"{clean_url}/{slug}",
            "v9rk_target": f"{clean_url}/{slug}/{v9rk_name}",
            "file_url_template": f"{clean_url}/{slug}/{{filename}}",
            "prefer_format": norm_prefer,
            "resolved_format": resolved_format,
            "catalog_entry": entry,
        }

    eff_mirror = (env_map.get("CHRONOS_MODEL_MIRROR", "") or mirror or "huggingface").strip().lower()
    if eff_mirror == "modelscope":
        pub_base = DEFAULT_MODELSCOPE_MODEL_BASE_URL
    elif eff_mirror == "huggingface":
        pub_base = DEFAULT_HF_MODEL_BASE_URL
    else:
        raise ValueError(f"Unsupported mirror: {eff_mirror!r} (expected 'huggingface' or 'modelscope')")

    return {
        "kind": "public_default",
        "mirror": eff_mirror,
        "revision": revision,
        "model_slug": slug,
        "model_id": entry.get("model_id", model_id_or_slug) if entry else model_id_or_slug,
        "target": f"{pub_base}/{slug}",
        "v9rk_target": f"{pub_base}/{slug}/resolve/{revision}/{v9rk_name}",
        "file_url_template": f"{pub_base}/{slug}/resolve/{revision}/{{filename}}",
        "prefer_format": norm_prefer,
        "resolved_format": resolved_format,
        "catalog_entry": entry,
    }


def _extract_manifest_checksums(manifest_doc: Mapping[str, Any]) -> dict[str, str]:
    checksums: dict[str, str] = {}
    files_obj = manifest_doc.get("files")
    if isinstance(files_obj, list):
        for item in files_obj:
            if not isinstance(item, dict):
                continue
            fname = item.get("filename") or item.get("path") or item.get("name")
            digest = item.get("sha256")
            if fname and digest:
                clean_name = _validate_rel_filename(str(fname))
                clean_hex = str(digest).strip().lower()
                if not _HEX64_RE.match(clean_hex):
                    raise ValueError(f"Invalid SHA-256 hex for {clean_name}: {digest!r}")
                checksums[clean_name] = clean_hex
    elif isinstance(files_obj, dict):
        for fname, meta in files_obj.items():
            clean_name = _validate_rel_filename(str(fname))
            digest = meta.get("sha256") if isinstance(meta, dict) else meta
            if digest:
                clean_hex = str(digest).strip().lower()
                if not _HEX64_RE.match(clean_hex):
                    raise ValueError(f"Invalid SHA-256 hex for {clean_name}: {digest!r}")
                checksums[clean_name] = clean_hex

    sha_map = manifest_doc.get("sha256")
    if isinstance(sha_map, dict):
        for fname, digest in sha_map.items():
            clean_name = _validate_rel_filename(str(fname))
            clean_hex = str(digest).strip().lower()
            if not _HEX64_RE.match(clean_hex):
                raise ValueError(f"Invalid SHA-256 hex for {clean_name}: {digest!r}")
            checksums[clean_name] = clean_hex
    return checksums


@dataclass(frozen=True)
class PretrainedModelRef:
    """Verified local cache reference returned by `from_pretrained(...)`."""

    model_id: str
    model_slug: str
    model_dir: Path
    v9rk_path: Path | None
    source_kind: str
    verified_files: dict[str, str]
    manifest: dict[str, Any] | None
    vision_v9rk_path: Path | None = None
    v9ek_path: Path | None = None
    v9pp_path: Path | None = None
    resolved_format: str = "safetensors"


def _default_cache_root(env: Mapping[str, str]) -> Path:
    env_cache = env.get("CHRONOS_CACHE_DIR", "").strip()
    if env_cache:
        return Path(env_cache).expanduser()
    return Path.home() / ".cache" / "chronos" / "models"


def _copy_or_link_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() == dst.resolve():
        return
    tmp = dst.with_name(f".{dst.name}.tmp.{os.getpid()}")
    if tmp.exists():
        tmp.unlink()
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def from_pretrained(
    model_id_or_slug: str = PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG,
    *,
    cache_dir: str | Path | None = None,
    staging_dir: str | Path | None = None,
    base_url: str | None = None,
    mirror: str = "huggingface",
    revision: str = "main",
    prefer_format: str = "auto",
    verify_sha256: bool = True,
    allow_network: bool = False,
    manifest_path: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> PretrainedModelRef:
    """Resolve, verify SHA-256, and cache lockless model weights + `.v9rk` in one call.

    Prioritizes local staging (`.local/staging/models/`, `staging_dir=`, or
    `CHRONOS_STAGING_MODELS_DIR` / `CHRONOS_LOCAL_MODEL_STAGING_DIR`) with zero
    network requests. Set `allow_network=True` only when downloading from a
    configured mirror or loopback test server.
    """
    env_map = os.environ if env is None else env
    catalog = load_model_catalog(manifest_path=manifest_path)
    src = resolve_model_source(
        model_id_or_slug,
        staging_dir=staging_dir,
        base_url=base_url,
        mirror=mirror,
        revision=revision,
        prefer_format=prefer_format,
        catalog=catalog,
        env=env_map,
    )
    slug = str(src["model_slug"])
    model_id = str(src["model_id"])
    resolved_format = str(src.get("resolved_format") or "safetensors")
    entry = src.get("catalog_entry")
    v9rk_name = _canonical_v9rk_filename(entry if isinstance(entry, Mapping) else None)

    cache_root = Path(cache_dir).expanduser() if cache_dir is not None else _default_cache_root(env_map)
    dest_dir = (cache_root / slug).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    verified: dict[str, str] = {}
    model_manifest: dict[str, Any] | None = None

    if src["kind"] == "local_staging_dir":
        staged_dir = Path(src["target"]).expanduser().resolve()
        if not staged_dir.is_dir():
            raise FileNotFoundError(f"Staged model directory not found: {staged_dir}")

        mf_file = staged_dir / "manifest.json"
        checksums: dict[str, str] = {}
        if mf_file.is_file():
            model_manifest = json.loads(mf_file.read_text(encoding="utf-8"))
            if not isinstance(model_manifest, dict):
                raise ValueError(f"Invalid manifest.json in {staged_dir}")
            checksums = _extract_manifest_checksums(model_manifest)

        required_files: list[str] = []
        if isinstance(entry, dict) and isinstance(entry.get("required_files"), list):
            required_files = [_validate_rel_filename(str(x)) for x in entry["required_files"]]

        if mf_file.is_symlink():
            raise ValueError(f"Symlink manifest.json is not allowed in staging: {mf_file}")
        v9pp_name, exp_v9pp_sha = _canonical_v9pp_spec(
            entry if isinstance(entry, Mapping) else None,
            model_manifest,
        )
        file_set: set[str] = set(checksums.keys()) | set(required_files)
        if not file_set:
            for item in sorted(staged_dir.iterdir()):
                if item.is_file() and not item.is_symlink() and item.name != "manifest.json":
                    file_set.add(item.name)
        elif (staged_dir / v9rk_name).is_file() and not (staged_dir / v9rk_name).is_symlink():
            file_set.add(v9rk_name)

        for rel_name in sorted(file_set):
            src_file = staged_dir / rel_name
            if src_file.is_symlink() or not src_file.is_file():
                raise FileNotFoundError(f"Missing or symlink model file in staging: {src_file}")
            actual_sha = _sha256_file(src_file)
            if verify_sha256 and checksums:
                if rel_name not in checksums:
                    raise ValueError(f"File {rel_name} missing from staging manifest.json SHA-256 checksums")
                if actual_sha != checksums[rel_name]:
                    raise ValueError(
                        f"SHA-256 verification failed for {rel_name}: "
                        f"got {actual_sha}, manifest declares {checksums[rel_name]}"
                    )
            if verify_sha256 and rel_name == v9pp_name and exp_v9pp_sha and actual_sha != exp_v9pp_sha:
                raise ValueError(
                    f"SHA-256 verification failed for {v9pp_name}: "
                    f"got {actual_sha}, catalog declares {exp_v9pp_sha}"
                )
            _copy_or_link_file(src_file, dest_dir / rel_name)
            verified[rel_name] = actual_sha

        # Also sync a staged `chronos_polarity_port.v9pp` sidecar when its SHA-256 is registered in
        # catalog/manifest metadata even if `manifest.json["files"]` was generated before `.v9pp` issuance.
        cand_v9pp = staged_dir / v9pp_name
        if v9pp_name not in verified and (cand_v9pp.exists() or cand_v9pp.is_symlink()):
            if cand_v9pp.is_symlink() or not cand_v9pp.is_file():
                raise ValueError(f"Symlink or non-regular {v9pp_name} is not allowed in staging: {cand_v9pp}")
            if not verify_sha256 or exp_v9pp_sha is not None:
                actual_pp_sha = _sha256_file(cand_v9pp)
                if verify_sha256 and exp_v9pp_sha is not None and actual_pp_sha != exp_v9pp_sha:
                    raise ValueError(
                        f"SHA-256 verification failed for {v9pp_name}: "
                        f"got {actual_pp_sha}, expected {exp_v9pp_sha}"
                    )
                _copy_or_link_file(cand_v9pp, dest_dir / v9pp_name)
                verified[v9pp_name] = actual_pp_sha

        if mf_file.is_file():
            _copy_or_link_file(mf_file, dest_dir / "manifest.json")

        v9rk_cached = dest_dir / v9rk_name
        has_bridge = v9rk_cached.is_file() and not v9rk_cached.is_symlink()
        vis_cached = dest_dir / PHASE1_VISION_V9RK_FILENAME
        has_vis_bridge = vis_cached.is_file() and not vis_cached.is_symlink()
        v9pp_cached = dest_dir / v9pp_name
        has_v9pp = (
            v9pp_name in verified
            and v9pp_cached.is_file()
            and not v9pp_cached.is_symlink()
        )
        v9ek_cached: Path | None = None
        for cand_v9ek in (staged_dir / PHASE1_DEFAULT_V9EK_FILENAME, staged_dir.parent / PHASE1_DEFAULT_V9EK_FILENAME):
            if cand_v9ek.is_file() and not cand_v9ek.is_symlink():
                ek_sha = _sha256_file(cand_v9ek)
                exp_ek = None
                if isinstance(model_manifest, dict) and isinstance(model_manifest.get("epistemic_fast_kernel"), dict):
                    exp_ek = str(model_manifest["epistemic_fast_kernel"].get("sha256") or "").strip().lower() or None
                elif isinstance(catalog.get("shared_epistemic_fast_kernel"), dict):
                    exp_ek = str(catalog["shared_epistemic_fast_kernel"].get("sha256") or "").strip().lower() or None
                if verify_sha256 and exp_ek and ek_sha != exp_ek:
                    raise ValueError(f"SHA-256 verification failed for {PHASE1_DEFAULT_V9EK_FILENAME}: got {ek_sha}, expected {exp_ek}")
                dst_ek = cache_root / PHASE1_DEFAULT_V9EK_FILENAME
                _copy_or_link_file(cand_v9ek, dst_ek)
                v9ek_cached = dst_ek
                break
        return PretrainedModelRef(
            model_id=model_id,
            model_slug=slug,
            model_dir=dest_dir,
            v9rk_path=v9rk_cached if has_bridge else None,
            source_kind="local_staging_dir",
            verified_files=verified,
            manifest=model_manifest,
            vision_v9rk_path=vis_cached if has_vis_bridge else None,
            v9ek_path=v9ek_cached,
            v9pp_path=v9pp_cached if has_v9pp else None,
            resolved_format=resolved_format,
        )

    # Check if already verified in local cache before any network pull
    cached_mf = dest_dir / "manifest.json"
    if cached_mf.is_file() and not cached_mf.is_symlink():
        model_manifest = json.loads(cached_mf.read_text(encoding="utf-8"))
        checksums = _extract_manifest_checksums(model_manifest) if isinstance(model_manifest, dict) else {}
        v9pp_name_c, exp_v9pp_sha_c = _canonical_v9pp_spec(
            entry if isinstance(entry, Mapping) else None,
            model_manifest if isinstance(model_manifest, Mapping) else None,
        )
        req_cache: list[str] = []
        if isinstance(entry, dict) and isinstance(entry.get("required_files"), list):
            req_cache = [_validate_rel_filename(str(x)) for x in entry["required_files"]]
        cache_complete = bool(checksums) and all(rf in checksums for rf in req_cache) and all(
            (dest_dir / fn).is_file() and not (dest_dir / fn).is_symlink() for fn in checksums
        )
        if cache_complete:
            for fn, expected_hex in sorted(checksums.items()):
                actual_sha = _sha256_file(dest_dir / fn)
                if verify_sha256 and actual_sha != expected_hex:
                    raise ValueError(
                        f"Cached file SHA-256 mismatch for {fn}: got {actual_sha}, manifest declares {expected_hex}"
                    )
                if verify_sha256 and fn == v9pp_name_c and exp_v9pp_sha_c and actual_sha != exp_v9pp_sha_c:
                    raise ValueError(
                        f"Cached file SHA-256 mismatch for {fn}: got {actual_sha}, catalog declares {exp_v9pp_sha_c}"
                    )
                verified[fn] = actual_sha
            v9pp_cached_hit = dest_dir / v9pp_name_c
            if v9pp_name_c not in verified and v9pp_cached_hit.is_file() and not v9pp_cached_hit.is_symlink():
                if not verify_sha256 or exp_v9pp_sha_c is not None:
                    actual_pp_hit = _sha256_file(v9pp_cached_hit)
                    if verify_sha256 and exp_v9pp_sha_c is not None and actual_pp_hit != exp_v9pp_sha_c:
                        raise ValueError(
                            f"Cached file SHA-256 mismatch for {v9pp_name_c}: "
                            f"got {actual_pp_hit}, expected {exp_v9pp_sha_c}"
                        )
                    verified[v9pp_name_c] = actual_pp_hit
            has_v9pp_hit = (
                v9pp_name_c in verified
                and v9pp_cached_hit.is_file()
                and not v9pp_cached_hit.is_symlink()
            )
            v9rk_cached = dest_dir / v9rk_name
            has_bridge = (
                v9rk_name in verified
                and v9rk_cached.is_file()
                and not v9rk_cached.is_symlink()
            )
            vis_cached = dest_dir / PHASE1_VISION_V9RK_FILENAME
            has_vis_bridge = (
                PHASE1_VISION_V9RK_FILENAME in verified
                and vis_cached.is_file()
                and not vis_cached.is_symlink()
            )
            v9ek_cached_hit = cache_root / PHASE1_DEFAULT_V9EK_FILENAME
            return PretrainedModelRef(
                model_id=model_id,
                model_slug=slug,
                model_dir=dest_dir,
                v9rk_path=v9rk_cached if has_bridge else None,
                source_kind="local_cache_hit",
                verified_files=verified,
                manifest=model_manifest,
                vision_v9rk_path=vis_cached if has_vis_bridge else None,
                v9ek_path=v9ek_cached_hit if (v9ek_cached_hit.is_file() and not v9ek_cached_hit.is_symlink()) else None,
                v9pp_path=v9pp_cached_hit if has_v9pp_hit else None,
                resolved_format=resolved_format,
            )

    if not allow_network:
        raise RuntimeError(
            f"Model {model_id!r} not found in local staging or cache ({dest_dir}) and allow_network=False. "
            f"Stage files under `{DEFAULT_LOCAL_MODEL_STAGING_DIR}/{slug}` (or pass staging_dir=), "
            f"or pass allow_network=True to pull from {src['target']}."
        )

    url_tmpl = str(src["file_url_template"])
    mf_url = url_tmpl.format(filename="manifest.json")
    with urllib.request.urlopen(mf_url, timeout=30) as resp:
        raw_mf = resp.read()
    model_manifest = json.loads(raw_mf.decode("utf-8"))
    if not isinstance(model_manifest, dict):
        raise ValueError(f"Invalid remote manifest.json from {mf_url}")
    checksums = _extract_manifest_checksums(model_manifest)
    if not checksums:
        raise ValueError(f"Remote manifest.json from {mf_url} lists zero verifiable files")

    v9pp_name_dl, exp_v9pp_sha_dl = _canonical_v9pp_spec(
        entry if isinstance(entry, Mapping) else None,
        model_manifest,
    )
    for rel_name, expected_hex in sorted(checksums.items()):
        file_url = url_tmpl.format(filename=rel_name)
        dst_file = dest_dir / rel_name
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = dst_file.with_name(f".{dst_file.name}.tmp.{os.getpid()}")
        with urllib.request.urlopen(file_url, timeout=120) as resp, tmp_file.open("wb") as out_fh:
            shutil.copyfileobj(resp, out_fh)
        actual_sha = _sha256_file(tmp_file)
        if verify_sha256 and actual_sha != expected_hex:
            tmp_file.unlink(missing_ok=True)
            raise ValueError(
                f"Downloaded file SHA-256 mismatch for {rel_name}: got {actual_sha}, manifest declares {expected_hex}"
            )
        if verify_sha256 and rel_name == v9pp_name_dl and exp_v9pp_sha_dl and actual_sha != exp_v9pp_sha_dl:
            tmp_file.unlink(missing_ok=True)
            raise ValueError(
                f"Downloaded file SHA-256 mismatch for {rel_name}: got {actual_sha}, catalog declares {exp_v9pp_sha_dl}"
            )
        os.replace(tmp_file, dst_file)
        verified[rel_name] = actual_sha

    (dest_dir / "manifest.json").write_bytes(raw_mf)
    v9rk_cached = dest_dir / v9rk_name
    has_bridge = v9rk_cached.is_file() and not v9rk_cached.is_symlink()
    vis_cached = dest_dir / PHASE1_VISION_V9RK_FILENAME
    v9pp_cached_dl = dest_dir / v9pp_name_dl
    has_v9pp_dl = (
        v9pp_name_dl in verified
        and v9pp_cached_dl.is_file()
        and not v9pp_cached_dl.is_symlink()
    )

    v9ek_path: Path | None = None
    shared_v9ek = catalog.get("shared_epistemic_fast_kernel")
    exp_ek: str | None = None
    if isinstance(model_manifest.get("epistemic_fast_kernel"), dict):
        exp_ek = str(model_manifest["epistemic_fast_kernel"].get("sha256") or "").strip().lower() or None
    elif isinstance(shared_v9ek, dict):
        exp_ek = str(shared_v9ek.get("sha256") or "").strip().lower() or None

    v9ek_dst = cache_root / PHASE1_DEFAULT_V9EK_FILENAME
    in_model_v9ek = dest_dir / PHASE1_DEFAULT_V9EK_FILENAME
    if in_model_v9ek.is_file() and not in_model_v9ek.is_symlink():
        ek_sha = _sha256_file(in_model_v9ek)
        if verify_sha256 and exp_ek and ek_sha != exp_ek:
            raise ValueError(
                f"Downloaded file SHA-256 mismatch for {PHASE1_DEFAULT_V9EK_FILENAME}: "
                f"got {ek_sha}, expected {exp_ek}"
            )
        _copy_or_link_file(in_model_v9ek, v9ek_dst)
        v9ek_path = v9ek_dst
    elif v9ek_dst.is_file() and not v9ek_dst.is_symlink():
        ek_sha = _sha256_file(v9ek_dst)
        if not verify_sha256 or not exp_ek or ek_sha == exp_ek:
            v9ek_path = v9ek_dst

    if v9ek_path is None and (has_bridge or isinstance(shared_v9ek, dict)) and isinstance(shared_v9ek, dict):
        release_base = os.environ.get("CHRONOS_RELEASE_BASE_URL", DEFAULT_RELEASE_BASE_URL).strip() or DEFAULT_RELEASE_BASE_URL
        v9ek_url = f"{release_base.rstrip('/')}/{PHASE1_DEFAULT_V9EK_FILENAME}"
        tmp_ek = v9ek_dst.with_name(f".{v9ek_dst.name}.tmp.{os.getpid()}")
        v9ek_dst.parent.mkdir(parents=True, exist_ok=True)
        fetched = False
        try:
            with urllib.request.urlopen(v9ek_url, timeout=120) as resp, tmp_ek.open("wb") as out_fh:
                shutil.copyfileobj(resp, out_fh)
            fetched = True
        except (urllib.error.URLError, TimeoutError, OSError):
            tmp_ek.unlink(missing_ok=True)
        if fetched:
            ek_sha = _sha256_file(tmp_ek)
            if verify_sha256 and exp_ek and ek_sha != exp_ek:
                tmp_ek.unlink(missing_ok=True)
                raise ValueError(
                    f"Downloaded file SHA-256 mismatch for {PHASE1_DEFAULT_V9EK_FILENAME}: "
                    f"got {ek_sha}, expected {exp_ek}"
                )
            os.replace(tmp_ek, v9ek_dst)
            v9ek_path = v9ek_dst

    return PretrainedModelRef(
        model_id=model_id,
        model_slug=slug,
        model_dir=dest_dir,
        v9rk_path=v9rk_cached if has_bridge else None,
        source_kind=str(src["kind"]),
        verified_files=verified,
        manifest=model_manifest,
        vision_v9rk_path=vis_cached if vis_cached.is_file() and not vis_cached.is_symlink() else None,
        v9ek_path=v9ek_path,
        v9pp_path=v9pp_cached_dl if has_v9pp_dl else None,
        resolved_format=resolved_format,
    )
