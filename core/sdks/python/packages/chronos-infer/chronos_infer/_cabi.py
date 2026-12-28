# Copyright (c) 2026 AtomGradient
"""Thin ctypes FFI binding directly over standalone `libchronos_infer`.

Covers:
  - LLM (`chronos_infer_*` Metal / CPU SIMD + OpenVINO `chronos_infer_session_create_openvino`)
  - Dual-stream hidden state tap (`chronos_infer_session_capture_dual_hidden_f32` + call count)
  - VLM (`v9_vlm_*` + `v9_apple_vlm_*`)
  - ASR (`v9_asr_*` + `v9_apple_asr_*` + `v9_openvino_asr_*`)
  - TTS (`v9_tts_*` + `v9_apple_tts_*` + `v9_openvino_tts_*`)

Physically excludes legacy internal Python test bridges and contains zero imports from `core/python`.
"""
from __future__ import annotations

import ctypes
from enum import IntEnum
import os
from pathlib import Path
import platform
from typing import Any

CHRONOS_INFER_ABI_VERSION = 1


class HardwareFamily:
    UNKNOWN = 0
    APPLE_METAL = 1
    INTEL = 2
    ARM = 3
    NVIDIA_GPU = 4
    AMD_VULKAN = 5
    NPU_COPROCESSOR = 6


class BackendKind(IntEnum):
    AUTO = 0
    APPLE_METAL = 1
    CPU_SIMD = 2
    OPENVINO = 3
    CUDA = 4
    VULKAN = 5


class ColockMode:
    COMPAT = 0
    REQUIRED = 1


class DualHiddenTapFlags:
    LAYER_MASK = 0x0000FFFF
    DEFAULT_LAYER = 0x0000FFFF
    SEQ = 1 << 16
    RETAIN_STATE = 1 << 17
    NLL = 1 << 18
    HASH = 1 << 19
    SPLIT_QUESTION = 1 << 20
    BYTESPAN = 1 << 21


class TtsGuardFlags:
    NONE = 0
    DYNAMIC_MAX_TOKENS = 1 << 0
    NORMALIZE_BARE_INT = 1 << 1
    SHORT_TEMP_CLAMP = 1 << 2
    ALL = DYNAMIC_MAX_TOKENS | NORMALIZE_BARE_INT | SHORT_TEMP_CLAMP


class PolarityMode(IntEnum):
    ALPHA_PURE_LATENT = 0
    GAMMA_RELATIONAL = 1


CHRONOS_INFER_POLARITY_MAX_SLOTS = 32
CHRONOS_INFER_POLARITY_MAX_SPANS = 8


class ChronosInferError(RuntimeError):
    """Error raised when a `libchronos_infer` C ABI call fails."""

    def __init__(self, operation: str, code: int, detail: str = "") -> None:
        self.operation = operation
        self.code = int(code)
        self.detail = detail
        msg = f"{operation} failed with rc={self.code}"
        if detail:
            msg = f"{msg}: {detail}"
        super().__init__(msg)


# ---------------------------------------------------------------------------
# Callback Types
# ---------------------------------------------------------------------------

EdgeInferTokenStreamCallback = ctypes.CFUNCTYPE(
    ctypes.c_int32,
    ctypes.c_int32,
    ctypes.c_int32,
    ctypes.c_char_p,
    ctypes.c_void_p,
)

V9AudioChunkStreamCallback = ctypes.CFUNCTYPE(
    ctypes.c_int32,
    ctypes.c_int32,
    ctypes.POINTER(ctypes.c_float),
    ctypes.c_size_t,
    ctypes.c_int32,
    ctypes.c_void_p,
)


# ---------------------------------------------------------------------------
# LLM Structs (`chronos_infer.h`)
# ---------------------------------------------------------------------------


class ChronosInferConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("model_path_utf8", ctypes.c_char_p),
        ("v9rk_path_optional_utf8", ctypes.c_char_p),
        ("max_seq_tokens", ctypes.c_int32),
        ("max_rehydrate_memo_entries", ctypes.c_int32),
        ("backend_preference", ctypes.c_int32),
        ("colock_enforcement_mode", ctypes.c_int32),
    ]


class ChronosInferOpenVinoConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("model_dir_utf8", ctypes.c_char_p),
        ("device_utf8", ctypes.c_char_p),
        ("tokenizer_extension_optional_utf8", ctypes.c_char_p),
        ("compiled_cache_dir_optional_utf8", ctypes.c_char_p),
        ("v9rk_path_optional_utf8", ctypes.c_char_p),
        ("max_context_tokens", ctypes.c_int32),
        ("prefill_chunk_tokens", ctypes.c_int32),
        ("max_memo_entries", ctypes.c_int32),
        ("colock_enforcement_mode", ctypes.c_int32),
        ("max_memo_bytes", ctypes.c_uint64),
    ]


class ChronosInferSamplingConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("temperature", ctypes.c_float),
        ("top_p", ctypes.c_float),
        ("top_k", ctypes.c_int32),
        ("repeat_penalty", ctypes.c_float),
        ("has_seed", ctypes.c_int32),
        ("disable_thinking", ctypes.c_int32),
        ("seed", ctypes.c_uint64),
    ]


