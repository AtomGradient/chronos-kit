# Copyright (c) 2026 AtomGradient
"""Thin Python wrappers for LLM, VLM, ASR, TTS, OpenVINO, and `capture_dual_hidden` over `libchronos_infer`."""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import json
import os
from pathlib import Path
import struct
import sys
from typing import Any, Callable, Sequence

from ._cabi import (
    CHRONOS_INFER_ABI_VERSION,
    CHRONOS_INFER_POLARITY_MAX_SLOTS,
    CHRONOS_INFER_POLARITY_MAX_SPANS,
    BackendKind,
    ChronosInferActionScoreV1C,
    ChronosInferArbiterCandidateV3C,
    ChronosInferArbiterDecisionV3C,
    ChronosInferArbiterTelemetryV3C,
    ChronosInferCAbi,
    ChronosInferConfigC,
    ChronosInferError,
    ChronosInferFastStateReceiptV3C,
    ChronosInferFastStateSpecV3C,
    ChronosInferOpenVinoConfigC,
    ChronosInferPolaritySlotV1C,
    ChronosInferPolarityTelemetryV1C,
    ChronosInferResultC,
    ChronosInferSamplingConfigC,
    ChronosInferSessionInfoC,
    ChronosInferSpanMetaV3C,
    ChronosInferV9spPriorConfigV1C,
    ColockMode,
    DualHiddenTapFlags,
    EdgeInferTokenStreamCallback,
    PolarityMode,
    TtsGuardFlags,
    V9AppleAsrConfigC,
    V9AppleTtsConfigC,
    V9AppleVlmConfigC,
    V9AsrCapabilitiesC,
    V9AsrHiddenTapInfoC,
    V9AsrOptionsC,
    V9AsrResultC,
    V9AudioChunkStreamCallback,
    V9OpenVinoAsrConfigC,
    V9OpenVinoTtsConfigC,
    V9OpenVinoVlmConfigC,
    V9TtsCapabilitiesC,
    V9TtsOptionsC,
    V9TtsResultC,
    V9VlmCapabilitiesC,
    V9VlmHiddenTapInfoC,
    V9VlmImageInputC,
    V9VlmOptionsC,
    V9VlmResultC,
    V9VlmVisionCacheStatsC,
    check_str,
    decode_cstr,
)


def _discover_openvino_tokenizer_ext(cabi: ChronosInferCAbi, model_dir: Path) -> Path | None:
    for env_key in ("CHRONOS_OPENVINO_TOKENIZER_EXT", "V9_OV_TOKENIZER_EXT", "OPENVINO_TOKENIZERS_PATH"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            cand = Path(raw).expanduser()
            if cand.is_file():
                return cand.resolve()
    ext_names = ("libopenvino_tokenizers.so", "openvino_tokenizers.dll", "libopenvino_tokenizers.dylib")
    search_dirs: list[Path] = [model_dir, cabi.library_path.parent]
    for ld_key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "PATH"):
        for entry in os.environ.get(ld_key, "").split(os.pathsep):
            if entry.strip():
                p = Path(entry.strip())
                if p.is_dir():
                    search_dirs.append(p)
    for sp in sys.path:
        if not sp:
            continue
        base = Path(sp)
        if (base / "openvino_tokenizers" / "lib").is_dir():
            search_dirs.append(base / "openvino_tokenizers" / "lib")
    for fixed_dir in (Path("/opt/openvino_runtime"), Path("/usr/local/lib")):
        if fixed_dir.is_dir():
            search_dirs.append(fixed_dir)
    for opt_ov in (
        Path("/opt/openvino/lib"),
        Path.home() / "Documents" / "mlx-community" / "edgestudio_openvino_env" / "lib",
    ):
        if opt_ov.is_dir():
            for tok_lib_dir in sorted(opt_ov.glob("python*/site-packages/openvino_tokenizers/lib")):
                if tok_lib_dir.is_dir():
                    search_dirs.append(tok_lib_dir)
    for d in search_dirs:
        for ename in ext_names:
            cand = d / ename
            if cand.is_file():
                return cand.resolve()
    return None


@dataclass(frozen=True)
class DualHiddenTap:
    """Single-pass `(e0, hm)` dual-stream hidden state tap from `libchronos_infer`."""

    e0: list[float] | None = None
    hm: list[float] | None = None
    hidden_size: int = 0
    token_count: int = 0
    call_count: int = 0
    is_sequence: bool = False
    token_nlls: list[float] | None = None
    token_id_hashes: list[int] | None = None
    e0_learn_buf: Any = None
    hm_learn_buf: Any = None
    learn_packed_ntok: int = 1
    retained_split_state: bool = False

    def __getattribute__(self, name: str) -> Any:
        if name in ("e0", "hm"):
            val = object.__getattribute__(self, name)
            if val is None:
                buf = object.__getattribute__(
                    self, "e0_learn_buf" if name == "e0" else "hm_learn_buf"
                )
                if buf is not None:
                    n = int(object.__getattribute__(self, "token_count")) * int(
                        object.__getattribute__(self, "hidden_size")
                    )
                    val = [float(buf[i]) for i in range(n)]
                    object.__setattr__(self, name, val)
                    return val
                return []
            return val
        if name == "token_nlls":
            val = object.__getattribute__(self, name)
            if val is None and (int(object.__getattribute__(self, "learn_packed_ntok")) & 0x04000000) != 0:
                buf = object.__getattribute__(self, "hm_learn_buf")
                if buf is not None:
                    n_tok = int(object.__getattribute__(self, "token_count"))
                    th = n_tok * int(object.__getattribute__(self, "hidden_size"))
                    val = [float(buf[th + i]) for i in range(n_tok)]
                    object.__setattr__(self, name, val)
                    return val
            return val
        if name == "token_id_hashes":
            val = object.__getattribute__(self, name)
            if val is None and (int(object.__getattribute__(self, "learn_packed_ntok")) & 0x08000000) != 0:
                buf = object.__getattribute__(self, "e0_learn_buf")
                if buf is not None:
                    n_tok = int(object.__getattribute__(self, "token_count"))
                    th_bytes = n_tok * int(object.__getattribute__(self, "hidden_size")) * ctypes.sizeof(ctypes.c_float)
                    val = list(struct.unpack_from(f"<{n_tok}Q", buf, th_bytes))
                    object.__setattr__(self, name, val)
                    return val
            return val
        return object.__getattribute__(self, name)


@dataclass(frozen=True)
class InferOutput:
    """Structured LLM generation output from `libchronos_infer`."""

    text: str
    prompt_tokens: int
    generated_tokens: int
    memo_hit: bool
    active_backend: int
    prefill_ms: float
    decode_ms: float
    total_ms: float
    decode_tokens_per_sec: float
    peak_rss_bytes: int
    finish_reason: str
    backend_name: str
    device_name: str


@dataclass(frozen=True)
class VLMOutput:
    """Structured VLM description output from `v9_vlm_describe`."""

    text: str
    input_width: int
    input_height: int
    resized_width: int
    resized_height: int
    num_patches: int
    unpruned_visual_tokens: int
    visual_tokens: int
    vision_cache_hit: bool
    prompt_tokens: int
    generated_tokens: int
    stop_token_id: int
    finish_reason: str
    elapsed_ms: float
    preprocess_ms: float
    vision_encode_ms: float
    prefill_ms: float
    decode_ms: float
    graph_infer_calls: int


@dataclass(frozen=True)
class ASROutput:
    """Structured ASR transcription output from `v9_asr_transcribe`."""

    text: str
    input_samples: int
    encoded_frames: int
    generated_tokens: int
    stop_token_id: int
    finish_reason: str
    detected_language: str
    elapsed_ms: float
    features_ms: float
    encode_ms: float
    decode_ms: float
    graph_infer_calls: int


@dataclass(frozen=True)
class TTSOutput:
    """Structured TTS synthesis output from `v9_tts_synthesize`."""

    pcm: list[float]
    sample_rate_hz: int
    required_samples: int
    codec_frames: int
    generated_code_tokens: int
    generated_talker_tokens: int
    audio_chunks: int
    stop_token_id: int
    finish_reason: str
    elapsed_ms: float
    first_audio_ms: float
    prefill_ms: float
    decoder_ms: float
    codec_ms: float
    graph_infer_calls: int


def strip_gemma4_thought_channels(text: str) -> str:
    """Strip Gemma 4 `<|channel>thought\\n...<channel|>` reasoning channel prefixes cleanly."""
    if "<|channel>" not in text:
        return text
    open_tag = "<|channel>"
    close_tag = "<channel|>"
    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        open_idx = text.find(open_tag, pos)
        if open_idx < 0:
            out.append(text[pos:])
            break
        out.append(text[pos:open_idx])
        close_idx = text.find(close_tag, open_idx + len(open_tag))
        if close_idx < 0:
            break
        pos = close_idx + len(close_tag)
        if not "".join(out):
            while pos < n and text[pos] in ("\n", "\r"):
                pos += 1
    return "".join(out)


def _parse_infer_result(text: str, res: ChronosInferResultC) -> InferOutput:
    clean_text = strip_gemma4_thought_channels(text) if text.startswith("<|channel>thought") else text
    return InferOutput(
        text=clean_text,
        prompt_tokens=int(res.prompt_tokens),
        generated_tokens=int(res.generated_tokens),
        memo_hit=bool(res.memo_hit),
        active_backend=int(res.active_backend),
        prefill_ms=float(res.prefill_ms),
        decode_ms=float(res.decode_ms),
        total_ms=float(res.total_ms),
        decode_tokens_per_sec=float(res.decode_tokens_per_sec),
        peak_rss_bytes=int(res.peak_rss_bytes),
        finish_reason=decode_cstr(res.finish_reason),
        backend_name=decode_cstr(res.backend_name),
        device_name=decode_cstr(res.device_name),
    )


def _make_token_cb(
    on_token: Callable[[int, int, str], Any] | None,
) -> tuple[Any, list[BaseException]]:
    cb_err: list[BaseException] = []
    if on_token is None:
        return None, cb_err

    def _trampoline(step: int, tok_id: int, piece: bytes | None, _ctx: Any) -> int:
        try:
            piece_str = piece.decode("utf-8", errors="replace") if piece else ""
            ret = on_token(int(step), int(tok_id), piece_str)
            return int(ret) if isinstance(ret, int) else 0
        except BaseException as exc:  # pragma: no cover
            cb_err.append(exc)
            return 1

    return EdgeInferTokenStreamCallback(_trampoline), cb_err


def _parse_polarity_telemetry(tel: ChronosInferPolarityTelemetryV1C) -> dict[str, Any]:
    return {
        "total_port_invocations": int(tel.total_port_invocations),
        "total_active_head_hits": int(tel.total_active_head_hits),
        "last_prefill_port_calls": int(tel.last_prefill_port_calls),
        "last_packed_span_entries": int(tel.last_packed_span_entries),
        "last_speech_act_accepted": int(tel.last_speech_act_accepted),
        "last_speech_act_rejected": int(tel.last_speech_act_rejected),
        "last_active_gate_tokens": int(tel.last_active_gate_tokens),
        "last_relational_anchor_bytes": int(tel.last_relational_anchor_bytes),
        "last_max_attn_minus_sink": float(tel.last_max_attn_minus_sink),
        "active_backend": int(tel.active_backend),
        "v9pp_sha256": decode_cstr(tel.v9pp_sha256),
    }


