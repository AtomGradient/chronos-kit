# Copyright (c) 2026 AtomGradient
"""Developer-facing thin FFI entrypoint for Chronos Infer SDK (Phase 1 lockless).

All model execution, tokenization, sampling, and coordinate-bridge validation stay
inside the compiled native C++ library via ``v9_python_bridge``. This module contains
zero model math, zero learning state machines, and zero imports from ``core/python``.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import platform
import re
import sys
import time
from typing import Any, Callable, Mapping, Sequence
import urllib.parse

from .client import NativeError, Runtime

_PKGS_ROOT = Path(__file__).resolve().parents[1] / "packages"
for _pkg_dir in (_PKGS_ROOT / "chronos-learn", _PKGS_ROOT / "chronos-infer"):
    if _pkg_dir.is_dir() and str(_pkg_dir) not in sys.path:
        sys.path.insert(0, str(_pkg_dir))

from chronos_infer import (  # noqa: E402
    ASROutput,
    ASRSession,
    BackendKind,
    BrainAnswer,
    ChronosBrain,
    ChronosInferCAbi,
    ChronosInferError,
    ColockMode,
    DualHiddenTap,
    HardwareFamily,
    InferOutput,
    LLMSession,
    TTSOutput,
    TTSSession,
    VLMOutput,
    VLMSession,
    resolve_infer_library,
)
from chronos_learn import (  # noqa: E402
    PretrainedModelRef,
    from_pretrained,
    load_model_catalog,
)

PHASE1_LOCKLESS_DEFAULT_MODEL_ID = "AtomGradient/Qwen3.5-Chronos-0.8B-4bit"
PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG = "Qwen3.5-Chronos-0.8B-4bit"
PHASE1_DEFAULT_V9RK_FILENAME = "chronos_coupling.v9rk"
PHASE1_COLOCK_MODE = "compat"

DEFAULT_HF_MODEL_BASE_URL = "https://huggingface.co/AtomGradient"
DEFAULT_MODELSCOPE_MODEL_BASE_URL = "https://modelscope.cn/models/AtomGradIent"
DEFAULT_LOCAL_MODEL_STAGING_DIR = ".local/staging/models"

_SUPPORTED_BACKENDS = frozenset({"native", "openvino", "learning"})
_SUPPORTED_D_RAW = frozenset({1024, 2560, 4096})
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,126}$")
_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(?::[1-9][0-9]{0,4})?$")
_LOOPBACK_HOST_RE = re.compile(r"^(?:127\.0\.0\.1|localhost)(?::[1-9][0-9]{0,4})?$")
_RFC1918_RE = re.compile(
    r"^(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})$"
)


def _is_strict_int(value: Any) -> bool:
    return type(value) is int


def _is_strict_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value))


def _check_no_nul(value: str, field_name: str) -> str:
    if not isinstance(value, str) or "\0" in value:
        raise ValueError(f"{field_name} must be a string without NUL bytes")
    return value


def _native_lib_filename() -> str:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return "libv9_python.dylib"
    if sys_name == "Windows":
        return "v9_python.dll"
    return "libv9_python.so"


def resolve_native_library(library: str | Path | None = None) -> Path:
    """Resolve the compiled ``v9_python`` shared library without host-private paths."""
    if library is not None:
        p = Path(library).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Chronos Infer native library not found: {p}")
        return p

    for env_key in (
        "CHRONOS_INFER_PYTHON_LIBRARY",
        "V9_PYTHON_LIBRARY",
        "V9_TEST_LIBRARY",
    ):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if p.is_file():
                return p

    lib_name = _native_lib_filename()
    pkg_root = Path(__file__).resolve().parents[1]
    repo_root = Path(__file__).resolve().parents[4]
    candidates = [
        pkg_root / "build" / lib_name,
        repo_root / ".local" / "build" / "core" / "python_sdk" / lib_name,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()

    raise FileNotFoundError(
        "Chronos Infer native bridge library not found; pass library= or set "
        "CHRONOS_INFER_PYTHON_LIBRARY / V9_PYTHON_LIBRARY, or build via `./harness/chronos build core`."
    )


def load_lockless_model_manifest(manifest_path: str | Path | None = None) -> dict[str, Any]:
    """Load the Phase 1 lockless model release manifest JSON."""
    if manifest_path is not None:
        target = Path(manifest_path).expanduser().resolve()
    else:
        env_override = os.environ.get("CHRONOS_MODEL_MANIFEST", "").strip()
        if env_override:
            target = Path(env_override).expanduser().resolve()
        else:
            target = (
                Path(__file__).resolve().parents[4]
                / "docs"
                / "releases"
                / "v9_phase1_lockless_models.v1.json"
            )
    if not target.is_file():
        raise FileNotFoundError(f"Lockless model manifest not found: {target}")
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != "chronos.v9.phase1_lockless_model_manifest.v1":
        raise ValueError("Invalid Phase 1 lockless model manifest schema")
    return data


def _validate_distribution_url(raw: str) -> tuple[str, str]:
    trimmed = _check_no_nul(raw, "base_url").strip().rstrip("/")
    if not trimmed or len(trimmed) > 512:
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


def _validate_staging_dir(raw: str | Path) -> Path:
    text = _check_no_nul(str(raw), "staging_dir").strip()
    if not text or len(text) > 512:
        raise ValueError("staging_dir must be a non-empty path")
    parts = re.split(r"[\\/]+", text)
    if ".." in parts:
        raise ValueError("staging_dir must not contain '..' path traversal segments")
    return Path(text)


def resolve_model_source(
    model_slug: str = PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG,
    *,
    staging_dir: str | Path | None = None,
    base_url: str | None = None,
    mirror: str = "huggingface",
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Resolve an isomorphic Phase 1 lockless model package location.

    Resolution precedence matches ``cloud/web/lib/distribution.ts`` and ``chronos-cli``:
    1. Explicit ``staging_dir`` or ``CHRONOS_LOCAL_MODEL_STAGING_DIR``
    2. Explicit ``base_url`` or ``CHRONOS_MODEL_BASE_URL`` (https or loopback http)
    3. Public mirror default (``huggingface`` or ``modelscope`` via ``CHRONOS_MODEL_MIRROR``)
    """
    if not isinstance(model_slug, str) or not _SLUG_RE.match(model_slug):
        raise ValueError(f"Invalid model_slug: {model_slug!r}")
    env_map = os.environ if env is None else env

    eff_staging = staging_dir if staging_dir is not None else env_map.get("CHRONOS_LOCAL_MODEL_STAGING_DIR", "").strip()
    if eff_staging:
        st_path = _validate_staging_dir(eff_staging)
        model_dir = st_path / model_slug
        v9rk_file = model_dir / PHASE1_DEFAULT_V9RK_FILENAME
        return {
            "kind": "local_staging_dir",
            "phase": "phase1_lockless",
            "colock_mode": PHASE1_COLOCK_MODE,
            "model_slug": model_slug,
            "target": str(model_dir),
            "v9rk_target": str(v9rk_file),
            "exists": model_dir.is_dir(),
            "v9rk_exists": v9rk_file.is_file() and not v9rk_file.is_symlink(),
        }

    eff_url = base_url if base_url is not None else env_map.get("CHRONOS_MODEL_BASE_URL", "").strip()
    if eff_url:
        clean_url, kind = _validate_distribution_url(eff_url)
        return {
            "kind": kind,
            "phase": "phase1_lockless",
            "colock_mode": PHASE1_COLOCK_MODE,
            "model_slug": model_slug,
            "target": f"{clean_url}/{model_slug}",
            "v9rk_target": f"{clean_url}/{model_slug}/{PHASE1_DEFAULT_V9RK_FILENAME}",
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
        "phase": "phase1_lockless",
        "colock_mode": PHASE1_COLOCK_MODE,
        "mirror": eff_mirror,
        "model_slug": model_slug,
        "target": f"{pub_base}/{model_slug}",
        "v9rk_target": f"{pub_base}/{model_slug}/resolve/main/{PHASE1_DEFAULT_V9RK_FILENAME}",
        "local_staging_convention": f"{DEFAULT_LOCAL_MODEL_STAGING_DIR}/{model_slug}",
    }