class ChronosInferSessionInfoC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("hardware_family", ctypes.c_int32),
        ("active_backend", ctypes.c_int32),
        ("colock_enforcement_mode", ctypes.c_int32),
        ("model_family", ctypes.c_int32),
        ("hidden_size", ctypes.c_int32),
        ("num_layers", ctypes.c_int32),
        ("vocab_size", ctypes.c_int32),
        ("max_seq_tokens", ctypes.c_int32),
        ("has_v9rk_bridge", ctypes.c_int32),
        ("gpu_backend_active", ctypes.c_int32),
        ("v9rk_bytes", ctypes.c_uint64),
        ("peak_rss_bytes", ctypes.c_uint64),
        ("backend_name", ctypes.c_char * 32),
        ("device_name", ctypes.c_char * 128),
        ("model_fingerprint_sha256", ctypes.c_char * 65),
    ]


class ChronosInferResultC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("prompt_tokens", ctypes.c_int32),
        ("generated_tokens", ctypes.c_int32),
        ("memo_hit", ctypes.c_int32),
        ("active_backend", ctypes.c_int32),
        ("prefill_ms", ctypes.c_double),
        ("decode_ms", ctypes.c_double),
        ("total_ms", ctypes.c_double),
        ("decode_tokens_per_sec", ctypes.c_double),
        ("peak_rss_bytes", ctypes.c_uint64),
        ("finish_reason", ctypes.c_char * 16),
        ("backend_name", ctypes.c_char * 32),
        ("device_name", ctypes.c_char * 128),
    ]


class ChronosInferSpanMetaV3C(ctypes.Structure):
    _fields_ = [
        ("role_op_proto", ctypes.c_uint8),
        ("parent_span_idx", ctypes.c_uint8),
        ("salience_q8", ctypes.c_uint8),
        ("span_flags", ctypes.c_uint8),
        ("byte_or_box_start", ctypes.c_uint16),
        ("byte_or_box_end", ctypes.c_uint16),
    ]


class ChronosInferArbiterCandidateV3C(ctypes.Structure):
    _fields_ = [
        ("origin_event_id", ctypes.c_char * 65),
        ("pad0", ctypes.c_uint8 * 3),
        ("active_span_count", ctypes.c_int32),
        ("active_subspan_mask", ctypes.c_uint16),
        ("original_span_count", ctypes.c_uint16),
        ("source_kind", ctypes.c_int32),
        ("epistemic_precision", ctypes.c_float),
        ("h_epistemic_tier1", ctypes.c_float),
        ("delta_valid_ms", ctypes.c_int64),
        ("span_meta", ChronosInferSpanMetaV3C * 12),
        ("spans_z128", ctypes.c_float * (12 * 256)),
    ]


class ChronosInferArbiterDecisionV3C(ctypes.Structure):
    _fields_ = [
        ("arbiter_class", ctypes.c_int32),
        ("src_mask", ctypes.c_uint16),
        ("dst_mask", ctypes.c_uint16),
        ("calibrated_confidence", ctypes.c_float),
        ("generated_tokens", ctypes.c_int32),
        ("arbiter_model_fp64", ctypes.c_uint64),
        ("class_probs", ctypes.c_float * 5),
    ]


class ChronosInferArbiterTelemetryV3C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("candidate_count", ctypes.c_int32),
        ("soft_prefix_tokens", ctypes.c_int32),
        ("generated_tokens", ctypes.c_int32),
        ("active_backend", ctypes.c_int32),
        ("elapsed_ms", ctypes.c_double),
    ]


class ChronosInferFastStateSpecV3C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("em_cache_dir_utf8", ctypes.c_char_p),
        ("origin_event_id_utf8", ctypes.c_char_p),
        ("slot_text_optional_utf8", ctypes.c_char_p),
        ("active_span_count", ctypes.c_int32),
        ("active_subspan_mask", ctypes.c_uint16),
        ("reserved0", ctypes.c_uint16),
        ("epistemic_precision", ctypes.c_float),
        ("temporal_confidence", ctypes.c_float),
        ("independent_support_count", ctypes.c_int32),
        ("m_slow", ctypes.c_float),
        ("span_meta", ctypes.POINTER(ChronosInferSpanMetaV3C)),
        ("spans_z128", ctypes.POINTER(ctypes.c_float)),
    ]


class ChronosInferFastStateReceiptV3C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("compiled_or_loaded", ctypes.c_int32),
        ("mounted_slot_count", ctypes.c_int32),
        ("virtual_landmark_count", ctypes.c_int32),
        ("block_diagonal_mask_active", ctypes.c_int32),
        ("precision_gate_gain", ctypes.c_float),
        ("cache_file_bytes", ctypes.c_uint64),
        ("model_fingerprint_sha256", ctypes.c_char * 65),
        ("block_sha256", ctypes.c_char * 65),
    ]


class ChronosInferPolaritySlotV1C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("polarity", ctypes.c_int32),
        ("delta_t_bucket", ctypes.c_int32),
        ("role", ctypes.c_int32),
        ("span_count", ctypes.c_int32),
        ("slot_text_optional_utf8", ctypes.c_char_p),
        ("rigid_binding_optional_utf8", ctypes.c_char_p),
        ("z_summary256", ctypes.c_float * 256),
        ("z_spans256", ctypes.c_float * (CHRONOS_INFER_POLARITY_MAX_SPANS * 256)),
    ]