def _pack_polarity_slots_c(
    slots: Sequence[dict[str, Any]] | None,
) -> tuple[Any, int, list[bytes]]:
    keepalive_bytes: list[bytes] = []
    if not slots:
        return None, 0, keepalive_bytes
    if len(slots) > CHRONOS_INFER_POLARITY_MAX_SLOTS:
        raise ValueError(
            f"Too many polarity slots: {len(slots)} > {CHRONOS_INFER_POLARITY_MAX_SLOTS}"
        )
    cnt = len(slots)
    arr = (ChronosInferPolaritySlotV1C * cnt)()
    for i, sl in enumerate(slots):
        st = arr[i]
        st.struct_size = ctypes.sizeof(ChronosInferPolaritySlotV1C)
        st.contract_version = CHRONOS_INFER_ABI_VERSION
        st.polarity = int(sl.get("polarity", 0))
        st.delta_t_bucket = int(sl.get("delta_t_bucket", 0))
        st.role = int(sl.get("role", 0))

        raw_txt = sl.get("slot_text", sl.get("plaintext"))
        if raw_txt is not None and str(raw_txt):
            tb = check_str(str(raw_txt), "slot_text")
            keepalive_bytes.append(tb)
            st.slot_text_optional_utf8 = tb
        else:
            st.slot_text_optional_utf8 = None

        raw_rigid = sl.get("rigid_binding", sl.get("rigid_utf8"))
        if raw_rigid is not None and str(raw_rigid):
            rb = check_str(str(raw_rigid), "rigid_binding")
            keepalive_bytes.append(rb)
            st.rigid_binding_optional_utf8 = rb
        else:
            st.rigid_binding_optional_utf8 = None

        z_sum = sl.get("z_summary256")
        z_sp = sl.get("z_spans256")
        if z_sum is not None and z_sp is not None:
            z_sum_flat = [float(x) for x in (z_sum.reshape(-1) if hasattr(z_sum, "reshape") else z_sum)]
            if len(z_sum_flat) != 256:
                raise ValueError(f"Expected z_summary256 length 256, got {len(z_sum_flat)}")
            for d in range(256):
                st.z_summary256[d] = z_sum_flat[d]

            z_sp_flat = [float(x) for x in (z_sp.reshape(-1) if hasattr(z_sp, "reshape") else z_sp)]
            if len(z_sp_flat) == 0 or (len(z_sp_flat) % 256) != 0:
                raise ValueError(f"Expected z_spans256 multiple of 256, got {len(z_sp_flat)}")
            k_spans = min(CHRONOS_INFER_POLARITY_MAX_SPANS, int(sl.get("span_count", len(z_sp_flat) // 256)))
            if k_spans <= 0 or len(z_sp_flat) < k_spans * 256:
                raise ValueError(f"Invalid span_count={k_spans} for z_spans256 len={len(z_sp_flat)}")
            st.span_count = k_spans
            for idx in range(k_spans * 256):
                st.z_spans256[idx] = z_sp_flat[idx]
        else:
            st.span_count = int(sl.get("span_count", 0))
    return arr, cnt, keepalive_bytes


class LLMSession:
    """Standalone `libchronos_infer` LLM session (Apple Metal / CPU SIMD / Intel OpenVINO)."""

    def __init__(
        self,
        cabi: ChronosInferCAbi,
        handle: ctypes.c_void_p,
        *,
        v9rk_path: str | None = None,
    ) -> None:
        self._cabi = cabi
        self._handle: ctypes.c_void_p | None = handle
        self._closed = False
        self._v9rk_path: str | None = v9rk_path
        self._v9pp_path: str | None = None
        self._thinking_mode = 0

    @classmethod
    def open(
        cls,
        model_path: str | Path,
        *,
        v9rk_path: str | Path | None = None,
        v9pp_path: str | Path | None = None,
        max_seq_tokens: int = 2048,
        max_rehydrate_memo_entries: int = 2,
        backend: int | str = BackendKind.AUTO,
        colock_mode: int = ColockMode.COMPAT,
        disable_thinking: bool | None = None,
        library: str | Path | None = None,
    ) -> LLMSession:
        """Open a Metal / CPU SIMD LLM session via `chronos_infer_session_create`."""
        cabi = ChronosInferCAbi(library)
        cfg = ChronosInferConfigC()
        cabi.check(
            "chronos_infer_config_init_default",
            cabi.cdll.chronos_infer_config_init_default(ctypes.byref(cfg)),
        )
        backend_map = {
            "auto": BackendKind.AUTO,
            "metal": BackendKind.APPLE_METAL,
            "apple_metal": BackendKind.APPLE_METAL,
            "cpu": BackendKind.CPU_SIMD,
            "cpu_simd": BackendKind.CPU_SIMD,
            "openvino": BackendKind.OPENVINO,
            "cuda": BackendKind.CUDA,
            "vulkan": BackendKind.VULKAN,
        }
        if isinstance(backend, str):
            b_key = backend.strip().lower()
            if b_key not in backend_map:
                raise ValueError(f"Unsupported backend: {backend!r}")
            backend_int = backend_map[b_key]
        else:
            backend_int = int(backend)

        model_b = check_str(str(Path(model_path).expanduser()), "model_path")
        v9rk_str = str(Path(v9rk_path).expanduser().resolve()) if v9rk_path is not None else None
        v9rk_b = check_str(v9rk_str, "v9rk_path") if v9rk_str is not None else None

        cfg.model_path_utf8 = model_b
        cfg.v9rk_path_optional_utf8 = v9rk_b
        cfg.max_seq_tokens = int(max_seq_tokens)
        cfg.max_rehydrate_memo_entries = int(max_rehydrate_memo_entries)
        cfg.backend_preference = backend_int
        cfg.colock_enforcement_mode = int(colock_mode)

        sess = ctypes.c_void_p()
        rc = cabi.cdll.chronos_infer_session_create(ctypes.byref(cfg), ctypes.byref(sess))
        if rc != 0 or not sess.value:
            cabi.check("chronos_infer_session_create", rc if rc != 0 else -2)
        inst = cls(cabi, sess, v9rk_path=v9rk_str)
        inst.configure_sampling(disable_thinking=disable_thinking)
        if v9pp_path is not None:
            try:
                inst.attach_v9pp(v9pp_path)
            except BaseException:
                inst.close()
                raise
        return inst

    @classmethod
    def open_openvino(
        cls,
        model_dir: str | Path,
        *,
        device: str = "CPU",
        tokenizer_extension: str | Path | None = None,
        compiled_cache_dir: str | Path | None = None,
        v9rk_path: str | Path | None = None,
        max_context_tokens: int = 2048,
        prefill_chunk_tokens: int = 512,
        max_memo_entries: int = 2,
        max_memo_bytes: int = 192 * 1024 * 1024,
        colock_mode: int = ColockMode.COMPAT,
        disable_thinking: bool | None = None,
        library: str | Path | None = None,
    ) -> LLMSession:
        """Open an Intel OpenVINO LLM session via `chronos_infer_session_create_openvino`."""
        cabi = ChronosInferCAbi(library)
        cfg = ChronosInferOpenVinoConfigC()
        cabi.check(
            "chronos_infer_openvino_config_init_default",
            cabi.cdll.chronos_infer_openvino_config_init_default(ctypes.byref(cfg)),
        )
        mdir_p = Path(model_dir).expanduser()
        mdir_b = check_str(str(mdir_p), "model_dir")
        dev_b = check_str(device, "device")
        resolved_tok = Path(tokenizer_extension).expanduser() if tokenizer_extension else _discover_openvino_tokenizer_ext(cabi, mdir_p)
        tok_b = (
            check_str(str(resolved_tok), "tokenizer_extension")
            if resolved_tok is not None
            else None
        )
        cache_b = (
            check_str(str(Path(compiled_cache_dir).expanduser()), "compiled_cache_dir")
            if compiled_cache_dir
            else None
        )
        v9rk_str = str(Path(v9rk_path).expanduser().resolve()) if v9rk_path is not None else None
        v9rk_b = check_str(v9rk_str, "v9rk_path") if v9rk_str is not None else None

        cfg.model_dir_utf8 = mdir_b
        cfg.device_utf8 = dev_b
        cfg.tokenizer_extension_optional_utf8 = tok_b
        cfg.compiled_cache_dir_optional_utf8 = cache_b
        cfg.v9rk_path_optional_utf8 = v9rk_b
        cfg.max_context_tokens = int(max_context_tokens)
        cfg.prefill_chunk_tokens = int(prefill_chunk_tokens)
        cfg.max_memo_entries = int(max_memo_entries)
        cfg.colock_enforcement_mode = int(colock_mode)
        cfg.max_memo_bytes = int(max_memo_bytes)

        sess = ctypes.c_void_p()
        rc = cabi.cdll.chronos_infer_session_create_openvino(ctypes.byref(cfg), ctypes.byref(sess))
        if rc != 0 or not sess.value:
            cabi.check("chronos_infer_session_create_openvino", rc if rc != 0 else -2)
        inst = cls(cabi, sess, v9rk_path=v9rk_str)
        inst.configure_sampling(disable_thinking=disable_thinking)
        if v9pp_path is not None:
            try:
                inst.attach_v9pp(v9pp_path)
            except BaseException:
                inst.close()
                raise
        return inst

    @classmethod
    def from_pretrained(
        cls,
        model_id_or_slug: str = "Qwen3.5-Chronos-0.8B-4bit",
        *,
        staging_dir: str | Path | None = None,
        cache_dir: str | Path | None = None,
        allow_network: bool = False,
        verify_sha256: bool = True,
        prefer_format: str = "auto",
        backend: int | str = BackendKind.AUTO,
        **kwargs: Any,
    ) -> LLMSession:
        from chronos_learn import from_pretrained as _from_pretrained

        ref = _from_pretrained(
            model_id_or_slug,
            staging_dir=staging_dir,
            cache_dir=cache_dir,
            allow_network=allow_network,
            verify_sha256=verify_sha256,
            prefer_format=prefer_format,
        )
        b_norm = backend.strip().lower() if isinstance(backend, str) else int(backend)
        default_pp = None if b_norm in (int(BackendKind.OPENVINO), "openvino") else getattr(ref, "v9pp_path", None)
        return cls.open(
            ref.model_dir,
            v9rk_path=kwargs.pop("v9rk_path", ref.v9rk_path),
            v9pp_path=kwargs.pop("v9pp_path", default_pp),
            backend=backend,
            **kwargs,
        )

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def v9rk_path(self) -> str | None:
        return self._v9rk_path

    @property
    def v9pp_path(self) -> str | None:
        return self._v9pp_path

    @property
    def v9pp_attached(self) -> bool:
        return self._v9pp_path is not None

    @property
    def handle(self) -> ctypes.c_void_p:
        if self._closed or self._handle is None:
            raise ChronosInferError("handle", -2, "LLMSession is closed")
        return self._handle

    def info(self) -> dict[str, Any]:
        st = ChronosInferSessionInfoC()
        st.struct_size = ctypes.sizeof(st)
        st.contract_version = CHRONOS_INFER_ABI_VERSION
        self._cabi.check(
            "chronos_infer_session_get_info",
            self._cabi.cdll.chronos_infer_session_get_info(self.handle, ctypes.byref(st)),
        )
        return {
            "hardware_family": int(st.hardware_family),
            "active_backend": int(st.active_backend),
            "colock_enforcement_mode": int(st.colock_enforcement_mode),
            "model_family": int(st.model_family),
            "hidden_size": int(st.hidden_size),
            "num_layers": int(st.num_layers),
            "vocab_size": int(st.vocab_size),
            "max_seq_tokens": int(st.max_seq_tokens),
            "has_v9rk_bridge": bool(st.has_v9rk_bridge),
            "gpu_backend_active": bool(st.gpu_backend_active),
            "v9rk_bytes": int(st.v9rk_bytes),
            "peak_rss_bytes": int(st.peak_rss_bytes),
            "backend_name": decode_cstr(st.backend_name),
            "device_name": decode_cstr(st.device_name),
            "model_fingerprint_sha256": decode_cstr(st.model_fingerprint_sha256),
        }

    def session_info(self) -> dict[str, Any]:
        """Return full session telemetry (`hardware_family`, `active_backend`, `gpu_backend_active`, `backend_name`, `device_name`, ...)."""
        return self.info()

    def attach_v9rk(self, v9rk_path: str | Path) -> tuple[int, int]:
        p = Path(v9rk_path).expanduser().resolve()
        d_em = ctypes.c_int32(0)
        d_model = ctypes.c_int32(0)
        rc = self._cabi.cdll.chronos_infer_session_attach_v9rk(
            self.handle,
            check_str(str(p), "v9rk_path"),
            ctypes.byref(d_em),
            ctypes.byref(d_model),
        )
        self._cabi.check("chronos_infer_session_attach_v9rk", rc)
        self._v9rk_path = str(p)
        return int(d_em.value), int(d_model.value)

    def configure_sampling(
        self,
        *,
        temperature: float = 0.0,
        top_p: float = 1.0,
        top_k: int = 0,
        repeat_penalty: float = 1.0,
        seed: int | None = None,
        disable_thinking: bool | None = None,
    ) -> None:
        """Set sampling options and optionally override the Qwen thinking turn.

        None retains this session's policy, initially the backend and environment
        defaults. True closes the thinking turn and False explicitly enables it.
        Raw prompts passed to generate() remain unchanged.
        """
        sc = ChronosInferSamplingConfigC()
        self._cabi.check(
            "chronos_infer_sampling_init_default",
            self._cabi.cdll.chronos_infer_sampling_init_default(ctypes.byref(sc)),
        )
        sc.disable_thinking = self._thinking_mode if disable_thinking is None else (1 if disable_thinking else -1)
        sc.temperature = float(temperature)
        sc.top_p = float(top_p)
        sc.top_k = int(top_k)
        sc.repeat_penalty = float(repeat_penalty)
        if seed is not None:
            sc.has_seed = 1
            sc.seed = int(seed)
        else:
            sc.has_seed = 0
            sc.seed = 0
        self._cabi.check(
            "chronos_infer_session_configure_sampling",
            self._cabi.cdll.chronos_infer_session_configure_sampling(
                self.handle, ctypes.byref(sc)
            ),
        )
        self._thinking_mode = sc.disable_thinking

    def reset(self, *, clear_memo: bool = False) -> None:
        self._cabi.check(
            "chronos_infer_session_reset",
            self._cabi.cdll.chronos_infer_session_reset(self.handle, 1 if clear_memo else 0),
        )

    def request_cancel(self) -> None:
        self._cabi.cdll.chronos_infer_session_request_cancel(self.handle)

    def format_capsule_prompt(
        self,
        capsule: str | None,
        question: str,
        *,
        prompt_cap: int = 65536,
    ) -> str:
        """Render the model-family-dispatched chat/capsule prompt (`Gemma-4` vs `Qwen3.5/3.8`)."""
        cap_b = check_str(capsule, "capsule", allow_empty=True) if capsule is not None else None
        q_b = check_str(question, "question")
        buf = ctypes.create_string_buffer(max(512, int(prompt_cap)))
        rc = self._cabi.cdll.chronos_infer_session_format_capsule_prompt(
            self.handle, cap_b, q_b, buf, len(buf)
        )
        if rc < 0:
            self._cabi.check("chronos_infer_session_format_capsule_prompt", rc)
        return buf.value.decode("utf-8", errors="replace")

    def generate(
        self,
        prompt: str,
        *,
        max_new_tokens: int = 512,
        on_token: Callable[[int, int, str], Any] | None = None,
        output_cap: int = 65536,
    ) -> InferOutput:
        p_b = check_str(prompt, "prompt")
        cb, cb_err = _make_token_cb(on_token)
        out_buf = ctypes.create_string_buffer(max(512, int(output_cap)))
        res = ChronosInferResultC()
        res.struct_size = ctypes.sizeof(res)
        res.contract_version = CHRONOS_INFER_ABI_VERSION
        rc = self._cabi.cdll.chronos_infer_session_generate(
            self.handle,
            p_b,
            int(max_new_tokens),
            cb,
            None,
            out_buf,
            len(out_buf),
            ctypes.byref(res),
        )
        if cb_err:
            raise cb_err[0]
        self._cabi.check("chronos_infer_session_generate", rc)
        return _parse_infer_result(out_buf.value.decode("utf-8", errors="replace"), res)

    def answer_with_capsule(
        self,
        capsule: str | None,
        question: str,
        *,
        max_new_tokens: int = 512,
        allow_memo_reuse: bool = True,
        on_token: Callable[[int, int, str], Any] | None = None,
        answer_cap: int = 65536,
    ) -> InferOutput:
        """Answer `question` conditioned on `capsule` using native model-family template dispatch."""
        cap_b = check_str(capsule, "capsule", allow_empty=True) if capsule is not None else None
        q_b = check_str(question, "question")
        cb, cb_err = _make_token_cb(on_token)
        out_buf = ctypes.create_string_buffer(max(512, int(answer_cap)))
        res = ChronosInferResultC()
        res.struct_size = ctypes.sizeof(res)
        res.contract_version = CHRONOS_INFER_ABI_VERSION
        rc = self._cabi.cdll.chronos_infer_session_answer_with_capsule(
            self.handle,
            cap_b,
            q_b,
            int(max_new_tokens),
            1 if allow_memo_reuse else 0,
            cb,
            None,
            out_buf,
            len(out_buf),
            ctypes.byref(res),
        )
        if cb_err:
            raise cb_err[0]
        self._cabi.check("chronos_infer_session_answer_with_capsule", rc)
        return _parse_infer_result(out_buf.value.decode("utf-8", errors="replace"), res)

    @property
    def dual_hidden_call_count(self) -> int:
        return int(
            self._cabi.cdll.chronos_infer_session_get_dual_hidden_call_count(self.handle)
        )

    def capture_dual_hidden(
        self,
        text: str,
        *,
        target_layer: int = -1,
    ) -> DualHiddenTap:
        """Execute single-pass stateless dual-stream hidden tap `(e0, hm)`."""
        hidden_size = int(self.info()["hidden_size"])
        if hidden_size <= 0:
            raise ChronosInferError(
                "chronos_infer_session_capture_dual_hidden_f32",
                -22,
                f"Invalid session hidden_size={hidden_size}",
            )
        e0_buf = (ctypes.c_float * hidden_size)()
        hm_buf = (ctypes.c_float * hidden_size)()
        tok_cnt = ctypes.c_int32(0)
        rc = self._cabi.cdll.chronos_infer_session_capture_dual_hidden_f32(
            self.handle,
            check_str(text, "text"),
            int(target_layer),
            e0_buf,
            hm_buf,
            hidden_size,
            ctypes.byref(tok_cnt),
        )
        if rc < 0:
            self._cabi.check("chronos_infer_session_capture_dual_hidden_f32", rc)
        dim = int(rc)
        return DualHiddenTap(
            e0=[float(e0_buf[i]) for i in range(dim)],
            hm=[float(hm_buf[i]) for i in range(dim)],
            hidden_size=dim,
            token_count=int(tok_cnt.value),
            call_count=self.dual_hidden_call_count,
        )

    def capture_dual_hidden_sequence(
        self,
        text: str,
        *,
        target_layer: int = -1,
        include_nll: bool = True,
        include_hashes: bool = True,
        include_byte_spans: bool = False,
        retain_state: bool = False,
        split_question: bool = False,
        max_seq_tokens: int = 512,
    ) -> DualHiddenTap:
        """Execute `[T x H]` sequence dual-hidden tap with causal NLL, token hashes, optional UTF-8 byte spans, and optional Split-Prefill state retention."""
        hidden_size = int(self.info()["hidden_size"])
        if hidden_size <= 0:
            raise ChronosInferError(
                "chronos_infer_session_capture_dual_hidden_f32",
                -22,
                f"Invalid session hidden_size={hidden_size}",
            )
        layer_bits = (
            DualHiddenTapFlags.DEFAULT_LAYER
            if int(target_layer) < 0
            else (int(target_layer) & DualHiddenTapFlags.LAYER_MASK)
        )
        flags = layer_bits | DualHiddenTapFlags.SEQ
        if retain_state:
            flags |= DualHiddenTapFlags.RETAIN_STATE
        if include_nll:
            flags |= DualHiddenTapFlags.NLL
        if include_hashes:
            flags |= DualHiddenTapFlags.HASH
        if split_question:
            flags |= DualHiddenTapFlags.SPLIT_QUESTION
        if include_byte_spans:
            flags |= DualHiddenTapFlags.BYTESPAN

        cap_tok = max(8, min(513, int(max_seq_tokens) + 1))
        hidden_cap = (
            cap_tok * hidden_size
            + (cap_tok if include_nll else 0)
            + (2 * cap_tok if include_hashes else 0)
            + (cap_tok if include_byte_spans else 0)
        )
        hm_cap = cap_tok * hidden_size + (cap_tok if include_nll else 0)
        e0_buf = (ctypes.c_float * hidden_cap)()
        hm_buf = (ctypes.c_float * hm_cap)()
        tok_cnt = ctypes.c_int32(0)
        rc = self._cabi.cdll.chronos_infer_session_capture_dual_hidden_f32(
            self.handle,
            check_str(text, "text"),
            int(flags),
            e0_buf,
            hm_buf,
            int(hidden_cap),
            ctypes.byref(tok_cnt),
        )
        if rc < 0:
            self._cabi.check("chronos_infer_session_capture_dual_hidden_f32", rc)
        dim = int(rc)
        n_tok = max(1, int(tok_cnt.value))
        th_floats = n_tok * dim
        th_bytes = th_floats * ctypes.sizeof(ctypes.c_float)

        trailer_float_off = th_floats
        if include_nll:
            nll_src_addr = ctypes.addressof(e0_buf) + trailer_float_off * ctypes.sizeof(ctypes.c_float)
            ctypes.memmove(
                ctypes.addressof(hm_buf) + th_bytes,
                nll_src_addr,
                n_tok * ctypes.sizeof(ctypes.c_float),
            )
            trailer_float_off += n_tok

        e0_trailer_floats = (2 * n_tok if include_hashes else 0) + (
            n_tok if include_byte_spans else 0
        )
        if e0_trailer_floats > 0 and trailer_float_off != th_floats:
            tr_src_addr = ctypes.addressof(e0_buf) + trailer_float_off * ctypes.sizeof(ctypes.c_float)
            ctypes.memmove(
                ctypes.addressof(e0_buf) + th_bytes,
                tr_src_addr,
                e0_trailer_floats * ctypes.sizeof(ctypes.c_float),
            )

        learn_packed_ntok = (
            int(n_tok)
            | (0x04000000 if include_nll else 0)
            | (0x08000000 if include_hashes else 0)
            | (0x10000000 if include_byte_spans else 0)
        )
        # Zero-copy exact-length ctypes views sharing e0_buf / hm_buf memory in-place
        e0_learn_len = th_floats + e0_trailer_floats
        hm_learn_len = th_floats + (n_tok if include_nll else 0)
        e0_view = (ctypes.c_float * e0_learn_len).from_buffer(e0_buf)
        hm_view = (ctypes.c_float * hm_learn_len).from_buffer(hm_buf)
        e0_view._keepalive_buf = e0_buf  # type: ignore[attr-defined]
        hm_view._keepalive_buf = hm_buf  # type: ignore[attr-defined]
        return DualHiddenTap(
            e0=None,
            hm=None,
            hidden_size=dim,
            token_count=n_tok,
            call_count=self.dual_hidden_call_count,
            is_sequence=True,
            token_nlls=None,
            token_id_hashes=None,
            e0_learn_buf=e0_view,
            hm_learn_buf=hm_view,
            learn_packed_ntok=learn_packed_ntok,
            retained_split_state=bool(retain_state),
        )

    def encode(self, text: str, *, max_tokens: int = 4096) -> list[int]:
        buf = (ctypes.c_int32 * max(16, int(max_tokens)))()
        rc = self._cabi.cdll.chronos_infer_encode_text(
            self.handle, check_str(text, "text"), buf, len(buf)
        )
        if rc < 0:
            self._cabi.check("chronos_infer_encode_text", rc)
        return [int(buf[i]) for i in range(rc)]

    def decode(self, token_ids: Sequence[int], *, max_bytes: int = 65536) -> str:
        arr = (ctypes.c_int32 * len(token_ids))(*[int(t) for t in token_ids])
        buf = ctypes.create_string_buffer(max(64, int(max_bytes)))
        rc = self._cabi.cdll.chronos_infer_decode_tokens(
            self.handle, arr, len(arr), buf, len(buf)
        )
        if rc < 0:
            self._cabi.check("chronos_infer_decode_tokens", rc)
        return buf.value.decode("utf-8", errors="replace")

    def eval_latent_arbiter(
        self,
        candidates: Sequence[dict[str, Any]],
        new_span_meta: Sequence[dict[str, int]],
        new_spans_z128: Sequence[float],
    ) -> dict[str, Any]:
        """Run single-pass zero-autoregressive-decode (`generated_tokens == 0`) Tier-2 Soft-Latent Prefix adjudication."""
        m_cnt = len(candidates)
        nk = len(new_span_meta)
        if m_cnt < 1 or m_cnt > 3 or nk < 1 or nk > 12:
            raise ValueError(f"Invalid candidate_count={m_cnt} or new_span_count={nk}")
        cand_arr = (ChronosInferArbiterCandidateV3C * m_cnt)()
        for i, c in enumerate(candidates):
            oid_b = check_str(str(c.get("origin_event_id", f"cand_{i}")), "origin_event_id")
            cand_arr[i].origin_event_id = oid_b[:64]
            km = max(1, min(int(c.get("active_span_count", 1)), 12))
            cand_arr[i].active_span_count = km
            cand_arr[i].active_subspan_mask = int(c.get("active_subspan_mask", (1 << km) - 1)) & 0xFFFF
            cand_arr[i].original_span_count = int(c.get("original_span_count", km)) & 0xFFFF
            cand_arr[i].source_kind = int(c.get("source_kind", 0))
            cand_arr[i].epistemic_precision = float(c.get("epistemic_precision", 1.0))
            cand_arr[i].h_epistemic_tier1 = float(c.get("h_epistemic_tier1", 0.5))
            cand_arr[i].delta_valid_ms = int(c.get("delta_valid_ms", 0))
            metas = list(c.get("span_meta", []))
            for j in range(km):
                mj = metas[j] if j < len(metas) else {}
                cand_arr[i].span_meta[j].role_op_proto = int(mj.get("role_op_proto", 0)) & 0xFF
                cand_arr[i].span_meta[j].parent_span_idx = int(mj.get("parent_span_idx", 0xFF)) & 0xFF
                cand_arr[i].span_meta[j].salience_q8 = int(mj.get("salience_q8", 128)) & 0xFF
                cand_arr[i].span_meta[j].span_flags = int(mj.get("span_flags", 0)) & 0xFF
                cand_arr[i].span_meta[j].byte_or_box_start = int(mj.get("byte_or_box_start", 0)) & 0xFFFF
                cand_arr[i].span_meta[j].byte_or_box_end = int(mj.get("byte_or_box_end", 0)) & 0xFFFF
            sp = list(c.get("spans_z128", []))
            for idx in range(min(len(sp), km * 256)):
                cand_arr[i].spans_z128[idx] = float(sp[idx])

        n_meta_arr = (ChronosInferSpanMetaV3C * nk)()
        for j, mj in enumerate(new_span_meta):
            n_meta_arr[j].role_op_proto = int(mj.get("role_op_proto", 0)) & 0xFF
            n_meta_arr[j].parent_span_idx = int(mj.get("parent_span_idx", 0xFF)) & 0xFF
            n_meta_arr[j].salience_q8 = int(mj.get("salience_q8", 128)) & 0xFF
            n_meta_arr[j].span_flags = int(mj.get("span_flags", 0)) & 0xFF
            n_meta_arr[j].byte_or_box_start = int(mj.get("byte_or_box_start", 0)) & 0xFFFF
            n_meta_arr[j].byte_or_box_end = int(mj.get("byte_or_box_end", 0)) & 0xFFFF
        n_sp_arr = (ctypes.c_float * (nk * 256))(*[float(x) for x in new_spans_z128[: nk * 256]])
        dec_arr = (ChronosInferArbiterDecisionV3C * m_cnt)()
        tel = ChronosInferArbiterTelemetryV3C()
        tel.struct_size = ctypes.sizeof(tel)
        tel.contract_version = CHRONOS_INFER_ABI_VERSION

        rc = self._cabi.cdll.chronos_infer_session_eval_latent_arbiter_f32(
            self.handle,
            int(m_cnt),
            cand_arr,
            int(nk),
            n_meta_arr,
            n_sp_arr,
            dec_arr,
            ctypes.byref(tel),
        )
        self._cabi.check("chronos_infer_session_eval_latent_arbiter_f32", rc)
        decs: list[dict[str, Any]] = []
        for i in range(m_cnt):
            d = dec_arr[i]
            decs.append(
                {
                    "arbiter_class": int(d.arbiter_class),
                    "src_mask": int(d.src_mask),
                    "dst_mask": int(d.dst_mask),
                    "calibrated_confidence": float(d.calibrated_confidence),
                    "generated_tokens": int(d.generated_tokens),
                    "arbiter_model_fp64": int(d.arbiter_model_fp64),
                    "class_probs": [float(d.class_probs[k]) for k in range(5)],
                }
            )
        return {
            "decisions": decs,
            "telemetry": {
                "candidate_count": int(tel.candidate_count),
                "soft_prefix_tokens": int(tel.soft_prefix_tokens),
                "generated_tokens": int(tel.generated_tokens),
                "active_backend": int(tel.active_backend),
                "elapsed_ms": float(tel.elapsed_ms),
            },
        }

    def eval_soft_prefix_arbiter(
        self,
        old_text: str,
        new_text: str,
        *,
        candidate: dict[str, Any] | None = None,
        new_span_meta: Sequence[dict[str, int]] | None = None,
        new_spans_z128: Sequence[float] | None = None,
    ) -> dict[str, Any]:
        """Run single-pass zero-decode (`generated_tokens == 0`, no `lm_head`) Tier-2 Continuous Soft-Prefix adjudication."""
        if not hasattr(self._cabi.cdll, "chronos_infer_session_eval_soft_prefix_arbiter_f32"):
            raise ChronosInferError("chronos_infer_session_eval_soft_prefix_arbiter_f32", -95, "Symbol not present in library")
        cand_ptr = None
        if candidate is not None:
            cand_c = ChronosInferArbiterCandidateV3C()
            oid_b = check_str(str(candidate.get("origin_event_id", "cand_0")), "origin_event_id")
            cand_c.origin_event_id = oid_b[:64]
            km = max(1, min(int(candidate.get("active_span_count", 1)), 12))
            cand_c.active_span_count = km
            cand_c.active_subspan_mask = int(candidate.get("active_subspan_mask", (1 << km) - 1)) & 0xFFFF
            cand_c.original_span_count = int(candidate.get("original_span_count", km)) & 0xFFFF
            cand_c.source_kind = int(candidate.get("source_kind", 0))
            cand_c.epistemic_precision = float(candidate.get("epistemic_precision", 1.0))
            cand_c.h_epistemic_tier1 = float(candidate.get("h_epistemic_tier1", 0.5))
            cand_c.delta_valid_ms = int(candidate.get("delta_valid_ms", 0))
            metas = list(candidate.get("span_meta", []))
            for j in range(km):
                mj = metas[j] if j < len(metas) else {}
                cand_c.span_meta[j].role_op_proto = int(mj.get("role_op_proto", 0)) & 0xFF
                cand_c.span_meta[j].parent_span_idx = int(mj.get("parent_span_idx", 0xFF)) & 0xFF
                cand_c.span_meta[j].salience_q8 = int(mj.get("salience_q8", 128)) & 0xFF
                cand_c.span_meta[j].span_flags = int(mj.get("span_flags", 0)) & 0xFF
                cand_c.span_meta[j].byte_or_box_start = int(mj.get("byte_or_box_start", 0)) & 0xFFFF
                cand_c.span_meta[j].byte_or_box_end = int(mj.get("byte_or_box_end", 0)) & 0xFFFF
            sp = list(candidate.get("spans_z128", []))
            for idx in range(min(len(sp), km * 256)):
                cand_c.spans_z128[idx] = float(sp[idx])
            cand_ptr = ctypes.byref(cand_c)

        nk = 0
        n_meta_arr = None
        n_sp_arr = None
        if new_span_meta and new_spans_z128:
            nk = min(len(new_span_meta), 12)
            n_meta_arr = (ChronosInferSpanMetaV3C * nk)()
            for j, mj in enumerate(new_span_meta[:nk]):
                n_meta_arr[j].role_op_proto = int(mj.get("role_op_proto", 0)) & 0xFF
                n_meta_arr[j].parent_span_idx = int(mj.get("parent_span_idx", 0xFF)) & 0xFF
                n_meta_arr[j].salience_q8 = int(mj.get("salience_q8", 128)) & 0xFF
                n_meta_arr[j].span_flags = int(mj.get("span_flags", 0)) & 0xFF
                n_meta_arr[j].byte_or_box_start = int(mj.get("byte_or_box_start", 0)) & 0xFFFF
                n_meta_arr[j].byte_or_box_end = int(mj.get("byte_or_box_end", 0)) & 0xFFFF
            n_sp_arr = (ctypes.c_float * (nk * 256))(*[float(x) for x in new_spans_z128[: nk * 256]])

        dec = ChronosInferArbiterDecisionV3C()
        tel = ChronosInferArbiterTelemetryV3C()
        tel.struct_size = ctypes.sizeof(tel)
        tel.contract_version = CHRONOS_INFER_ABI_VERSION
        rc = self._cabi.cdll.chronos_infer_session_eval_soft_prefix_arbiter_f32(
            self.handle,
            check_str(old_text, "old_text", allow_empty=True),
            check_str(new_text, "new_text", allow_empty=True),
            cand_ptr,
            int(nk),
            n_meta_arr,
            n_sp_arr,
            ctypes.byref(dec),
            ctypes.byref(tel),
        )
        self._cabi.check("chronos_infer_session_eval_soft_prefix_arbiter_f32", rc)
        return {
            "decision": {
                "arbiter_class": int(dec.arbiter_class),
                "src_mask": int(dec.src_mask),
                "dst_mask": int(dec.dst_mask),
                "calibrated_confidence": float(dec.calibrated_confidence),
                "generated_tokens": int(dec.generated_tokens),
                "arbiter_model_fp64": int(dec.arbiter_model_fp64),
                "class_probs": [float(dec.class_probs[k]) for k in range(5)],
            },
            "telemetry": {
                "candidate_count": int(tel.candidate_count),
                "soft_prefix_tokens": int(tel.soft_prefix_tokens),
                "generated_tokens": int(tel.generated_tokens),
                "active_backend": int(tel.active_backend),
                "elapsed_ms": float(tel.elapsed_ms),
            },
        }

    def compile_slot_fast_state(
        self,
        *,
        em_cache_dir: str | Path,
        origin_event_id: str,
        active_span_count: int,
        active_subspan_mask: int,
        spans_z128: Sequence[float],
        span_meta: Sequence[dict[str, int]] | None = None,
        slot_text: str | None = None,
        epistemic_precision: float = 1.0,
        temporal_confidence: float = 1.0,
        independent_support_count: int = 3,
        m_slow: float = 0.90,
    ) -> dict[str, Any]:
        km = max(1, min(int(active_span_count), 12))
        meta_arr = (ChronosInferSpanMetaV3C * km)() if span_meta is not None else None
        if meta_arr is not None and span_meta is not None:
            for j in range(min(km, len(span_meta))):
                mj = span_meta[j]
                meta_arr[j].role_op_proto = int(mj.get("role_op_proto", 0)) & 0xFF
                meta_arr[j].parent_span_idx = int(mj.get("parent_span_idx", 0xFF)) & 0xFF
                meta_arr[j].salience_q8 = int(mj.get("salience_q8", 128)) & 0xFF
                meta_arr[j].span_flags = int(mj.get("span_flags", 0)) & 0xFF
                meta_arr[j].byte_or_box_start = int(mj.get("byte_or_box_start", 0)) & 0xFFFF
                meta_arr[j].byte_or_box_end = int(mj.get("byte_or_box_end", 0)) & 0xFFFF
        sp_arr = (ctypes.c_float * (km * 256))(*[float(x) for x in spans_z128[: km * 256]])
        spec = ChronosInferFastStateSpecV3C()
        spec.struct_size = ctypes.sizeof(spec)
        spec.contract_version = CHRONOS_INFER_ABI_VERSION
        cdir_b = check_str(str(Path(em_cache_dir).expanduser()), "em_cache_dir")
        oid_b = check_str(origin_event_id, "origin_event_id")
        txt_b = check_str(slot_text, "slot_text") if slot_text else None
        spec.em_cache_dir_utf8 = cdir_b
        spec.origin_event_id_utf8 = oid_b
        spec.slot_text_optional_utf8 = txt_b
        spec.active_span_count = km
        spec.active_subspan_mask = int(active_subspan_mask) & 0xFFFF
        spec.epistemic_precision = float(epistemic_precision)
        spec.temporal_confidence = float(temporal_confidence)
        spec.independent_support_count = int(independent_support_count)
        spec.m_slow = float(m_slow)
        spec.span_meta = meta_arr
        spec.spans_z128 = sp_arr

        rec = ChronosInferFastStateReceiptV3C()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_INFER_ABI_VERSION
        rc = self._cabi.cdll.chronos_infer_session_compile_slot_fast_state_v3(
            self.handle,
            ctypes.byref(spec),
            ctypes.byref(rec),
        )
        self._cabi.check("chronos_infer_session_compile_slot_fast_state_v3", rc)
        return {
            "compiled_or_loaded": int(rec.compiled_or_loaded),
            "mounted_slot_count": int(rec.mounted_slot_count),
            "virtual_landmark_count": int(rec.virtual_landmark_count),
            "block_diagonal_mask_active": bool(rec.block_diagonal_mask_active),
            "precision_gate_gain": float(rec.precision_gate_gain),
            "cache_file_bytes": int(rec.cache_file_bytes),
            "model_fingerprint_sha256": decode_cstr(rec.model_fingerprint_sha256),
            "block_sha256": decode_cstr(rec.block_sha256),
        }

    def evict_slot_fast_state(
        self,
        *,
        em_cache_dir: str | Path | None = None,
        origin_event_id: str | None = None,
    ) -> int:
        cdir_b = check_str(str(Path(em_cache_dir).expanduser()), "em_cache_dir") if em_cache_dir else None
        oid_b = check_str(origin_event_id, "origin_event_id") if origin_event_id else None
        rc = self._cabi.cdll.chronos_infer_session_evict_slot_fast_state_v3(
            self.handle,
            cdir_b,
            oid_b,
        )
        if rc < 0:
            self._cabi.check("chronos_infer_session_evict_slot_fast_state_v3", rc)
        return int(rc)

    def attach_v9pp(self, v9pp_path: str | Path | None) -> str | None:
        """Attach an authenticated `.v9pp` v1 (`0x50503956`) polarity port sidecar (`None` or `""` detaches)."""
        if not hasattr(self._cabi.cdll, "chronos_infer_session_attach_v9pp"):
            raise ChronosInferError("chronos_infer_session_attach_v9pp", -95, "Symbol not present in library")
        if v9pp_path is None or str(v9pp_path).strip() == "":
            rc = self._cabi.cdll.chronos_infer_session_attach_v9pp(self.handle, None)
            self._cabi.check("chronos_infer_session_attach_v9pp", rc)
            self._v9pp_path = None
            return None
        p_raw = Path(v9pp_path).expanduser()
        p_str = str(p_raw) if p_raw.is_symlink() else str(p_raw.resolve())
        rc = self._cabi.cdll.chronos_infer_session_attach_v9pp(
            self.handle,
            check_str(p_str, "v9pp_path"),
        )
        self._cabi.check("chronos_infer_session_attach_v9pp", rc)
        self._v9pp_path = p_str
        return p_str

    def polarity_telemetry(self) -> dict[str, Any]:
        """Read the session's live `.v9pp` polarity port execution telemetry."""
        if not hasattr(self._cabi.cdll, "chronos_infer_session_get_polarity_telemetry"):
            raise ChronosInferError(
                "chronos_infer_session_get_polarity_telemetry",
                -95,
                "Symbol not present in library",
            )
        tel = ChronosInferPolarityTelemetryV1C()
        tel.struct_size = ctypes.sizeof(tel)
        tel.contract_version = CHRONOS_INFER_ABI_VERSION
        rc = self._cabi.cdll.chronos_infer_session_get_polarity_telemetry(
            self.handle,
            ctypes.byref(tel),
        )
        self._cabi.check("chronos_infer_session_get_polarity_telemetry", rc)
        return _parse_polarity_telemetry(tel)

    def answer_with_polarity_slots(
        self,
        question: str,
        *,
        slots: Sequence[dict[str, Any]] | None = None,
        polarity_mode: int = int(PolarityMode.GAMMA_RELATIONAL),
        max_new_tokens: int = 512,
        on_token: Callable[[int, int, str], Any] | None = None,
        answer_cap: int = 65536,
    ) -> tuple[InferOutput, dict[str, Any]]:
        """Answer `question` with `.v9pp` v1 middle-to-late prefill modulation (`ALPHA` or `GAMMA`)."""
        if not hasattr(self._cabi.cdll, "chronos_infer_session_answer_with_polarity_slots"):
            raise ChronosInferError(
                "chronos_infer_session_answer_with_polarity_slots",
                -95,
                "Symbol not present in library",
            )
        slots_c, slot_cnt, _keepalive = _pack_polarity_slots_c(slots)
        q_b = check_str(question, "question")
        cb, cb_err = _make_token_cb(on_token)
        out_buf = ctypes.create_string_buffer(max(512, int(answer_cap)))
        res = ChronosInferResultC()
        res.struct_size = ctypes.sizeof(res)
        res.contract_version = CHRONOS_INFER_ABI_VERSION
        tel = ChronosInferPolarityTelemetryV1C()
        tel.struct_size = ctypes.sizeof(tel)
        tel.contract_version = CHRONOS_INFER_ABI_VERSION
        rc = self._cabi.cdll.chronos_infer_session_answer_with_polarity_slots(
            self.handle,
            slots_c,
            int(slot_cnt),
            int(polarity_mode),
            q_b,
            int(max_new_tokens),
            cb,
            None,
            out_buf,
            len(out_buf),
            ctypes.byref(res),
            ctypes.byref(tel),
        )
        if cb_err:
            raise cb_err[0]
        self._cabi.check("chronos_infer_session_answer_with_polarity_slots", rc)
        return (
            _parse_infer_result(out_buf.value.decode("utf-8", errors="replace"), res),
            _parse_polarity_telemetry(tel),
        )

    def score_candidate_actions(
        self,
        question: str,
        candidate_actions: Sequence[str],
        *,
        slots: Sequence[dict[str, Any]] | None = None,
        polarity_mode: int = int(PolarityMode.GAMMA_RELATIONAL),
        v9sp_path: str | Path | None = None,
        beta: float = 16.0,
        sink_cos: float = 0.0,
        sa_action_floor: float = 0.0,
        alpha_prior: float = 0.0,
    ) -> dict[str, Any]:
        """Score candidate actions via native C++ `.v9pp` sequence NLL + optional `V9SP` forward prior."""
        if not hasattr(self._cabi.cdll, "chronos_infer_session_score_candidate_actions_v1"):
            raise ChronosInferError(
                "chronos_infer_session_score_candidate_actions_v1",
                -95,
                "Symbol not present in library",
            )
        if not candidate_actions:
            raise ValueError("candidate_actions must be non-empty")
        slots_c, slot_cnt, keepalive = _pack_polarity_slots_c(slots)
        q_b = check_str(question, "question")
        keepalive.append(q_b)

        cand_cnt = len(candidate_actions)
        cand_arr = (ctypes.c_char_p * cand_cnt)()
        for idx, act in enumerate(candidate_actions):
            ab = check_str(str(act), f"candidate_actions[{idx}]")
            keepalive.append(ab)
            cand_arr[idx] = ab

        prior_ptr = None
        prior_c = ChronosInferV9spPriorConfigV1C()
        if v9sp_path is not None and str(v9sp_path).strip() != "":
            sp_raw = Path(v9sp_path).expanduser()
            sp_str = str(sp_raw) if sp_raw.is_symlink() else str(sp_raw.resolve())
            sp_b = check_str(sp_str, "v9sp_path")
            keepalive.append(sp_b)
            prior_c.struct_size = ctypes.sizeof(prior_c)
            prior_c.contract_version = CHRONOS_INFER_ABI_VERSION
            prior_c.v9sp_path_optional_utf8 = sp_b
            prior_c.beta = float(beta)
            prior_c.sink_cos = float(sink_cos)
            prior_c.sa_action_floor = float(sa_action_floor)
            prior_c.alpha_prior = float(alpha_prior)
            prior_ptr = ctypes.byref(prior_c)

        scores_c = (ChronosInferActionScoreV1C * cand_cnt)()
        tel = ChronosInferPolarityTelemetryV1C()
        tel.struct_size = ctypes.sizeof(tel)
        tel.contract_version = CHRONOS_INFER_ABI_VERSION

        rc = self._cabi.cdll.chronos_infer_session_score_candidate_actions_v1(
            self.handle,
            slots_c,
            int(slot_cnt),
            int(polarity_mode),
            prior_ptr,
            q_b,
            cand_arr,
            int(cand_cnt),
            scores_c,
            ctypes.byref(tel),
        )
        self._cabi.check("chronos_infer_session_score_candidate_actions_v1", rc)

        parsed_scores: list[dict[str, Any]] = []
        best_idx = 0
        best_eff_nll = float("inf")
        for idx in range(cand_cnt):
            sc = scores_c[idx]
            mean_nll = float(sc.option_mean_nll)
            delta = float(sc.v9sp_prior_delta)
            eff_mean_nll = mean_nll - delta
            if eff_mean_nll < best_eff_nll:
                best_eff_nll = eff_mean_nll
                best_idx = idx
            parsed_scores.append(
                {
                    "action": str(candidate_actions[idx]),
                    "option_mean_nll": mean_nll,
                    "option_token_len": int(sc.option_token_len),
                    "v9sp_prior_delta": delta,
                    "v9sp_hard_gate": float(sc.v9sp_hard_gate),
                    "v9sp_max_sim": float(sc.v9sp_max_sim),
                    "effective_mean_nll": eff_mean_nll,
                    "combined_log_score": float(sc.combined_log_score),
                }
            )
        return {
            "best_index": best_idx,
            "best_action": str(candidate_actions[best_idx]),
            "scores": parsed_scores,
            "telemetry": _parse_polarity_telemetry(tel),
        }

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._handle is not None:
            try:
                self._cabi.cdll.chronos_infer_session_destroy(self._handle)
            finally:
                self._handle = None

    def __enter__(self) -> LLMSession:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


class VLMSession:
    """Thin Python wrapper over `v9_vlm_*` + `v9_apple_vlm_*` + `v9_openvino_vlm_*` in `libchronos_infer`."""

    def __init__(
        self,
        cabi: ChronosInferCAbi,
        asset: ctypes.c_void_p,
        session: ctypes.c_void_p,
    ) -> None:
        self._cabi = cabi
        self._asset: ctypes.c_void_p | None = asset
        self._session: ctypes.c_void_p | None = session
        self._v9rk_attached = False
        self._v9rk_path: str | None = None
        self._visual_hidden_calls: int = 0
        self._closed = False

    @classmethod
    def open_apple(
        cls,
        model_dir: str | Path,
        *,
        device: str = "METAL",
        max_new_tokens: int = 128,
        min_pixels: int = 65536,
        max_pixels: int = 1048576,
        library: str | Path | None = None,
    ) -> VLMSession:
        cabi = ChronosInferCAbi(library)
        if not cabi.has_symbol("v9_apple_vlm_asset_create") or not cabi.has_symbol("v9_vlm_session_create"):
            raise ChronosInferError("v9_apple_vlm_asset_create", -95, "Apple VLM pipeline not compiled in library")
        cfg = V9AppleVlmConfigC()
        cabi.cdll.v9_apple_vlm_config_init(ctypes.byref(cfg))
        cfg.model_dir_utf8 = check_str(str(Path(model_dir).expanduser()), "model_dir")
        cfg.device_utf8 = check_str(device, "device")
        cfg.max_new_tokens = int(max_new_tokens)
        cfg.min_pixels = int(min_pixels)
        cfg.max_pixels = int(max_pixels)
        asset = cabi.cdll.v9_apple_vlm_asset_create(ctypes.byref(cfg))
        if not asset:
            raise ChronosInferError("v9_apple_vlm_asset_create", -2, cabi.vlm_last_error())
        sess = cabi.cdll.v9_vlm_session_create(asset)
        if not sess:
            cabi.cdll.v9_vlm_asset_release(asset)
            raise ChronosInferError("v9_vlm_session_create", -2, cabi.vlm_last_error())
        obj = cls(cabi, ctypes.c_void_p(asset), ctypes.c_void_p(sess))
        default_v9rk = Path(model_dir).expanduser() / "chronos_coupling_vision.v9rk"
        if default_v9rk.is_file() and cabi.has_symbol("v9_vlm_session_attach_v9rk"):
            obj.attach_v9rk(default_v9rk)
        return obj

    @classmethod
    def open_cuda(
        cls,
        model_dir: str | Path,
        *,
        device: str = "CUDA",
        max_new_tokens: int = 128,
        min_pixels: int = 65536,
        max_pixels: int = 1048576,
        library: str | Path | None = None,
    ) -> VLMSession:
        return cls.open_apple(
            model_dir,
            device=device or "CUDA",
            max_new_tokens=max_new_tokens,
            min_pixels=min_pixels,
            max_pixels=max_pixels,
            library=library,
        )

    @classmethod
    def open_openvino(
        cls,
        model_dir: str | Path,
        *,
        device: str = "CPU",
        tokenizer_extension: str | Path = "",
        compiled_cache_dir: str | Path = "",
        cpu_threads: int = 4,
        cpu_pinning: int = 0,
        max_new_tokens: int = 128,
        min_pixels: int = 65536,
        max_pixels: int = 1048576,
        library: str | Path | None = None,
    ) -> VLMSession:
        cabi = ChronosInferCAbi(library)
        if not cabi.has_symbol("v9_openvino_vlm_asset_create") or not cabi.has_symbol("v9_vlm_session_create"):
            raise ChronosInferError("v9_openvino_vlm_asset_create", -95, "OpenVINO VLM not compiled in library")
        cfg = V9OpenVinoVlmConfigC()
        if cabi.has_symbol("v9_openvino_vlm_config_init"):
            cabi.cdll.v9_openvino_vlm_config_init(ctypes.byref(cfg))
        else:
            cfg.struct_size = ctypes.sizeof(cfg)
        mdir_p = Path(model_dir).expanduser()
        cfg.model_dir = check_str(str(mdir_p), "model_dir")
        cfg.device = check_str(device, "device")
        resolved_tok = (
            Path(tokenizer_extension).expanduser()
            if tokenizer_extension
            else _discover_openvino_tokenizer_ext(cabi, mdir_p)
        )
        cfg.tokenizer_extension = (
            check_str(str(resolved_tok), "tokenizer_extension", allow_empty=True)
            if resolved_tok is not None and (mdir_p / "openvino_tokenizer.xml").is_file()
            else None
        )
        cfg.compiled_cache_dir = (
            check_str(str(Path(compiled_cache_dir).expanduser()), "compiled_cache_dir", allow_empty=True)
            if compiled_cache_dir
            else None
        )
        cfg.cpu_threads = int(cpu_threads)
        cfg.cpu_pinning = int(cpu_pinning)
        cfg.max_new_tokens = int(max_new_tokens)
        cfg.min_pixels = int(min_pixels)
        cfg.max_pixels = int(max_pixels)
        asset = cabi.cdll.v9_openvino_vlm_asset_create(ctypes.byref(cfg))
        if not asset:
            raise ChronosInferError("v9_openvino_vlm_asset_create", -2, cabi.vlm_last_error())
        sess = cabi.cdll.v9_vlm_session_create(asset)
        if not sess:
            cabi.cdll.v9_vlm_asset_release(asset)
            raise ChronosInferError("v9_vlm_session_create", -2, cabi.vlm_last_error())
        obj = cls(cabi, ctypes.c_void_p(asset), ctypes.c_void_p(sess))
        default_v9rk = mdir_p / "chronos_coupling_vision.v9rk"
        if default_v9rk.is_file() and cabi.has_symbol("v9_vlm_session_attach_v9rk"):
            obj.attach_v9rk(default_v9rk)
        return obj

    @classmethod
    def open(
        cls,
        model_dir: str | Path,
        *,
        backend: str = "auto",
        device: str | None = None,
        tokenizer_extension: str | Path = "",
        compiled_cache_dir: str | Path = "",
        cpu_threads: int = 4,
        cpu_pinning: int = 0,
        max_new_tokens: int = 128,
        min_pixels: int = 65536,
        max_pixels: int = 1048576,
        library: str | Path | None = None,
    ) -> VLMSession:
        mdir_p = Path(model_dir).expanduser()
        b_key = backend.strip().lower()
        is_ov_dir = (mdir_p / "openvino_vision_embeddings_merger_model.xml").is_file()
        if b_key == "openvino" or (b_key == "auto" and is_ov_dir):
            eff_dev = device or os.environ.get("CHRONOS_OPENVINO_DEVICE", "").strip() or "CPU"
            return cls.open_openvino(
                mdir_p,
                device=eff_dev,
                tokenizer_extension=tokenizer_extension,
                compiled_cache_dir=compiled_cache_dir,
                cpu_threads=cpu_threads,
                cpu_pinning=cpu_pinning,
                max_new_tokens=max_new_tokens,
                min_pixels=min_pixels,
                max_pixels=max_pixels,
                library=library,
            )
        if b_key in ("apple", "metal", "apple_metal") or (b_key == "auto" and sys.platform == "darwin"):
            return cls.open_apple(
                mdir_p,
                device=device or "METAL",
                max_new_tokens=max_new_tokens,
                min_pixels=min_pixels,
                max_pixels=max_pixels,
                library=library,
            )
        if b_key in ("cuda", "nvidia_cuda") or (
            b_key == "auto" and sys.platform != "darwin" and (mdir_p / "config.json").is_file()
        ):
            return cls.open_cuda(
                mdir_p,
                device=device or "CUDA",
                max_new_tokens=max_new_tokens,
                min_pixels=min_pixels,
                max_pixels=max_pixels,
                library=library,
            )
        raise ChronosInferError(
            "VLMSession.open",
            -95,
            f"No supported VLM backend found for {mdir_p} (backend={backend!r})",
        )

    @classmethod
    def from_pretrained(
        cls,
        model_id_or_slug: str,
        *,
        staging_dir: str | Path | None = None,
        cache_dir: str | Path | None = None,
        allow_network: bool = False,
        verify_sha256: bool = True,
        prefer_format: str = "auto",
        **kwargs: Any,
    ) -> VLMSession:
        from chronos_learn import from_pretrained as _from_pretrained

        ref = _from_pretrained(
            model_id_or_slug,
            staging_dir=staging_dir,
            cache_dir=cache_dir,
            allow_network=allow_network,
            verify_sha256=verify_sha256,
            prefer_format=prefer_format,
        )
        return cls.open(ref.model_dir, **kwargs)

    @property
    def visual_hidden_call_count(self) -> int:
        return self._visual_hidden_calls

    def query_placement(self) -> dict[str, Any]:
        if self._closed or self._asset is None:
            raise ChronosInferError("query_placement", -2, "VLMSession is closed")
        if not self._cabi.has_symbol("v9_openvino_vlm_asset_query_placement"):
            raise ChronosInferError("v9_openvino_vlm_asset_query_placement", -95, "OpenVINO VLM placement query unavailable")
        buf = ctypes.create_string_buffer(16384)
        rc = self._cabi.cdll.v9_openvino_vlm_asset_query_placement(self._asset, buf, len(buf))
        if rc < 0:
            raise ChronosInferError("v9_openvino_vlm_asset_query_placement", int(rc), self._cabi.vlm_last_error())
        return json.loads(buf.value.decode("utf-8"))

    @property
    def has_v9rk_bridge(self) -> bool:
        return self._v9rk_attached

    @property
    def v9rk_path(self) -> str | None:
        return self._v9rk_path

    @property
    def v9pp_path(self) -> str | None:
        return self._v9pp_path

    @property
    def v9pp_attached(self) -> bool:
        return self._v9pp_path is not None

    def attach_v9rk(self, v9rk_path: str | Path) -> None:
        if self._closed or self._session is None:
            raise ChronosInferError("attach_v9rk", -2, "VLMSession is closed")
        if not self._cabi.has_symbol("v9_vlm_session_attach_v9rk"):
            raise ChronosInferError("v9_vlm_session_attach_v9rk", -95, "v9_vlm_session_attach_v9rk not compiled")
        resolved = str(Path(v9rk_path).expanduser().resolve())
        rc = self._cabi.cdll.v9_vlm_session_attach_v9rk(
            self._session,
            check_str(resolved, "v9rk_path"),
        )
        if rc != 0:
            raise ChronosInferError("v9_vlm_session_attach_v9rk", int(rc), self._cabi.vlm_last_error())
        self._v9rk_attached = True
        self._v9rk_path = resolved

    def capture_visual_hidden(
        self,
        *,
        image_path: str | Path | None = None,
        rgb8_pixels: bytes | bytearray | None = None,
        width: int = 0,
        height: int = 0,
        row_stride_bytes: int = 0,
        min_pixels: int = 65536,
        max_pixels: int = 1048576,
        prune_tokens: int = 0,
        disable_vision_cache: bool = False,
        include_hashes: bool = True,
    ) -> tuple[DualHiddenTap, dict[str, Any]]:
        """Capture `[T_vis x d_vis]` continuous visual encoder hidden sequence with 0 decoded LLM tokens."""
        if self._closed or self._session is None:
            raise ChronosInferError("capture_visual_hidden", -2, "VLMSession is closed")
        if not self._cabi.has_symbol("v9_vlm_capture_visual_hidden_f32"):
            raise ChronosInferError("v9_vlm_capture_visual_hidden_f32", -95, "VLM hidden tap not compiled")
        img = V9VlmImageInputC()
        self._cabi.cdll.v9_vlm_image_input_init(ctypes.byref(img))
        path_b = check_str(str(Path(image_path).expanduser()), "image_path") if image_path is not None else None
        px_arr = None
        if path_b is not None:
            img.image_path_utf8 = path_b
        elif rgb8_pixels is not None:
            px_arr = (ctypes.c_uint8 * len(rgb8_pixels)).from_buffer_copy(rgb8_pixels)
            img.rgb8_pixels = px_arr
            img.width = int(width)
            img.height = int(height)
            img.row_stride_bytes = int(row_stride_bytes)
        else:
            raise ValueError("Either image_path or rgb8_pixels must be provided")

        opts = V9VlmOptionsC()
        self._cabi.cdll.v9_vlm_options_init(ctypes.byref(opts))
        opts.min_pixels = int(min_pixels)
        opts.max_pixels = int(max_pixels)
        opts.prune_tokens = int(prune_tokens)
        opts.disable_vision_cache = 1 if disable_vision_cache else 0

        caps = self.capabilities()
        d_vis = max(1, int(caps["out_hidden_size"]))
        max_tok = 512
        cap_floats = max_tok * d_vis
        e0_buf = (ctypes.c_float * cap_floats)()
        hm_buf = (ctypes.c_float * cap_floats)()
        hash_buf = (ctypes.c_uint64 * max_tok)() if include_hashes else None
        info = V9VlmHiddenTapInfoC()
        info.struct_size = ctypes.sizeof(info)
        rc = self._cabi.cdll.v9_vlm_capture_visual_hidden_f32(
            self._session,
            ctypes.byref(img),
            ctypes.byref(opts),
            e0_buf,
            hm_buf,
            hash_buf,
            int(cap_floats),
            ctypes.byref(info),
        )
        if rc < 0:
            raise ChronosInferError("v9_vlm_capture_visual_hidden_f32", int(rc), self._cabi.vlm_last_error())
        self._visual_hidden_calls += 1
        t_vis = max(1, int(info.visual_tokens))
        dim = int(info.hidden_size)
        th_floats = t_vis * dim
        e0_view = (ctypes.c_float * th_floats).from_buffer(e0_buf)
        hm_view = (ctypes.c_float * th_floats).from_buffer(hm_buf)
        e0_view._keepalive_buf = e0_buf  # type: ignore[attr-defined]
        hm_view._keepalive_buf = hm_buf  # type: ignore[attr-defined]
        tap = DualHiddenTap(
            e0=None,
            hm=None,
            hidden_size=dim,
            token_count=t_vis,
            call_count=1,
            is_sequence=True,
            token_nlls=None,
            token_id_hashes=[int(hash_buf[i]) for i in range(t_vis)] if hash_buf is not None else None,
            e0_learn_buf=e0_view,
            hm_learn_buf=hm_view,
            learn_packed_ntok=int(t_vis),
            retained_split_state=False,
        )
        meta = {
            "visual_tokens": t_vis,
            "hidden_size": dim,
            "grid_t": int(info.grid_t),
            "grid_h": int(info.grid_h),
            "grid_w": int(info.grid_w),
            "vision_cache_hit": bool(info.vision_cache_hit),
            "preprocess_ms": float(info.preprocess_ms),
            "vision_encode_ms": float(info.vision_encode_ms),
        }
        return tap, meta

    def capabilities(self) -> dict[str, Any]:
        if self._closed or self._asset is None:
            raise ChronosInferError("capabilities", -2, "VLMSession is closed")
        cap = V9VlmCapabilitiesC()
        cap.struct_size = ctypes.sizeof(cap)
        rc = self._cabi.cdll.v9_vlm_asset_get_capabilities(self._asset, ctypes.byref(cap))
        if rc != 0:
            raise ChronosInferError("v9_vlm_asset_get_capabilities", rc, self._cabi.vlm_last_error())
        return {
            "patch_size": int(cap.patch_size),
            "spatial_merge_size": int(cap.spatial_merge_size),
            "temporal_patch_size": int(cap.temporal_patch_size),
            "min_pixels": int(cap.min_pixels),
            "max_pixels": int(cap.max_pixels),
            "max_new_tokens": int(cap.max_new_tokens),
            "vision_hidden_size": int(cap.vision_hidden_size),
            "out_hidden_size": int(cap.out_hidden_size),
            "token_ids_available": bool(cap.token_ids_available),
            "streaming_text": bool(cap.streaming_text),
            "backend": decode_cstr(cap.backend),
            "model_family": decode_cstr(cap.model_family),
            "execution_device": decode_cstr(cap.execution_device),
            "model_identity": decode_cstr(cap.model_identity),
        }

    def vision_cache_stats(self) -> dict[str, Any]:
        if self._closed or self._asset is None:
            raise ChronosInferError("vision_cache_stats", -2, "VLMSession is closed")
        st = V9VlmVisionCacheStatsC()
        st.struct_size = ctypes.sizeof(st)
        rc = self._cabi.cdll.v9_vlm_asset_get_vision_cache_stats(self._asset, ctypes.byref(st))
        if rc != 0:
            raise ChronosInferError("v9_vlm_asset_get_vision_cache_stats", rc, self._cabi.vlm_last_error())
        return {
            "hits": int(st.hits),
            "misses": int(st.misses),
            "evictions": int(st.evictions),
            "current_entries": int(st.current_entries),
            "current_bytes": int(st.current_bytes),
            "max_entries": int(st.max_entries),
            "max_bytes": int(st.max_bytes),
        }

    def clear_vision_cache(self) -> None:
        if self._closed or self._asset is None:
            raise ChronosInferError("clear_vision_cache", -2, "VLMSession is closed")
        rc = self._cabi.cdll.v9_vlm_asset_clear_vision_cache(self._asset)
        if rc != 0:
            raise ChronosInferError("v9_vlm_asset_clear_vision_cache", rc, self._cabi.vlm_last_error())

    def describe(
        self,
        prompt: str,
        *,
        image_path: str | Path | None = None,
        rgb8_pixels: bytes | bytearray | None = None,
        width: int = 0,
        height: int = 0,
        row_stride_bytes: int = 0,
        max_new_tokens: int = 128,
        min_pixels: int = 65536,
        max_pixels: int = 1048576,
        prune_tokens: int = 0,
        disable_vision_cache: bool = False,
        system_prompt: str | None = None,
        on_token: Callable[[int, int, str], Any] | None = None,
        text_capacity_bytes: int = 65536,
    ) -> VLMOutput:
        if self._closed or self._session is None:
            raise ChronosInferError("describe", -2, "VLMSession is closed")
        img = V9VlmImageInputC()
        self._cabi.cdll.v9_vlm_image_input_init(ctypes.byref(img))
        path_b = check_str(str(Path(image_path).expanduser()), "image_path") if image_path is not None else None
        px_arr = None
        if path_b is not None:
            img.image_path_utf8 = path_b
        elif rgb8_pixels is not None:
            px_arr = (ctypes.c_uint8 * len(rgb8_pixels)).from_buffer_copy(rgb8_pixels)
            img.rgb8_pixels = px_arr
            img.width = int(width)
            img.height = int(height)
            img.row_stride_bytes = int(row_stride_bytes)
        else:
            raise ValueError("Either image_path or rgb8_pixels must be provided")

        opts = V9VlmOptionsC()
        self._cabi.cdll.v9_vlm_options_init(ctypes.byref(opts))
        opts.max_new_tokens = int(max_new_tokens)
        opts.min_pixels = int(min_pixels)
        opts.max_pixels = int(max_pixels)
        opts.prune_tokens = int(prune_tokens)
        opts.disable_vision_cache = 1 if disable_vision_cache else 0
        sys_b = check_str(system_prompt, "system_prompt", allow_empty=True) if system_prompt is not None else None
        opts.system_prompt_utf8 = sys_b

        res = V9VlmResultC()
        self._cabi.cdll.v9_vlm_result_init(ctypes.byref(res))
        out_buf = ctypes.create_string_buffer(max(512, int(text_capacity_bytes)))
        cb, cb_err = _make_token_cb(on_token)
        rc = self._cabi.cdll.v9_vlm_describe(
            self._session,
            ctypes.byref(img),
            check_str(prompt, "prompt"),
            ctypes.byref(opts),
            cb,
            None,
            out_buf,
            len(out_buf),
            ctypes.byref(res),
        )
        if cb_err:
            raise cb_err[0]
        if rc != 0:
            raise ChronosInferError("v9_vlm_describe", rc, self._cabi.vlm_last_error())
        raw_text = out_buf.value.decode("utf-8", errors="replace")
        clean_text = strip_gemma4_thought_channels(raw_text) if raw_text.startswith("<|channel>") else raw_text
        return VLMOutput(
            text=clean_text,
            input_width=int(res.input_width),
            input_height=int(res.input_height),
            resized_width=int(res.resized_width),
            resized_height=int(res.resized_height),
            num_patches=int(res.num_patches),
            unpruned_visual_tokens=int(res.unpruned_visual_tokens),
            visual_tokens=int(res.visual_tokens),
            vision_cache_hit=bool(res.vision_cache_hit),
            prompt_tokens=int(res.prompt_tokens),
            generated_tokens=int(res.generated_tokens),
            stop_token_id=int(res.stop_token_id),
            finish_reason=decode_cstr(res.finish_reason),
            elapsed_ms=float(res.elapsed_ms),
            preprocess_ms=float(res.preprocess_ms),
            vision_encode_ms=float(res.vision_encode_ms),
            prefill_ms=float(res.prefill_ms),
            decode_ms=float(res.decode_ms),
            graph_infer_calls=int(res.graph_infer_calls),
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._session is not None:
            try:
                self._cabi.cdll.v9_vlm_session_destroy(self._session)
            finally:
                self._session = None
        if self._asset is not None:
            try:
                self._cabi.cdll.v9_vlm_asset_release(self._asset)
            finally:
                self._asset = None

    def __enter__(self) -> VLMSession:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


class ASRSession:
    """Thin Python wrapper over `v9_asr_*` + `v9_apple_asr_*` + `v9_openvino_asr_*`."""

    def __init__(
        self,
        cabi: ChronosInferCAbi,
        asset: ctypes.c_void_p,
        session: ctypes.c_void_p,
    ) -> None:
        self._cabi = cabi
        self._asset: ctypes.c_void_p | None = asset
        self._session: ctypes.c_void_p | None = session
        self._v9rk_attached = False
        self._v9rk_path: str | None = None
        self._closed = False

    @classmethod
    def open_apple(
        cls,
        model_dir: str | Path,
        *,
        device: str = "METAL",
        max_audio_seconds: int = 30,
        max_new_tokens: int = 512,
        library: str | Path | None = None,
    ) -> ASRSession:
        cabi = ChronosInferCAbi(library)
        if not cabi.has_symbol("v9_apple_asr_asset_create") or not cabi.has_symbol("v9_asr_session_create"):
            raise ChronosInferError("v9_apple_asr_asset_create", -95, "Apple ASR pipeline not compiled in library")
        cfg = V9AppleAsrConfigC()
        cabi.cdll.v9_apple_asr_config_init(ctypes.byref(cfg))
        cfg.model_dir_utf8 = check_str(str(Path(model_dir).expanduser()), "model_dir")
        cfg.device_utf8 = check_str(device, "device")
        cfg.max_audio_seconds = int(max_audio_seconds)
        cfg.max_new_tokens = int(max_new_tokens)
        asset = cabi.cdll.v9_apple_asr_asset_create(ctypes.byref(cfg))
        if not asset:
            raise ChronosInferError("v9_apple_asr_asset_create", -2, cabi.asr_last_error())
        sess = cabi.cdll.v9_asr_session_create(asset)
        if not sess:
            cabi.cdll.v9_asr_asset_release(asset)
            raise ChronosInferError("v9_asr_session_create", -2, cabi.asr_last_error())
        obj = cls(cabi, ctypes.c_void_p(asset), ctypes.c_void_p(sess))
        default_v9rk = Path(model_dir).expanduser() / "chronos_coupling.v9rk"
        if default_v9rk.is_file() and cabi.has_symbol("v9_asr_session_attach_v9rk"):
            obj.attach_v9rk(default_v9rk)
        return obj

    @classmethod
    def open_openvino(
        cls,
        model_dir: str | Path,
        *,
        device: str = "CPU",
        tokenizer_extension: str | Path = "",
        compiled_cache_dir: str | Path = "",
        cpu_threads: int = 4,
        cpu_pinning: int = 0,
        max_audio_samples: int = 16000 * 30,
        max_new_tokens: int = 512,
        library: str | Path | None = None,
    ) -> ASRSession:
        cabi = ChronosInferCAbi(library)
        if not cabi.has_symbol("v9_openvino_asr_asset_create") or not cabi.has_symbol("v9_asr_session_create"):
            raise ChronosInferError("v9_openvino_asr_asset_create", -95, "OpenVINO ASR not compiled in library")
        cfg = V9OpenVinoAsrConfigC()
        cfg.struct_size = ctypes.sizeof(cfg)
        mdir_p = Path(model_dir).expanduser()
        cfg.model_dir = check_str(str(mdir_p), "model_dir")
        cfg.device = check_str(device, "device")
        resolved_tok = Path(tokenizer_extension).expanduser() if tokenizer_extension else _discover_openvino_tokenizer_ext(cabi, mdir_p)
        cfg.tokenizer_extension = (
            check_str(str(resolved_tok), "tokenizer_extension", allow_empty=True)
            if resolved_tok is not None
            else None
        )
        cfg.compiled_cache_dir = (
            check_str(str(compiled_cache_dir), "compiled_cache_dir", allow_empty=True)
            if compiled_cache_dir
            else None
        )
        cfg.cpu_threads = int(cpu_threads)
        cfg.cpu_pinning = int(cpu_pinning)
        cfg.max_audio_samples = int(max_audio_samples)
        cfg.max_new_tokens = int(max_new_tokens)
        asset = cabi.cdll.v9_openvino_asr_asset_create(ctypes.byref(cfg))
        if not asset:
            raise ChronosInferError("v9_openvino_asr_asset_create", -2, cabi.asr_last_error())
        sess = cabi.cdll.v9_asr_session_create(asset)
        if not sess:
            cabi.cdll.v9_asr_asset_release(asset)
            raise ChronosInferError("v9_asr_session_create", -2, cabi.asr_last_error())
        obj = cls(cabi, ctypes.c_void_p(asset), ctypes.c_void_p(sess))
        default_v9rk = Path(model_dir).expanduser() / "chronos_coupling.v9rk"
        if default_v9rk.is_file() and cabi.has_symbol("v9_asr_session_attach_v9rk"):
            obj.attach_v9rk(default_v9rk)
        return obj

    def capabilities(self) -> dict[str, Any]:
        if self._closed or self._asset is None:
            raise ChronosInferError("capabilities", -2, "ASRSession is closed")
        cap = V9AsrCapabilitiesC()
        cap.struct_size = ctypes.sizeof(cap)
        rc = self._cabi.cdll.v9_asr_asset_get_capabilities(self._asset, ctypes.byref(cap))
        if rc != 0:
            raise ChronosInferError("v9_asr_asset_get_capabilities", rc, self._cabi.asr_last_error())
        return {
            "sample_rate_hz": int(cap.sample_rate_hz),
            "min_samples": int(cap.min_samples),
            "max_samples": int(cap.max_samples),
            "max_new_tokens": int(cap.max_new_tokens),
            "token_ids_available": bool(cap.token_ids_available),
            "streaming_text": bool(cap.streaming_text),
            "backend": decode_cstr(cap.backend),
            "model_family": decode_cstr(cap.model_family),
            "execution_device": decode_cstr(cap.execution_device),
            "model_identity": decode_cstr(cap.model_identity),
        }

    @property
    def has_v9rk_bridge(self) -> bool:
        return bool(getattr(self, "_v9rk_attached", False))

    @property
    def v9rk_path(self) -> str | None:
        return getattr(self, "_v9rk_path", None)

    def attach_v9rk(self, v9rk_path: str | Path) -> None:
        if self._closed or self._session is None:
            raise ChronosInferError("attach_v9rk", -2, "ASRSession is closed")
        if not self._cabi.has_symbol("v9_asr_session_attach_v9rk"):
            raise ChronosInferError("v9_asr_session_attach_v9rk", -95, "v9_asr_session_attach_v9rk not compiled")
        resolved = str(Path(v9rk_path).expanduser().resolve())
        rc = self._cabi.cdll.v9_asr_session_attach_v9rk(
            self._session,
            check_str(resolved, "v9rk_path"),
        )
        if rc != 0:
            raise ChronosInferError("v9_asr_session_attach_v9rk", int(rc), self._cabi.asr_last_error())
        self._v9rk_attached = True
        self._v9rk_path = resolved

    def capture_audio_hidden(
        self,
        pcm_samples: Sequence[float],
        *,
        sample_rate_hz: int = 16000,
        language: str | None = None,
        include_hashes: bool = True,
    ) -> tuple[DualHiddenTap, dict[str, Any]]:
        """Capture `[T_aud x d_aud]` continuous ASR encoder hidden sequence with 0 decoded tokens."""
        if self._closed or self._session is None:
            raise ChronosInferError("capture_audio_hidden", -2, "ASRSession is closed")
        if not self._cabi.has_symbol("v9_asr_capture_audio_hidden_f32"):
            raise ChronosInferError("v9_asr_capture_audio_hidden_f32", -95, "ASR hidden tap not compiled")
        pcm_arr = (ctypes.c_float * len(pcm_samples))(*[float(x) for x in pcm_samples])
        opts = V9AsrOptionsC()
        self._cabi.cdll.v9_asr_options_init(ctypes.byref(opts))
        opts.sample_rate_hz = int(sample_rate_hz)
        lang_b = check_str(language, "language", allow_empty=True) if language is not None else None
        opts.language_utf8 = lang_b

        max_frames = 512
        cap_floats = max_frames * 1024
        e0_buf = (ctypes.c_float * cap_floats)()
        hm_buf = (ctypes.c_float * cap_floats)()
        hash_buf = (ctypes.c_uint64 * max_frames)() if include_hashes else None
        info = V9AsrHiddenTapInfoC()
        info.struct_size = ctypes.sizeof(info)
        rc = self._cabi.cdll.v9_asr_capture_audio_hidden_f32(
            self._session,
            pcm_arr,
            len(pcm_arr),
            ctypes.byref(opts),
            e0_buf,
            hm_buf,
            hash_buf,
            int(cap_floats),
            ctypes.byref(info),
        )
        if rc == -28 and int(info.encoded_frames) > 0 and int(info.hidden_size) > 0:
            cap_floats = int(info.encoded_frames) * int(info.hidden_size)
            e0_buf = (ctypes.c_float * cap_floats)()
            hm_buf = (ctypes.c_float * cap_floats)()
            rc = self._cabi.cdll.v9_asr_capture_audio_hidden_f32(
                self._session,
                pcm_arr,
                len(pcm_arr),
                ctypes.byref(opts),
                e0_buf,
                hm_buf,
                hash_buf,
                int(cap_floats),
                ctypes.byref(info),
            )
        if rc < 0:
            raise ChronosInferError("v9_asr_capture_audio_hidden_f32", int(rc), self._cabi.asr_last_error())
        t_aud = max(1, int(info.encoded_frames))
        dim = int(info.hidden_size)
        th_floats = t_aud * dim
        e0_view = (ctypes.c_float * th_floats).from_buffer(e0_buf)
        hm_view = (ctypes.c_float * th_floats).from_buffer(hm_buf)
        e0_view._keepalive_buf = e0_buf  # type: ignore[attr-defined]
        hm_view._keepalive_buf = hm_buf  # type: ignore[attr-defined]
        tap = DualHiddenTap(
            e0=None,
            hm=None,
            hidden_size=dim,
            token_count=t_aud,
            call_count=1,
            is_sequence=True,
            token_nlls=None,
            token_id_hashes=[int(hash_buf[i]) for i in range(t_aud)] if hash_buf is not None else None,
            e0_learn_buf=e0_view,
            hm_learn_buf=hm_view,
            learn_packed_ntok=int(t_aud),
            retained_split_state=False,
        )
        meta = {
            "encoded_frames": t_aud,
            "hidden_size": dim,
            "features_ms": float(info.features_ms),
            "encode_ms": float(info.encode_ms),
            "mean_rms_energy": float(info.mean_rms_energy),
            "pitch_prosody_var": float(info.pitch_prosody_var),
        }
        return tap, meta

    def transcribe(
        self,
        pcm_samples: Sequence[float],
        *,
        sample_rate_hz: int = 16000,
        max_new_tokens: int = 512,
        language: str | None = None,
        context: str | None = None,
        enable_energy_valley_chunking: bool = False,
        on_token: Callable[[int, int, str], Any] | None = None,
        text_capacity_bytes: int = 65536,
    ) -> ASROutput:
        if self._closed or self._session is None:
            raise ChronosInferError("transcribe", -2, "ASRSession is closed")
        pcm_arr = (ctypes.c_float * len(pcm_samples))(*[float(x) for x in pcm_samples])
        opts = V9AsrOptionsC()
        self._cabi.cdll.v9_asr_options_init(ctypes.byref(opts))
        opts.sample_rate_hz = int(sample_rate_hz)
        opts.max_new_tokens = int(max_new_tokens)
        lang_b = check_str(language, "language", allow_empty=True) if language is not None else None
        ctx_b = check_str(context, "context", allow_empty=True) if context is not None else None
        opts.language_utf8 = lang_b
        opts.context_utf8 = ctx_b
        opts.enable_energy_valley_chunking = 1 if enable_energy_valley_chunking else 0

        res = V9AsrResultC()
        self._cabi.cdll.v9_asr_result_init(ctypes.byref(res))
        out_buf = ctypes.create_string_buffer(max(512, int(text_capacity_bytes)))
        cb, cb_err = _make_token_cb(on_token)
        rc = self._cabi.cdll.v9_asr_transcribe(
            self._session,
            pcm_arr,
            len(pcm_arr),
            ctypes.byref(opts),
            cb,
            None,
            out_buf,
            len(out_buf),
            ctypes.byref(res),
        )
        if cb_err:
            raise cb_err[0]
        if rc != 0:
            raise ChronosInferError("v9_asr_transcribe", rc, self._cabi.asr_last_error())
        return ASROutput(
            text=out_buf.value.decode("utf-8", errors="replace"),
            input_samples=int(res.input_samples),
            encoded_frames=int(res.encoded_frames),
            generated_tokens=int(res.generated_tokens),
            stop_token_id=int(res.stop_token_id),
            finish_reason=decode_cstr(res.finish_reason),
            detected_language=decode_cstr(res.detected_language),
            elapsed_ms=float(res.elapsed_ms),
            features_ms=float(res.features_ms),
            encode_ms=float(res.encode_ms),
            decode_ms=float(res.decode_ms),
            graph_infer_calls=int(res.graph_infer_calls),
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._session is not None:
            try:
                self._cabi.cdll.v9_asr_session_destroy(self._session)
            finally:
                self._session = None
        if self._asset is not None:
            try:
                self._cabi.cdll.v9_asr_asset_release(self._asset)
            finally:
                self._asset = None

    def __enter__(self) -> ASRSession:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


class TTSSession:
    """Thin Python wrapper over `v9_tts_*` + `v9_apple_tts_*` + `v9_openvino_tts_*`."""

    def __init__(
        self,
        cabi: ChronosInferCAbi,
        asset: ctypes.c_void_p,
        session: ctypes.c_void_p,
    ) -> None:
        self._cabi = cabi
        self._asset: ctypes.c_void_p | None = asset
        self._session: ctypes.c_void_p | None = session
        self._v9rk_attached = False
        self._v9rk_path: str | None = None
        self._closed = False

    @classmethod
    def open_apple(
        cls,
        model_dir: str | Path,
        *,
        device: str = "METAL",
        max_new_tokens: int = 1024,
        max_text_bytes: int = 512,
        library: str | Path | None = None,
    ) -> TTSSession:
        cabi = ChronosInferCAbi(library)
        if not cabi.has_symbol("v9_apple_tts_asset_create") or not cabi.has_symbol("v9_tts_session_create"):
            raise ChronosInferError("v9_apple_tts_asset_create", -95, "Apple TTS pipeline not compiled in library")
        cfg = V9AppleTtsConfigC()
        cabi.cdll.v9_apple_tts_config_init(ctypes.byref(cfg))
        cfg.model_dir_utf8 = check_str(str(Path(model_dir).expanduser()), "model_dir")
        cfg.device_utf8 = check_str(device, "device")
        cfg.max_new_tokens = int(max_new_tokens)
        cfg.max_text_bytes = int(max_text_bytes)
        asset = cabi.cdll.v9_apple_tts_asset_create(ctypes.byref(cfg))
        if not asset:
            raise ChronosInferError("v9_apple_tts_asset_create", -2, cabi.tts_last_error())
        sess = cabi.cdll.v9_tts_session_create(asset)
        if not sess:
            cabi.cdll.v9_tts_asset_release(asset)
            raise ChronosInferError("v9_tts_session_create", -2, cabi.tts_last_error())
        return cls(cabi, ctypes.c_void_p(asset), ctypes.c_void_p(sess))

    @classmethod
    def open_openvino(
        cls,
        model_dir: str | Path,
        *,
        split_predictor_dir: str | Path = "",
        codec_dir: str | Path = "",
        codec_device: str = "CPU",
        compiled_cache_dir: str | Path = "",
        cpu_threads: int = 4,
        cpu_pinning: int = 0,
        pcore_only: int = 0,
        max_new_tokens: int = 1024,
        max_text_bytes: int = 512,
        library: str | Path | None = None,
    ) -> TTSSession:
        cabi = ChronosInferCAbi(library)
        if not cabi.has_symbol("v9_openvino_tts_asset_create") or not cabi.has_symbol("v9_tts_session_create"):
            raise ChronosInferError("v9_openvino_tts_asset_create", -95, "OpenVINO TTS not compiled in library")
        cfg = V9OpenVinoTtsConfigC()
        cfg.struct_size = ctypes.sizeof(cfg)
        mdir_p = Path(model_dir).expanduser()
        eff_split = Path(split_predictor_dir).expanduser() if split_predictor_dir else (mdir_p / "predictor-split-int8-v2")
        eff_codec = Path(codec_dir).expanduser() if codec_dir else (mdir_p / "codec-stateful-fp16-v2")
        cfg.model_dir = check_str(str(mdir_p), "model_dir")
        cfg.split_predictor_dir = (
            check_str(str(eff_split), "split_predictor_dir", allow_empty=True)
            if (split_predictor_dir or eff_split.is_dir())
            else None
        )
        cfg.codec_dir = (
            check_str(str(eff_codec), "codec_dir", allow_empty=True)
            if (codec_dir or eff_codec.is_dir())
            else None
        )
        cfg.codec_device = check_str(codec_device, "codec_device")
        cfg.compiled_cache_dir = (
            check_str(str(compiled_cache_dir), "compiled_cache_dir", allow_empty=True)
            if compiled_cache_dir
            else None
        )
        cfg.cpu_threads = int(cpu_threads)
        cfg.cpu_pinning = int(cpu_pinning)
        cfg.pcore_only = int(pcore_only)
        cfg.max_new_tokens = int(max_new_tokens)
        cfg.max_text_bytes = int(max_text_bytes)
        asset = cabi.cdll.v9_openvino_tts_asset_create(ctypes.byref(cfg))
        if not asset:
            raise ChronosInferError("v9_openvino_tts_asset_create", -2, cabi.tts_last_error())
        sess = cabi.cdll.v9_tts_session_create(asset)
        if not sess:
            cabi.cdll.v9_tts_asset_release(asset)
            raise ChronosInferError("v9_tts_session_create", -2, cabi.tts_last_error())
        return cls(cabi, ctypes.c_void_p(asset), ctypes.c_void_p(sess))

    def capabilities(self) -> dict[str, Any]:
        if self._closed or self._asset is None:
            raise ChronosInferError("capabilities", -2, "TTSSession is closed")
        cap = V9TtsCapabilitiesC()
        cap.struct_size = ctypes.sizeof(cap)
        rc = self._cabi.cdll.v9_tts_asset_get_capabilities(self._asset, ctypes.byref(cap))
        if rc != 0:
            raise ChronosInferError("v9_tts_asset_get_capabilities", rc, self._cabi.tts_last_error())
        return {
            "sample_rate_hz": int(cap.sample_rate_hz),
            "max_new_tokens": int(cap.max_new_tokens),
            "max_text_bytes": int(cap.max_text_bytes),
            "streaming_audio": bool(cap.streaming_audio),
            "supports_speed": bool(cap.supports_speed),
            "backend": decode_cstr(cap.backend),
            "model_family": decode_cstr(cap.model_family),
            "execution_device": decode_cstr(cap.execution_device),
            "model_identity": decode_cstr(cap.model_identity),
            "sampler": decode_cstr(cap.sampler),
            "default_voice": decode_cstr(cap.default_voice),
            "default_language": decode_cstr(cap.default_language),
            "voices": [v.strip() for v in decode_cstr(cap.voices).split(",") if v.strip()],
            "languages": [l.strip() for l in decode_cstr(cap.languages).split(",") if l.strip()],
        }

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        language: str | None = None,
        speed: float = 1.0,
        max_new_tokens: int = 1024,
        do_sample: bool = False,
        seed: int = 1234,
        temperature: float = 0.6,
        top_k: int = 50,
        top_p: float = 0.9,
        repetition_penalty: float = 1.05,
        guarded: bool = True,
        guard_flags: int | None = None,
        on_audio_chunk: Callable[[int, list[float], int], Any] | None = None,
        pcm_capacity_samples: int = 24000 * 30,
    ) -> TTSOutput:
        if self._closed or self._session is None:
            raise ChronosInferError("synthesize", -2, "TTSSession is closed")
        opts = V9TtsOptionsC()
        if guarded and self._cabi.has_symbol("v9_tts_options_init_guarded"):
            self._cabi.cdll.v9_tts_options_init_guarded(ctypes.byref(opts))
        else:
            self._cabi.cdll.v9_tts_options_init(ctypes.byref(opts))
        voice_b = check_str(voice_id, "voice_id", allow_empty=True) if voice_id is not None else None
        lang_b = check_str(language, "language", allow_empty=True) if language is not None else None
        opts.voice_id_utf8 = voice_b
        opts.language_utf8 = lang_b
        opts.speed = float(speed)
        opts.max_new_tokens = int(max_new_tokens)
        opts.do_sample = 1 if do_sample else 0
        opts.seed = int(seed)
        opts.temperature = float(temperature)
        opts.top_k = int(top_k)
        opts.top_p = float(top_p)
        opts.repetition_penalty = float(repetition_penalty)
        if guard_flags is not None:
            opts.guard_flags = int(guard_flags)
        elif guarded:
            opts.guard_flags = TtsGuardFlags.ALL

        cb_err: list[BaseException] = []
        cb_ref: Any = None
        if on_audio_chunk is not None:
            def _audio_trampoline(
                chunk_idx: int,
                pcm_ptr: Any,
                chunk_samples: int,
                sr_hz: int,
                _ctx: Any,
            ) -> int:
                try:
                    samples = [float(pcm_ptr[i]) for i in range(chunk_samples)]
                    ret = on_audio_chunk(int(chunk_idx), samples, int(sr_hz))
                    return int(ret) if isinstance(ret, int) else 0
                except BaseException as exc:  # pragma: no cover
                    cb_err.append(exc)
                    return 1

            cb_ref = V9AudioChunkStreamCallback(_audio_trampoline)

        res = V9TtsResultC()
        self._cabi.cdll.v9_tts_result_init(ctypes.byref(res))
        pcm_buf = (ctypes.c_float * max(1, int(pcm_capacity_samples)))() if pcm_capacity_samples > 0 else None
        rc = self._cabi.cdll.v9_tts_synthesize(
            self._session,
            check_str(text, "text"),
            ctypes.byref(opts),
            cb_ref,
            None,
            pcm_buf,
            len(pcm_buf) if pcm_buf is not None else 0,
            ctypes.byref(res),
        )
        if cb_err:
            raise cb_err[0]
        if rc != 0:
            raise ChronosInferError("v9_tts_synthesize", rc, self._cabi.tts_last_error())
        n_out = min(int(res.required_samples), len(pcm_buf)) if pcm_buf is not None else 0
        pcm_list = [float(pcm_buf[i]) for i in range(n_out)] if pcm_buf is not None else []
        return TTSOutput(
            pcm=pcm_list,
            sample_rate_hz=int(res.sample_rate_hz),
            required_samples=int(res.required_samples),
            codec_frames=int(res.codec_frames),
            generated_code_tokens=int(res.generated_code_tokens),
            generated_talker_tokens=int(res.generated_talker_tokens),
            audio_chunks=int(res.audio_chunks),
            stop_token_id=int(res.stop_token_id),
            finish_reason=decode_cstr(res.finish_reason),
            elapsed_ms=float(res.elapsed_ms),
            first_audio_ms=float(res.first_audio_ms),
            prefill_ms=float(res.prefill_ms),
            decoder_ms=float(res.decoder_ms),
            codec_ms=float(res.codec_ms),
            graph_infer_calls=int(res.graph_infer_calls),
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._session is not None:
            try:
                self._cabi.cdll.v9_tts_session_destroy(self._session)
            finally:
                self._session = None
        if self._asset is not None:
            try:
                self._cabi.cdll.v9_tts_asset_release(self._asset)
            finally:
                self._asset = None

    def __enter__(self) -> TTSSession:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()