@dataclass(frozen=True)
class SamplingParams:
    """Validated sampling configuration forwarded directly to native C++."""

    temperature: float = 0.0
    top_p: float = 1.0
    top_k: int = 0
    min_p: float = 0.0
    repetition_penalty: float = 1.0
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    seed: int = 0

    def __post_init__(self) -> None:
        if not _is_strict_number(self.temperature) or not 0.0 <= float(self.temperature) <= 2.0:
            raise ValueError("temperature must be a finite number in [0.0, 2.0]")
        if not _is_strict_number(self.top_p) or not 1.0e-4 <= float(self.top_p) <= 1.0:
            raise ValueError("top_p must be a finite number in [1e-4, 1.0]")
        if not _is_strict_int(self.top_k) or not 0 <= self.top_k <= 1024:
            raise ValueError("top_k must be an integer in [0, 1024]")
        if not _is_strict_number(self.min_p) or not 0.0 <= float(self.min_p) <= 1.0:
            raise ValueError("min_p must be a finite number in [0.0, 1.0]")
        if not _is_strict_number(self.repetition_penalty) or not 1.0 <= float(self.repetition_penalty) <= 2.0:
            raise ValueError("repetition_penalty must be a finite number in [1.0, 2.0]")
        if not _is_strict_number(self.presence_penalty) or not -2.0 <= float(self.presence_penalty) <= 2.0:
            raise ValueError("presence_penalty must be a finite number in [-2.0, 2.0]")
        if not _is_strict_number(self.frequency_penalty) or not -2.0 <= float(self.frequency_penalty) <= 2.0:
            raise ValueError("frequency_penalty must be a finite number in [-2.0, 2.0]")
        if not _is_strict_int(self.seed) or not 0 <= self.seed < (1 << 63):
            raise ValueError("seed must be an integer in [0, 2^63)")

    def to_bridge_kwargs(self) -> dict[str, Any]:
        return {
            "temperature": float(self.temperature),
            "top_p": float(self.top_p),
            "top_k": int(self.top_k),
            "min_p": float(self.min_p),
            "repetition_penalty": float(self.repetition_penalty),
            "presence_penalty": float(self.presence_penalty),
            "frequency_penalty": float(self.frequency_penalty),
            "seed": int(self.seed),
        }