class ChronosInferV9spPriorConfigV1C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("v9sp_path_optional_utf8", ctypes.c_char_p),
        ("beta", ctypes.c_float),
        ("sink_cos", ctypes.c_float),
        ("sa_action_floor", ctypes.c_float),
        ("alpha_prior", ctypes.c_float),
    ]


class ChronosInferPolarityTelemetryV1C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("total_port_invocations", ctypes.c_uint64),
        ("total_active_head_hits", ctypes.c_uint64),
        ("last_prefill_port_calls", ctypes.c_int32),
        ("last_packed_span_entries", ctypes.c_int32),
        ("last_speech_act_accepted", ctypes.c_int32),
        ("last_speech_act_rejected", ctypes.c_int32),
        ("last_active_gate_tokens", ctypes.c_int32),
        ("last_relational_anchor_bytes", ctypes.c_int32),
        ("last_max_attn_minus_sink", ctypes.c_float),
        ("active_backend", ctypes.c_int32),
        ("v9pp_sha256", ctypes.c_char * 65),
    ]


class ChronosInferActionScoreV1C(ctypes.Structure):
    _fields_ = [
        ("option_mean_nll", ctypes.c_float),
        ("option_token_len", ctypes.c_int32),
        ("v9sp_prior_delta", ctypes.c_float),
        ("v9sp_hard_gate", ctypes.c_float),
        ("v9sp_max_sim", ctypes.c_float),
        ("combined_log_score", ctypes.c_float),
    ]


# ---------------------------------------------------------------------------
# VLM Structs (`v9_vlm_pipeline.h` & `v9_apple_multimodal.h`)
# ---------------------------------------------------------------------------


class V9VlmImageInputC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("image_path_utf8", ctypes.c_char_p),
        ("rgb8_pixels", ctypes.POINTER(ctypes.c_uint8)),
        ("width", ctypes.c_int32),
        ("height", ctypes.c_int32),
        ("row_stride_bytes", ctypes.c_int32),
        ("pixel_values_f32", ctypes.POINTER(ctypes.c_float)),
        ("num_patches", ctypes.c_int32),
        ("patch_dim", ctypes.c_int32),
        ("grid_t", ctypes.c_int32),
        ("grid_h", ctypes.c_int32),
        ("grid_w", ctypes.c_int32),
    ]


class V9VlmOptionsC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("max_new_tokens", ctypes.c_int32),
        ("min_pixels", ctypes.c_int32),
        ("max_pixels", ctypes.c_int32),
        ("prune_tokens", ctypes.c_int32),
        ("disable_vision_cache", ctypes.c_int32),
        ("system_prompt_utf8", ctypes.c_char_p),
    ]


class V9VlmResultC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("text_required_bytes", ctypes.c_size_t),
        ("input_width", ctypes.c_int32),
        ("input_height", ctypes.c_int32),
        ("resized_width", ctypes.c_int32),
        ("resized_height", ctypes.c_int32),
        ("num_patches", ctypes.c_int32),
        ("unpruned_visual_tokens", ctypes.c_int32),
        ("visual_tokens", ctypes.c_int32),
        ("vision_cache_hit", ctypes.c_int32),
        ("prompt_tokens", ctypes.c_int32),
        ("generated_tokens", ctypes.c_int32),
        ("stop_token_id", ctypes.c_int64),
        ("finish_reason", ctypes.c_char * 16),
        ("elapsed_ms", ctypes.c_double),
        ("preprocess_ms", ctypes.c_double),
        ("vision_encode_ms", ctypes.c_double),
        ("prefill_ms", ctypes.c_double),
        ("decode_ms", ctypes.c_double),
        ("graph_infer_calls", ctypes.c_uint64),
    ]


class V9VlmVisionCacheStatsC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("hits", ctypes.c_uint64),
        ("misses", ctypes.c_uint64),
        ("evictions", ctypes.c_uint64),
        ("current_entries", ctypes.c_size_t),
        ("current_bytes", ctypes.c_size_t),
        ("max_entries", ctypes.c_size_t),
        ("max_bytes", ctypes.c_size_t),
    ]


class V9VlmCapabilitiesC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("patch_size", ctypes.c_int32),
        ("spatial_merge_size", ctypes.c_int32),
        ("temporal_patch_size", ctypes.c_int32),
        ("min_pixels", ctypes.c_int32),
        ("max_pixels", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
        ("vision_hidden_size", ctypes.c_int32),
        ("out_hidden_size", ctypes.c_int32),
        ("token_ids_available", ctypes.c_int32),
        ("streaming_text", ctypes.c_int32),
        ("backend", ctypes.c_char * 32),
        ("model_family", ctypes.c_char * 32),
        ("execution_device", ctypes.c_char * 128),
        ("model_identity", ctypes.c_char * 65),
    ]


class V9AppleVlmConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("model_dir_utf8", ctypes.c_char_p),
        ("device_utf8", ctypes.c_char_p),
        ("max_new_tokens", ctypes.c_int32),
        ("min_pixels", ctypes.c_int32),
        ("max_pixels", ctypes.c_int32),
    ]


class V9OpenVinoVlmConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("model_dir", ctypes.c_char_p),
        ("device", ctypes.c_char_p),
        ("tokenizer_extension", ctypes.c_char_p),
        ("compiled_cache_dir", ctypes.c_char_p),
        ("cpu_threads", ctypes.c_int32),
        ("cpu_pinning", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
        ("min_pixels", ctypes.c_int32),
        ("max_pixels", ctypes.c_int32),
    ]