@dataclass
class InferConfig:
    """Configuration for a Phase 1 lockless ``InferSession``."""

    model_path: str | Path | None = None
    backend: str = "native"
    prefer_metal: bool | None = True
    max_context_tokens: int = 2048
    max_memo_entries: int = 2
    d_raw: int = 1024
    v9rk_path: str | Path | None = None
    colock_mode: str = PHASE1_COLOCK_MODE
    device: str = "CPU"
    tokenizer_extension: str | Path = ""
    cache_dir: str | Path = ""
    prefill_chunk_tokens: int = 512
    max_memo_mb: int = 192
    library: str | Path | None = None
    version_contract: str | Path | None = None
    max_pending_streams: int = 2
    projection_key: str | None = None
    sketch_key: str | None = None
    owner_key: str | None = None
    sampling: SamplingParams | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.backend, str) or self.backend not in _SUPPORTED_BACKENDS:
            raise ValueError(f"Unsupported backend {self.backend!r}; expected one of {sorted(_SUPPORTED_BACKENDS)}")
        if self.prefer_metal is not None and type(self.prefer_metal) is not bool:
            raise ValueError("prefer_metal must be bool or None")
        if not _is_strict_int(self.max_context_tokens) or not 256 <= self.max_context_tokens <= 32768:
            raise ValueError("max_context_tokens must be an integer in [256, 32768]")
        if not _is_strict_int(self.max_memo_entries) or not 0 <= self.max_memo_entries <= 64:
            raise ValueError("max_memo_entries must be an integer in [0, 64]")
        if not _is_strict_int(self.d_raw) or self.d_raw not in _SUPPORTED_D_RAW:
            raise ValueError(f"d_raw must be one of {sorted(_SUPPORTED_D_RAW)}")
        if not _is_strict_int(self.max_pending_streams) or not 1 <= self.max_pending_streams <= 32:
            raise ValueError("max_pending_streams must be an integer in [1, 32]")
        if self.colock_mode != PHASE1_COLOCK_MODE:
            raise ValueError(
                f"Phase 1 Chronos Infer SDK requires colock_mode={PHASE1_COLOCK_MODE!r} "
                "(V9_COLOCK_ENFORCE_COMPAT=0)"
            )
        if self.sampling is not None and not isinstance(self.sampling, SamplingParams):
            raise ValueError("sampling must be a SamplingParams instance or None")
        if self.backend == "native":
            if self.model_path is None or not str(self.model_path).strip():
                raise ValueError("model_path is required when backend='native'")
            _check_no_nul(str(self.model_path), "model_path")
        elif self.backend == "openvino":
            if self.model_path is None or not str(self.model_path).strip():
                raise ValueError("model_path (model_dir) is required when backend='openvino'")
            _check_no_nul(str(self.model_path), "model_path")
            if not isinstance(self.device, str) or not self.device.strip():
                raise ValueError("device is required when backend='openvino'")
            if not _is_strict_int(self.prefill_chunk_tokens) or not 1 <= self.prefill_chunk_tokens <= 2048:
                raise ValueError("prefill_chunk_tokens must be an integer in [1, 2048]")
            if not _is_strict_int(self.max_memo_mb) or not 0 <= self.max_memo_mb <= 2048:
                raise ValueError("max_memo_mb must be an integer in [0, 2048]")
        if self.v9rk_path is not None:
            _check_no_nul(str(self.v9rk_path), "v9rk_path")
        for key_name in ("projection_key", "sketch_key", "owner_key"):
            val = getattr(self, key_name)
            if val is not None:
                if not isinstance(val, str) or not val or "\0" in val:
                    raise ValueError(f"{key_name} must be a non-empty string without NUL bytes")

    def to_runtime_config(self) -> dict[str, Any]:
        """Serialize configuration for ``v9_python_create``.

        When caller credentials are omitted, generates an ephemeral CSPRNG owner key per
        session and derives ``projection_key`` / ``sketch_key`` via RFC 5869 HKDF-SHA256.
        """
        owner_k = self.owner_key if self.owner_key else os.urandom(32).hex()
        prk = hmac.new(b"chronos.v9.learn.key_hierarchy.v1", owner_k.encode("utf-8"), hashlib.sha256).digest()
        proj_k = (
            self.projection_key
            if self.projection_key
            else hmac.new(prk, b"projection_key_v1\x01", hashlib.sha256).hexdigest()
        )
        sketch_k = (
            self.sketch_key
            if self.sketch_key
            else hmac.new(prk, b"sketch_key_v1\x01", hashlib.sha256).hexdigest()
        )
        cfg: dict[str, Any] = {
            "backend": self.backend,
            "d_raw": self.d_raw,
            "max_context_tokens": self.max_context_tokens,
            "max_memo_entries": self.max_memo_entries,
            "projection_key": proj_k,
            "sketch_key": sketch_k,
            "owner_key": owner_k,
        }
        if self.backend == "native":
            cfg["model_path"] = str(self.model_path)
            if self.prefer_metal is not None:
                cfg["prefer_metal"] = self.prefer_metal
        elif self.backend == "openvino":
            cfg["model_dir"] = str(self.model_path)
            cfg["device"] = self.device
            cfg["tokenizer_extension"] = str(self.tokenizer_extension)
            cfg["cache_dir"] = str(self.cache_dir)
            cfg["prefill_chunk_tokens"] = self.prefill_chunk_tokens
            cfg["max_memo_mb"] = self.max_memo_mb
        elif self.prefer_metal is not None:
            cfg["prefer_metal"] = self.prefer_metal
        return cfg


@dataclass(frozen=True)
class InferResult:
    """Structured inference result returned by ``InferSession.generate``."""

    text: str
    generated_tokens: int
    finish_reason: str
    prefill_ms: float
    decode_ms: float
    total_ms: float
    ttft_ms: float | None
    tokens_per_second: float
    memo_hit: bool
    raw: dict[str, Any]


class InferSession:
    """Developer-friendly thin FFI session for Phase 1 lockless Chronos inference.

    Use as a context manager so the underlying native handle is always released cleanly::

        with InferSession.open(model_path="./Qwen3.5-Chronos-0.8B-4bit") as session:
            result = session.generate("Hello Chronos", max_new_tokens=32)
    """

    def __init__(self, config: InferConfig, *, _runtime: Any | None = None) -> None:
        if not isinstance(config, InferConfig):
            raise TypeError("config must be an InferConfig instance")
        self.config = config
        self._closed = False
        self._v9rk_loaded = False
        self._v9rk_path: str | None = None
        self._cabi_llm: LLMSession | None = None
        self._runtime: Any = (
            _runtime
            if _runtime is not None
            else Runtime(
                config.to_runtime_config(),
                library=resolve_native_library(config.library),
                version_contract=config.version_contract,
                max_pending_streams=config.max_pending_streams,
            )
        )
        try:
            if config.sampling is not None:
                self.configure_sampling(config.sampling)
            if config.v9rk_path is not None:
                self.load_v9rk(config.v9rk_path)
        except BaseException:
            self.close()
            raise

    @classmethod
    def open(
        cls,
        model_path: str | Path | None = None,
        *,
        backend: str = "native",
        prefer_metal: bool | None = True,
        max_context_tokens: int = 2048,
        max_memo_entries: int = 2,
        d_raw: int = 1024,
        v9rk_path: str | Path | None = None,
        sampling: SamplingParams | None = None,
        library: str | Path | None = None,
        version_contract: str | Path | None = None,
        device: str = "CPU",
        tokenizer_extension: str | Path = "",
        cache_dir: str | Path = "",
        max_pending_streams: int = 2,
    ) -> InferSession:
        """Convenience constructor for opening a Phase 1 lockless inference session."""
        cfg = InferConfig(
            model_path=model_path,
            backend=backend,
            prefer_metal=prefer_metal,
            max_context_tokens=max_context_tokens,
            max_memo_entries=max_memo_entries,
            d_raw=d_raw,
            v9rk_path=v9rk_path,
            sampling=sampling,
            library=library,
            version_contract=version_contract,
            device=device,
            tokenizer_extension=tokenizer_extension,
            cache_dir=cache_dir,
            max_pending_streams=max_pending_streams,
        )
        return cls(cfg)

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def runtime(self) -> Any:
        self._ensure_open("runtime")
        return self._runtime

    def _ensure_open(self, operation: str) -> None:
        if self._closed:
            raise NativeError(operation, -2, "InferSession is closed")

    def status(self) -> dict[str, Any]:
        self._ensure_open("status")
        return self._runtime.status()

    def execution_info(self) -> dict[str, Any]:
        st = self.status()
        exec_block = dict(st.get("execution", {}))
        exec_block.setdefault("backend", self.config.backend)
        exec_block["phase"] = "phase1_lockless"
        exec_block["colock_mode"] = self.config.colock_mode
        exec_block["v9rk_loaded"] = self._v9rk_loaded
        exec_block["v9rk_filename"] = Path(self._v9rk_path).name if self._v9rk_path else None
        return exec_block

    def configure_sampling(self, params: SamplingParams) -> dict[str, Any]:
        self._ensure_open("configure_sampling")
        if not isinstance(params, SamplingParams):
            raise TypeError("params must be a SamplingParams instance")
        return self._runtime.set_sampling_config(**params.to_bridge_kwargs())

    def sampling_config(self) -> dict[str, Any]:
        self._ensure_open("sampling_config")
        return self._runtime.get_sampling_config()

    def load_v9rk(self, path: str | Path) -> dict[str, Any]:
        """Load a precompiled ``.v9rk`` (`0x4B523956`) coupling bridge into the native runtime."""
        self._ensure_open("load_v9rk")
        raw = _check_no_nul(str(path), "v9rk_path").strip()
        if not raw:
            raise ValueError("v9rk_path must be non-empty")
        p = Path(raw)
        if p.is_symlink():
            raise ValueError("v9rk_path must not be a symlink")
        if not p.is_file() or p.stat().st_size <= 0:
            raise FileNotFoundError(f"v9rk coordinate bridge file not found or empty: {p}")
        res = self._runtime.load_em_anchor_frame(str(p.resolve()))
        if self._cabi_llm is not None and not self._cabi_llm.closed:
            self._cabi_llm.attach_v9rk(p.resolve())
        self._v9rk_loaded = True
        self._v9rk_path = str(p.resolve())
        return res

    def _can_use_cabi_llm(self) -> bool:
        if self._cabi_llm is not None and not self._cabi_llm.closed:
            return True
        if self.config.model_path is None:
            return False
        mp = Path(self.config.model_path).expanduser()
        if not (mp.is_dir() and (mp / "config.json").is_file() and (mp / "tokenizer.json").is_file()):
            return False
        try:
            resolve_infer_library()
            return True
        except FileNotFoundError:
            return False

    def _ensure_cabi_llm(self) -> LLMSession:
        self._ensure_open("_ensure_cabi_llm")
        if self._cabi_llm is not None and not self._cabi_llm.closed:
            return self._cabi_llm
        if self.config.model_path is None:
            raise NativeError("cabi_llm", -22, "model_path is required for libchronos_infer session")
        if self.config.backend == "openvino":
            sess = LLMSession.open_openvino(
                self.config.model_path,
                device=self.config.device,
                tokenizer_extension=self.config.tokenizer_extension or None,
                compiled_cache_dir=self.config.cache_dir or None,
                v9rk_path=self._v9rk_path,
                max_context_tokens=self.config.max_context_tokens,
                prefill_chunk_tokens=self.config.prefill_chunk_tokens,
                max_memo_entries=self.config.max_memo_entries,
            )
        else:
            pref = BackendKind.APPLE_METAL if self.config.prefer_metal else BackendKind.CPU_SIMD
            if self.config.prefer_metal is None:
                pref = BackendKind.AUTO
            sess = LLMSession.open(
                self.config.model_path,
                v9rk_path=self._v9rk_path,
                max_seq_tokens=self.config.max_context_tokens,
                max_rehydrate_memo_entries=self.config.max_memo_entries,
                backend=pref,
            )
        self._cabi_llm = sess
        return sess

    @property
    def dual_hidden_call_count(self) -> int:
        if self._cabi_llm is None or self._cabi_llm.closed:
            return 0
        return self._cabi_llm.dual_hidden_call_count

    def capture_dual_hidden(self, text: str, *, target_layer: int = -1) -> DualHiddenTap:
        """Execute single-pass dual-stream hidden state tap `(e0, hm)` via `libchronos_infer`."""
        self._ensure_open("capture_dual_hidden")
        _check_no_nul(text, "text")
        return self._ensure_cabi_llm().capture_dual_hidden(text, target_layer=target_layer)

    def format_capsule_prompt(self, capsule: str | None, question: str) -> str:
        """Render the native model-family-dispatched capsule prompt (`Gemma-4` vs `Qwen3.5/3.8`)."""
        self._ensure_open("format_capsule_prompt")
        _check_no_nul(question, "question")
        return self._ensure_cabi_llm().format_capsule_prompt(capsule, question)

    def answer_with_capsule(
        self,
        capsule: str | None,
        question: str,
        *,
        max_new_tokens: int = 512,
        allow_memo_reuse: bool = True,
        on_token: Callable[[int, int, str], Any] | None = None,
    ) -> InferOutput:
        """Run capsule-conditioned decoding via `chronos_infer_session_answer_with_capsule`."""
        self._ensure_open("answer_with_capsule")
        _check_no_nul(question, "question")
        return self._ensure_cabi_llm().answer_with_capsule(
            capsule,
            question,
            max_new_tokens=max_new_tokens,
            allow_memo_reuse=allow_memo_reuse,
            on_token=on_token,
        )

    def encode(self, text: str) -> list[int]:
        self._ensure_open("encode")
        _check_no_nul(text, "text")
        return list(self._runtime.encode_text(text))

    def decode(self, token_ids: Sequence[int]) -> str:
        self._ensure_open("decode")
        ids = list(token_ids)
        if any(not _is_strict_int(t) or t < 0 for t in ids):
            raise ValueError("token_ids must contain non-negative integers")
        return str(self._runtime.decode_tokens(ids))

    def generate(
        self,
        prompt: str,
        *,
        max_new_tokens: int = 512,
        direct: bool = True,
        on_token: Callable[[int, int, str], Any] | None = None,
        cancel: Any = None,
        **routing: Any,
    ) -> InferResult:
        """Run bounded native text generation and return structured latency/throughput metrics."""
        self._ensure_open("generate")
        _check_no_nul(prompt, "prompt")
        if not prompt:
            raise ValueError("prompt must be non-empty")
        if not _is_strict_int(max_new_tokens) or not 1 <= max_new_tokens <= 2048:
            raise ValueError("max_new_tokens must be an integer in [1, 2048]")
        if type(direct) is not bool:
            raise ValueError("direct must be a boolean")

        t0 = time.perf_counter()
        ttft_ms: float | None = None

        def _wrapped_on_token(step: int, token_id: int, piece: str) -> Any:
            nonlocal ttft_ms
            if ttft_ms is None:
                ttft_ms = (time.perf_counter() - t0) * 1000.0
            if on_token is not None:
                return on_token(step, token_id, piece)
            return 0

        if direct:
            if routing:
                raise ValueError("routing kwargs are only supported when direct=False")
            raw = self._runtime.answer_direct(
                prompt,
                max_new_tokens=max_new_tokens,
                cancel=cancel,
                on_token=_wrapped_on_token,
            )
        else:
            raw = self._runtime.answer(
                prompt,
                max_new_tokens=max_new_tokens,
                cancel=cancel,
                on_token=_wrapped_on_token,
                **routing,
            )

        total_ms = (time.perf_counter() - t0) * 1000.0
        gen_tokens = int(raw.get("generated_tokens", 0))
        prefill_ms = float(raw.get("prefill_ms", 0.0))
        decode_ms = float(raw.get("decode_ms", 0.0))
        if ttft_ms is None and gen_tokens > 0 and prefill_ms > 0.0:
            ttft_ms = prefill_ms
        denom_ms = decode_ms if decode_ms > 0.0 else total_ms
        tps = (gen_tokens / (denom_ms / 1000.0)) if (gen_tokens > 0 and denom_ms > 0.0) else 0.0

        return InferResult(
            text=str(raw.get("answer", "")),
            generated_tokens=gen_tokens,
            finish_reason=str(raw.get("finish_reason", "")),
            prefill_ms=prefill_ms,
            decode_ms=decode_ms,
            total_ms=total_ms,
            ttft_ms=ttft_ms,
            tokens_per_second=tps,
            memo_hit=bool(raw.get("memo_hit", False)),
            raw=dict(raw),
        )

    def stream(
        self,
        prompt: str,
        *,
        max_new_tokens: int = 512,
        direct: bool = True,
        queue_capacity: int = 8,
        **routing: Any,
    ) -> Any:
        """Open a streaming token context manager backed by native token callbacks."""
        self._ensure_open("stream")
        _check_no_nul(prompt, "prompt")
        if not prompt:
            raise ValueError("prompt must be non-empty")
        if not _is_strict_int(max_new_tokens) or not 1 <= max_new_tokens <= 2048:
            raise ValueError("max_new_tokens must be an integer in [1, 2048]")
        if type(direct) is not bool:
            raise ValueError("direct must be a boolean")
        if direct:
            if routing:
                raise ValueError("routing kwargs are only supported when direct=False")
            return self._runtime.stream_answer_direct(
                prompt, max_new_tokens=max_new_tokens, queue_capacity=queue_capacity
            )
        return self._runtime.stream_answer(
            prompt, max_new_tokens=max_new_tokens, queue_capacity=queue_capacity, **routing
        )

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        tools: Sequence[dict[str, Any]] = (),
        cancel: Any = None,
        on_token: Callable[[int, int, str], Any] | None = None,
        **body: Any,
    ) -> dict[str, Any]:
        """Run chat completion (OpenVINO text chat profile)."""
        self._ensure_open("chat")
        return self._runtime.chat(list(messages), tools=list(tools), cancel=cancel, on_token=on_token, **body)

    def stream_chat(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        tools: Sequence[dict[str, Any]] = (),
        queue_capacity: int = 8,
        **body: Any,
    ) -> Any:
        """Stream chat completion tokens (OpenVINO text chat profile)."""
        self._ensure_open("stream_chat")
        return self._runtime.stream_chat(list(messages), tools=list(tools), queue_capacity=queue_capacity, **body)

    def generate_tokens(
        self,
        prompt_token_ids: Sequence[int],
        *,
        max_new_tokens: int = 16,
        include_activations: bool = False,
    ) -> dict[str, Any]:
        """Run low-level direct token-ID generation via the bound native hybrid session."""
        self._ensure_open("generate_tokens")
        ids = list(prompt_token_ids)
        if not ids or any(not _is_strict_int(t) or t < 0 for t in ids):
            raise ValueError("prompt_token_ids must be a non-empty sequence of non-negative integers")
        if not _is_strict_int(max_new_tokens) or not 1 <= max_new_tokens <= 64:
            raise ValueError("max_new_tokens must be an integer in [1, 64]")
        if type(include_activations) is not bool:
            raise ValueError("include_activations must be a boolean")
        return self._runtime.generate_direct_tokens(
            ids, max_new_tokens=max_new_tokens, include_activations=include_activations
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._cabi_llm is not None:
            try:
                self._cabi_llm.close()
            finally:
                self._cabi_llm = None
        if self._runtime is not None:
            self._runtime.close()

    def __enter__(self) -> InferSession:
        self._ensure_open("__enter__")
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


ChronosInferSession = InferSession
NativeLLMSession = LLMSession

__all__ = [
    "PHASE1_LOCKLESS_DEFAULT_MODEL_ID",
    "PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG",
    "PHASE1_DEFAULT_V9RK_FILENAME",
    "PHASE1_COLOCK_MODE",
    "DEFAULT_HF_MODEL_BASE_URL",
    "DEFAULT_MODELSCOPE_MODEL_BASE_URL",
    "DEFAULT_LOCAL_MODEL_STAGING_DIR",
    "SamplingParams",
    "InferConfig",
    "InferResult",
    "InferSession",
    "ChronosInferSession",
    "NativeLLMSession",
    "LLMSession",
    "VLMSession",
    "ASRSession",
    "TTSSession",
    "DualHiddenTap",
    "InferOutput",
    "VLMOutput",
    "ASROutput",
    "TTSOutput",
    "BackendKind",
    "HardwareFamily",
    "ColockMode",
    "ChronosInferCAbi",
    "ChronosInferError",
    "ChronosBrain",
    "BrainAnswer",
    "PretrainedModelRef",
    "resolve_infer_library",
    "resolve_native_library",
    "load_lockless_model_manifest",
    "load_model_catalog",
    "resolve_model_source",
    "from_pretrained",
]