class V9VlmHiddenTapInfoC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("visual_tokens", ctypes.c_int32),
        ("hidden_size", ctypes.c_int32),
        ("grid_t", ctypes.c_int32),
        ("grid_h", ctypes.c_int32),
        ("grid_w", ctypes.c_int32),
        ("vision_cache_hit", ctypes.c_int32),
        ("preprocess_ms", ctypes.c_double),
        ("vision_encode_ms", ctypes.c_double),
    ]


# ---------------------------------------------------------------------------
# ASR Structs (`v9_asr_pipeline.h`, `v9_apple_multimodal.h`, `v9_openvino_asr.h`)
# ---------------------------------------------------------------------------


class V9AsrOptionsC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("sample_rate_hz", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
        ("language_utf8", ctypes.c_char_p),
        ("context_utf8", ctypes.c_char_p),
        ("enable_energy_valley_chunking", ctypes.c_int32),
    ]


class V9AsrResultC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("text_required_bytes", ctypes.c_size_t),
        ("input_samples", ctypes.c_uint64),
        ("encoded_frames", ctypes.c_uint64),
        ("generated_tokens", ctypes.c_int32),
        ("stop_token_id", ctypes.c_int64),
        ("finish_reason", ctypes.c_char * 16),
        ("detected_language", ctypes.c_char * 64),
        ("elapsed_ms", ctypes.c_double),
        ("features_ms", ctypes.c_double),
        ("encode_ms", ctypes.c_double),
        ("decode_ms", ctypes.c_double),
        ("graph_infer_calls", ctypes.c_uint64),
    ]


class V9AsrCapabilitiesC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("sample_rate_hz", ctypes.c_int32),
        ("min_samples", ctypes.c_uint64),
        ("max_samples", ctypes.c_uint64),
        ("max_new_tokens", ctypes.c_int32),
        ("token_ids_available", ctypes.c_int32),
        ("streaming_text", ctypes.c_int32),
        ("backend", ctypes.c_char * 32),
        ("model_family", ctypes.c_char * 32),
        ("execution_device", ctypes.c_char * 128),
        ("model_identity", ctypes.c_char * 65),
    ]


class V9AppleAsrConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("model_dir_utf8", ctypes.c_char_p),
        ("device_utf8", ctypes.c_char_p),
        ("max_audio_seconds", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
    ]


class V9OpenVinoAsrConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("model_dir", ctypes.c_char_p),
        ("device", ctypes.c_char_p),
        ("tokenizer_extension", ctypes.c_char_p),
        ("compiled_cache_dir", ctypes.c_char_p),
        ("cpu_threads", ctypes.c_int32),
        ("cpu_pinning", ctypes.c_int32),
        ("max_audio_samples", ctypes.c_uint64),
        ("max_new_tokens", ctypes.c_int32),
    ]


class V9AsrHiddenTapInfoC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("encoded_frames", ctypes.c_int32),
        ("hidden_size", ctypes.c_int32),
        ("features_ms", ctypes.c_double),
        ("encode_ms", ctypes.c_double),
        ("mean_rms_energy", ctypes.c_float),
        ("pitch_prosody_var", ctypes.c_float),
    ]


# ---------------------------------------------------------------------------
# TTS Structs (`v9_tts_pipeline.h`, `v9_apple_multimodal.h`, `v9_openvino_tts.h`)
# ---------------------------------------------------------------------------


class V9TtsOptionsC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("voice_id_utf8", ctypes.c_char_p),
        ("language_utf8", ctypes.c_char_p),
        ("speed", ctypes.c_float),
        ("max_new_tokens", ctypes.c_int32),
        ("do_sample", ctypes.c_int32),
        ("seed", ctypes.c_uint64),
        ("temperature", ctypes.c_float),
        ("top_k", ctypes.c_int32),
        ("top_p", ctypes.c_float),
        ("repetition_penalty", ctypes.c_float),
        ("guard_flags", ctypes.c_uint32),
    ]


class V9TtsResultC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("required_samples", ctypes.c_size_t),
        ("codec_frames", ctypes.c_uint64),
        ("generated_code_tokens", ctypes.c_uint64),
        ("generated_talker_tokens", ctypes.c_int32),
        ("audio_chunks", ctypes.c_int32),
        ("sample_rate_hz", ctypes.c_int32),
        ("stop_token_id", ctypes.c_int64),
        ("finish_reason", ctypes.c_char * 16),
        ("elapsed_ms", ctypes.c_double),
        ("first_audio_ms", ctypes.c_double),
        ("prefill_ms", ctypes.c_double),
        ("decoder_ms", ctypes.c_double),
        ("codec_ms", ctypes.c_double),
        ("graph_infer_calls", ctypes.c_uint64),
    ]


class V9TtsCapabilitiesC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("sample_rate_hz", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
        ("max_text_bytes", ctypes.c_size_t),
        ("streaming_audio", ctypes.c_int32),
        ("supports_speed", ctypes.c_int32),
        ("backend", ctypes.c_char * 32),
        ("model_family", ctypes.c_char * 32),
        ("execution_device", ctypes.c_char * 128),
        ("model_identity", ctypes.c_char * 65),
        ("sampler", ctypes.c_char * 64),
        ("default_voice", ctypes.c_char * 64),
        ("default_language", ctypes.c_char * 64),
        ("voices", ctypes.c_char * 512),
        ("languages", ctypes.c_char * 512),
    ]


class V9AppleTtsConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("model_dir_utf8", ctypes.c_char_p),
        ("device_utf8", ctypes.c_char_p),
        ("max_new_tokens", ctypes.c_int32),
        ("max_text_bytes", ctypes.c_size_t),
    ]


class V9OpenVinoTtsConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_size_t),
        ("model_dir", ctypes.c_char_p),
        ("split_predictor_dir", ctypes.c_char_p),
        ("codec_dir", ctypes.c_char_p),
        ("codec_device", ctypes.c_char_p),
        ("compiled_cache_dir", ctypes.c_char_p),
        ("cpu_threads", ctypes.c_int32),
        ("cpu_pinning", ctypes.c_int32),
        ("pcore_only", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
        ("max_text_bytes", ctypes.c_size_t),
    ]


# ---------------------------------------------------------------------------
# Library Resolution & Symbol Binding
# ---------------------------------------------------------------------------


def _shared_lib_filename() -> str:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return "libchronos_infer.dylib"
    if sys_name == "Windows":
        return "chronos_infer.dll"
    return "libchronos_infer.so"


def decode_cstr(raw: bytes | None) -> str:
    if not raw:
        return ""
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")


def check_str(value: str, field: str, *, allow_empty: bool = False) -> bytes:
    if not isinstance(value, str) or "\0" in value:
        raise ValueError(f"{field} must be a string without NUL bytes")
    if not allow_empty and not value:
        raise ValueError(f"{field} must be non-empty")
    return value.encode("utf-8")


def resolve_infer_library(library: str | Path | None = None) -> Path:
    """Resolve symbol-stripped `libchronos_infer` (bundled wheel binary first)."""
    if library is not None:
        p = Path(library).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"libchronos_infer not found: {p}")
        return p

    lib_name = _shared_lib_filename()
    bundled = Path(__file__).resolve().parent / "_native" / lib_name
    if bundled.is_file():
        return bundled.resolve()

    for env_key in ("CHRONOS_INFER_CABI_LIBRARY", "CHRONOS_INFER_LIBRARY"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if p.is_file():
                return p

    here = Path(__file__).resolve()
    for ancestor in here.parents:
        for rel in (
            Path(".local") / "build" / "core" / "inference" / lib_name,
            Path(".local") / "build" / "core" / "inference" / "Release" / lib_name,
            Path(".local") / "build" / "core" / "infer" / lib_name,
            Path(".local") / "build" / "core" / "infer" / "Release" / lib_name,
        ):
            cand = ancestor / rel
            if cand.is_file():
                return cand.resolve()

    raise FileNotFoundError(
        "Standalone `libchronos_infer` library not found. "
        "Install the `chronos-infer` wheel, pass library=, set CHRONOS_INFER_LIBRARY, "
        "or build via `./harness/chronos build core`."
    )


def _bind_optional(
    cdll: ctypes.CDLL,
    name: str,
    argtypes: list[Any],
    restype: Any,
) -> Any | None:
    fn = getattr(cdll, name, None)
    if fn is None:
        return None
    fn.argtypes = argtypes
    fn.restype = restype
    return fn


class ChronosInferCAbi:
    """Loaded `libchronos_infer` handle with complete LLM, VLM, ASR, TTS & OpenVINO prototypes."""

    def __init__(self, library: str | Path | None = None) -> None:
        self.library_path = resolve_infer_library(library)
        if os.name == "nt":
            native_dir = str(self.library_path.parent)
            cur_path = os.environ.get("PATH", "")
            path_entries = [p for p in cur_path.split(os.pathsep) if p]
            if native_dir not in path_entries:
                os.environ["PATH"] = f"{native_dir}{os.pathsep}{cur_path}" if cur_path else native_dir
        self._dll_dir_handle = (
            os.add_dll_directory(str(self.library_path.parent))
            if os.name == "nt" and hasattr(os, "add_dll_directory")
            else None
        )
        self.cdll = ctypes.CDLL(str(self.library_path))
        self._bind_all()

    def _bind_all(self) -> None:
        lib = self.cdll
        # --- LLM core C ABI ---
        lib.chronos_infer_abi_version.argtypes = []
        lib.chronos_infer_abi_version.restype = ctypes.c_uint32
        lib.chronos_infer_default_colock_mode.argtypes = []
        lib.chronos_infer_default_colock_mode.restype = ctypes.c_int32
        lib.chronos_infer_detect_hardware_family.argtypes = []
        lib.chronos_infer_detect_hardware_family.restype = ctypes.c_int32
        lib.chronos_infer_hardware_family_name.argtypes = [ctypes.c_int32]
        lib.chronos_infer_hardware_family_name.restype = ctypes.c_char_p
        lib.chronos_infer_last_error.argtypes = []
        lib.chronos_infer_last_error.restype = ctypes.c_char_p

        lib.chronos_infer_config_init_default.argtypes = [ctypes.POINTER(ChronosInferConfigC)]
        lib.chronos_infer_config_init_default.restype = ctypes.c_int32
        lib.chronos_infer_openvino_config_init_default.argtypes = [
            ctypes.POINTER(ChronosInferOpenVinoConfigC)
        ]
        lib.chronos_infer_openvino_config_init_default.restype = ctypes.c_int32
        lib.chronos_infer_sampling_init_default.argtypes = [
            ctypes.POINTER(ChronosInferSamplingConfigC)
        ]
        lib.chronos_infer_sampling_init_default.restype = ctypes.c_int32

        lib.chronos_infer_session_create.argtypes = [
            ctypes.POINTER(ChronosInferConfigC),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.chronos_infer_session_create.restype = ctypes.c_int32
        lib.chronos_infer_session_create_openvino.argtypes = [
            ctypes.POINTER(ChronosInferOpenVinoConfigC),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.chronos_infer_session_create_openvino.restype = ctypes.c_int32
        lib.chronos_infer_session_destroy.argtypes = [ctypes.c_void_p]
        lib.chronos_infer_session_destroy.restype = None

        lib.chronos_infer_session_attach_v9rk.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_int32),
            ctypes.POINTER(ctypes.c_int32),
        ]
        lib.chronos_infer_session_attach_v9rk.restype = ctypes.c_int32
        lib.chronos_infer_session_configure_sampling.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ChronosInferSamplingConfigC),
        ]
        lib.chronos_infer_session_configure_sampling.restype = ctypes.c_int32
        lib.chronos_infer_session_get_info.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ChronosInferSessionInfoC),
        ]
        lib.chronos_infer_session_get_info.restype = ctypes.c_int32
        lib.chronos_infer_session_request_cancel.argtypes = [ctypes.c_void_p]
        lib.chronos_infer_session_request_cancel.restype = None
        lib.chronos_infer_session_reset.argtypes = [ctypes.c_void_p, ctypes.c_int32]
        lib.chronos_infer_session_reset.restype = ctypes.c_int32

        lib.chronos_infer_session_generate.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_int32,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.POINTER(ChronosInferResultC),
        ]
        lib.chronos_infer_session_generate.restype = ctypes.c_int32
        lib.chronos_infer_session_answer_with_capsule.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_int32,
            ctypes.c_int32,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.POINTER(ChronosInferResultC),
        ]
        lib.chronos_infer_session_answer_with_capsule.restype = ctypes.c_int32
        lib.chronos_infer_session_format_capsule_prompt.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        lib.chronos_infer_session_format_capsule_prompt.restype = ctypes.c_int32
        lib.chronos_infer_session_capture_dual_hidden_f32.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_int32,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_int32,
            ctypes.POINTER(ctypes.c_int32),
        ]
        lib.chronos_infer_session_capture_dual_hidden_f32.restype = ctypes.c_int32
        lib.chronos_infer_session_get_dual_hidden_call_count.argtypes = [ctypes.c_void_p]
        lib.chronos_infer_session_get_dual_hidden_call_count.restype = ctypes.c_uint64

        lib.chronos_infer_encode_text.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_int32),
            ctypes.c_int32,
        ]
        lib.chronos_infer_encode_text.restype = ctypes.c_int32
        lib.chronos_infer_decode_tokens.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int32),
            ctypes.c_int32,
            ctypes.c_char_p,
            ctypes.c_int32,
        ]
        lib.chronos_infer_decode_tokens.restype = ctypes.c_int32

        lib.chronos_infer_session_eval_latent_arbiter_f32.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int32,
            ctypes.POINTER(ChronosInferArbiterCandidateV3C),
            ctypes.c_int32,
            ctypes.POINTER(ChronosInferSpanMetaV3C),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ChronosInferArbiterDecisionV3C),
            ctypes.POINTER(ChronosInferArbiterTelemetryV3C),
        ]
        lib.chronos_infer_session_eval_latent_arbiter_f32.restype = ctypes.c_int32

        if hasattr(lib, "chronos_infer_session_eval_soft_prefix_arbiter_f32"):
            lib.chronos_infer_session_eval_soft_prefix_arbiter_f32.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_char_p,
                ctypes.POINTER(ChronosInferArbiterCandidateV3C),
                ctypes.c_int32,
                ctypes.POINTER(ChronosInferSpanMetaV3C),
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ChronosInferArbiterDecisionV3C),
                ctypes.POINTER(ChronosInferArbiterTelemetryV3C),
            ]
            lib.chronos_infer_session_eval_soft_prefix_arbiter_f32.restype = ctypes.c_int32

        lib.chronos_infer_session_compile_slot_fast_state_v3.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ChronosInferFastStateSpecV3C),
            ctypes.POINTER(ChronosInferFastStateReceiptV3C),
        ]
        lib.chronos_infer_session_compile_slot_fast_state_v3.restype = ctypes.c_int32

        lib.chronos_infer_session_evict_slot_fast_state_v3.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
        ]
        lib.chronos_infer_session_evict_slot_fast_state_v3.restype = ctypes.c_int32

        # --- P4-A .v9pp Polarity Ports & Forward V9SP Action Scorer ---
        _bind_optional(
            lib,
            "chronos_infer_session_attach_v9pp",
            [ctypes.c_void_p, ctypes.c_char_p],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "chronos_infer_session_get_polarity_telemetry",
            [ctypes.c_void_p, ctypes.POINTER(ChronosInferPolarityTelemetryV1C)],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "chronos_infer_session_answer_with_polarity_slots",
            [
                ctypes.c_void_p,
                ctypes.POINTER(ChronosInferPolaritySlotV1C),
                ctypes.c_int32,
                ctypes.c_int32,
                ctypes.c_char_p,
                ctypes.c_int32,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_size_t,
                ctypes.POINTER(ChronosInferResultC),
                ctypes.POINTER(ChronosInferPolarityTelemetryV1C),
            ],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "chronos_infer_session_score_candidate_actions_v1",
            [
                ctypes.c_void_p,
                ctypes.POINTER(ChronosInferPolaritySlotV1C),
                ctypes.c_int32,
                ctypes.c_int32,
                ctypes.POINTER(ChronosInferV9spPriorConfigV1C),
                ctypes.c_char_p,
                ctypes.POINTER(ctypes.c_char_p),
                ctypes.c_int32,
                ctypes.POINTER(ChronosInferActionScoreV1C),
                ctypes.POINTER(ChronosInferPolarityTelemetryV1C),
            ],
            ctypes.c_int32,
        )

        # --- VLM C ABI (optional per platform) ---
        _bind_optional(lib, "v9_vlm_image_input_init", [ctypes.POINTER(V9VlmImageInputC)], None)
        _bind_optional(lib, "v9_vlm_options_init", [ctypes.POINTER(V9VlmOptionsC)], None)
        _bind_optional(lib, "v9_vlm_result_init", [ctypes.POINTER(V9VlmResultC)], None)
        _bind_optional(lib, "v9_vlm_last_error", [], ctypes.c_char_p)
        _bind_optional(lib, "v9_vlm_asset_retain", [ctypes.c_void_p], ctypes.c_void_p)
        _bind_optional(lib, "v9_vlm_asset_release", [ctypes.c_void_p], None)
        _bind_optional(
            lib,
            "v9_vlm_asset_get_capabilities",
            [ctypes.c_void_p, ctypes.POINTER(V9VlmCapabilitiesC)],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "v9_vlm_asset_get_vision_cache_stats",
            [ctypes.c_void_p, ctypes.POINTER(V9VlmVisionCacheStatsC)],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "v9_vlm_asset_configure_vision_cache",
            [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t],
            ctypes.c_int32,
        )
        _bind_optional(lib, "v9_vlm_asset_clear_vision_cache", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_vlm_session_create", [ctypes.c_void_p], ctypes.c_void_p)
        _bind_optional(lib, "v9_vlm_session_destroy", [ctypes.c_void_p], None)
        _bind_optional(lib, "v9_vlm_session_close", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_vlm_session_reopen", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_vlm_session_request_cancel", [ctypes.c_void_p], None)
        _bind_optional(
            lib,
            "v9_vlm_session_attach_v9rk",
            [ctypes.c_void_p, ctypes.c_char_p],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "v9_vlm_capture_visual_hidden_f32",
            [
                ctypes.c_void_p,
                ctypes.POINTER(V9VlmImageInputC),
                ctypes.POINTER(V9VlmOptionsC),
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ctypes.c_uint64),
                ctypes.c_int32,
                ctypes.POINTER(V9VlmHiddenTapInfoC),
            ],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "v9_vlm_describe",
            [
                ctypes.c_void_p,
                ctypes.POINTER(V9VlmImageInputC),
                ctypes.c_char_p,
                ctypes.POINTER(V9VlmOptionsC),
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_size_t,
                ctypes.POINTER(V9VlmResultC),
            ],
            ctypes.c_int32,
        )
        _bind_optional(lib, "v9_apple_vlm_config_init", [ctypes.POINTER(V9AppleVlmConfigC)], None)
        _bind_optional(
            lib,
            "v9_apple_vlm_asset_create",
            [ctypes.POINTER(V9AppleVlmConfigC)],
            ctypes.c_void_p,
        )
        _bind_optional(lib, "v9_openvino_vlm_config_init", [ctypes.POINTER(V9OpenVinoVlmConfigC)], None)
        _bind_optional(
            lib,
            "v9_openvino_vlm_asset_create",
            [ctypes.POINTER(V9OpenVinoVlmConfigC)],
            ctypes.c_void_p,
        )
        _bind_optional(
            lib,
            "v9_openvino_vlm_asset_query_placement",
            [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t],
            ctypes.c_int32,
        )

        # --- ASR C ABI (optional per platform) ---
        _bind_optional(lib, "v9_asr_options_init", [ctypes.POINTER(V9AsrOptionsC)], None)
        _bind_optional(lib, "v9_asr_result_init", [ctypes.POINTER(V9AsrResultC)], None)
        _bind_optional(lib, "v9_asr_last_error", [], ctypes.c_char_p)
        _bind_optional(lib, "v9_asr_asset_retain", [ctypes.c_void_p], ctypes.c_void_p)
        _bind_optional(lib, "v9_asr_asset_release", [ctypes.c_void_p], None)
        _bind_optional(
            lib,
            "v9_asr_asset_get_capabilities",
            [ctypes.c_void_p, ctypes.POINTER(V9AsrCapabilitiesC)],
            ctypes.c_int32,
        )
        _bind_optional(lib, "v9_asr_session_create", [ctypes.c_void_p], ctypes.c_void_p)
        _bind_optional(lib, "v9_asr_session_destroy", [ctypes.c_void_p], None)
        _bind_optional(lib, "v9_asr_session_close", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_asr_session_reopen", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_asr_session_request_cancel", [ctypes.c_void_p], None)
        _bind_optional(
            lib,
            "v9_asr_session_attach_v9rk",
            [ctypes.c_void_p, ctypes.c_char_p],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "v9_asr_capture_audio_hidden_f32",
            [
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_size_t,
                ctypes.POINTER(V9AsrOptionsC),
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ctypes.c_float),
                ctypes.POINTER(ctypes.c_uint64),
                ctypes.c_int32,
                ctypes.POINTER(V9AsrHiddenTapInfoC),
            ],
            ctypes.c_int32,
        )
        _bind_optional(
            lib,
            "v9_asr_transcribe",
            [
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_size_t,
                ctypes.POINTER(V9AsrOptionsC),
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_size_t,
                ctypes.POINTER(V9AsrResultC),
            ],
            ctypes.c_int32,
        )
        _bind_optional(lib, "v9_apple_asr_config_init", [ctypes.POINTER(V9AppleAsrConfigC)], None)
        _bind_optional(
            lib,
            "v9_apple_asr_asset_create",
            [ctypes.POINTER(V9AppleAsrConfigC)],
            ctypes.c_void_p,
        )
        _bind_optional(
            lib,
            "v9_openvino_asr_asset_create",
            [ctypes.POINTER(V9OpenVinoAsrConfigC)],
            ctypes.c_void_p,
        )
        _bind_optional(
            lib,
            "v9_openvino_asr_asset_query_placement",
            [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t],
            ctypes.c_int32,
        )

        # --- TTS C ABI (optional per platform) ---
        _bind_optional(lib, "v9_tts_options_init", [ctypes.POINTER(V9TtsOptionsC)], None)
        _bind_optional(lib, "v9_tts_options_init_guarded", [ctypes.POINTER(V9TtsOptionsC)], None)
        _bind_optional(lib, "v9_tts_result_init", [ctypes.POINTER(V9TtsResultC)], None)
        _bind_optional(lib, "v9_tts_last_error", [], ctypes.c_char_p)
        _bind_optional(lib, "v9_tts_asset_retain", [ctypes.c_void_p], ctypes.c_void_p)
        _bind_optional(lib, "v9_tts_asset_release", [ctypes.c_void_p], None)
        _bind_optional(
            lib,
            "v9_tts_asset_get_capabilities",
            [ctypes.c_void_p, ctypes.POINTER(V9TtsCapabilitiesC)],
            ctypes.c_int32,
        )
        _bind_optional(lib, "v9_tts_session_create", [ctypes.c_void_p], ctypes.c_void_p)
        _bind_optional(lib, "v9_tts_session_destroy", [ctypes.c_void_p], None)
        _bind_optional(lib, "v9_tts_session_close", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_tts_session_reopen", [ctypes.c_void_p], ctypes.c_int32)
        _bind_optional(lib, "v9_tts_session_request_cancel", [ctypes.c_void_p], None)
        _bind_optional(
            lib,
            "v9_tts_synthesize",
            [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.POINTER(V9TtsOptionsC),
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_size_t,
                ctypes.POINTER(V9TtsResultC),
            ],
            ctypes.c_int32,
        )
        _bind_optional(lib, "v9_apple_tts_config_init", [ctypes.POINTER(V9AppleTtsConfigC)], None)
        _bind_optional(
            lib,
            "v9_apple_tts_asset_create",
            [ctypes.POINTER(V9AppleTtsConfigC)],
            ctypes.c_void_p,
        )
        _bind_optional(
            lib,
            "v9_openvino_tts_asset_create",
            [ctypes.POINTER(V9OpenVinoTtsConfigC)],
            ctypes.c_void_p,
        )
        _bind_optional(
            lib,
            "v9_openvino_tts_asset_query_placement",
            [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t],
            ctypes.c_int32,
        )

    def has_symbol(self, name: str) -> bool:
        return hasattr(self.cdll, name)

    def last_error(self) -> str:
        raw = self.cdll.chronos_infer_last_error()
        return raw.decode("utf-8", errors="replace") if raw else ""

    def vlm_last_error(self) -> str:
        fn = getattr(self.cdll, "v9_vlm_last_error", None)
        if fn is None:
            return ""
        raw = fn()
        return raw.decode("utf-8", errors="replace") if raw else ""

    def asr_last_error(self) -> str:
        fn = getattr(self.cdll, "v9_asr_last_error", None)
        if fn is None:
            return ""
        raw = fn()
        return raw.decode("utf-8", errors="replace") if raw else ""

    def tts_last_error(self) -> str:
        fn = getattr(self.cdll, "v9_tts_last_error", None)
        if fn is None:
            return ""
        raw = fn()
        return raw.decode("utf-8", errors="replace") if raw else ""

    def abi_version(self) -> int:
        return int(self.cdll.chronos_infer_abi_version())

    def default_colock_mode(self) -> int:
        return int(self.cdll.chronos_infer_default_colock_mode())

    def detect_hardware_family(self) -> tuple[int, str]:
        fam = int(self.cdll.chronos_infer_detect_hardware_family())
        name_raw = self.cdll.chronos_infer_hardware_family_name(fam)
        return fam, (name_raw.decode("utf-8", errors="replace") if name_raw else "unknown")

    def check(self, op: str, rc: int) -> None:
        if rc != 0:
            raise ChronosInferError(op, int(rc), self.last_error())
