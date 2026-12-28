# Copyright (c) 2026 AtomGradient
"""Thin ctypes FFI binding directly over standalone `libchronos_learn` (42 C ABI symbols).

Zero inference dependency, zero internal test bridges, and zero imports from `core/python`.
"""
from __future__ import annotations

import array
import ctypes
import json
import math
import os
from pathlib import Path
import platform
from typing import Any, Callable, Sequence

CHRONOS_LEARN_ABI_VERSION = 1
CHRONOS_LEARN_ABI_V2_VERSION = 2
CHRONOS_LEARN_ABI_V3_VERSION = 3
CHRONOS_LEARN_HOT_BUNDLE_SCHEMA_VERSION = 3
CHRONOS_LEARN_COLD_BUNDLE_SCHEMA_VERSION = 3
CHRONOS_LEARN_MAX_HOT_BUNDLE_BYTES = 16 * 1024 * 1024
CHRONOS_LEARN_COLD_PAGE_BYTES = 16 * 1024
CHRONOS_LEARN_NTOK_COUNT_MASK = 0x0000FFFF
CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG = 0x04000000
CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG = 0x08000000
CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG = 0x10000000
CHRONOS_LEARN_SPAN_DIM_V3 = 256
CHRONOS_LEARN_MAX_SPANS_V3 = 12
CHRONOS_LEARN_MAX_ARBITER_CANDIDATES_V3 = 3


class TierKind:
    STANDARD = 0
    PRO = 1
    MAX = 2


class SourceKind:
    OWNER_EXPLICIT = 0
    PASSIVE_OBSERVE = 1
    EXTERNAL_UNTRUSTED = 2
    PENDING_TELEMETRY = 3


class RouteMode:
    HOT_ONLY = 0
    AUTO = 1
    COLD_ALLOWED = 2
    EVENT_HISTORY = 3


class CapsuleFormat:
    COMPACT_XML = 0
    STANDARD_MARKDOWN = 1
    FLAT_PLAIN_TOP_K = 2
    STRUCTURED_ANTI_BLEED = 3
    TEXTLESS_MANIFOLD_V1 = 4


class ObservationKind:
    STATE_HEAD = 0
    EPISODIC_EVENT = 1
    BOUNDED_WINDOW = 2


class SpatialScope:
    UNSPECIFIED = 0
    LOCAL_FOV = 1
    DOMAIN_WIDE = 2


class SensitivityLevel:
    PUBLIC = 0
    SENSITIVE = 1
    SECRET = 2


class OutcomeStatus:
    UNSPECIFIED = 0
    SUCCEEDED = 1
    FAILED = 2
    PENDING_TELEMETRY = 3
    CONFLICTED = 4
    NO_OP = 5


class PurgeScope:
    AUTO = 0
    SINGLE_EVENT = 1
    RETRACT_CLAIM = 2
    SUBJECT = 3


class FederatedOrigin:
    WORLD = 0
    SELF = 1


class ArchivalPolicy:
    DEFAULT = 0
    AWAIT_SEMANTIC_INTERP = 1
    REINTERPRET_COLD_CLUE = 2
    LEGACY_EVENT_OID = 3
    STRIP_PLAINTEXT = 4


class ChronosLearnError(RuntimeError):
    """Error raised when a `libchronos_learn` C ABI call returns a non-zero code."""

    def __init__(self, operation: str, code: int, detail: str = "") -> None:
        self.operation = operation
        self.code = int(code)
        self.detail = detail
        msg = f"{operation} failed with rc={self.code}"
        if detail:
            msg = f"{msg}: {detail}"
        super().__init__(msg)


# ---------------------------------------------------------------------------
# Exact C Struct Mirrors (`chronos_learn.h`)
# ---------------------------------------------------------------------------


class ChronosLearnTierProfileC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("tier_kind", ctypes.c_int32),
        ("d_model", ctypes.c_int32),
        ("d_raw", ctypes.c_int32),
        ("max_hot_slots", ctypes.c_int32),
        ("default_cold_max_records", ctypes.c_int32),
        ("binary_schema_coupled", ctypes.c_int32),
        ("hot_bundle_max_bytes", ctypes.c_uint64),
        ("default_cold_max_bytes", ctypes.c_uint64),
        ("tier_name", ctypes.c_char * 16),
        ("placeholder_profile", ctypes.c_char * 48),
    ]


class ChronosLearnConfigC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("tier_kind", ctypes.c_int32),
        ("d_raw", ctypes.c_int32),
        ("d_model", ctypes.c_int32),
        ("max_hot_slots", ctypes.c_int32),
        ("max_cold_records", ctypes.c_int32),
        ("enable_awake_micro_swr", ctypes.c_int32),
        ("micro_swr_cooldown_steps", ctypes.c_int32),
        ("micro_swr_max_cold_scan", ctypes.c_int32),
        ("max_cold_bytes", ctypes.c_uint64),
        ("state_dir_optional_utf8", ctypes.c_char_p),
        ("v9rk_path_optional_utf8", ctypes.c_char_p),
        ("projection_key_utf8", ctypes.c_char_p),
        ("sketch_key_utf8", ctypes.c_char_p),
        ("owner_key_utf8", ctypes.c_char_p),
    ]


class ChronosLearnSessionInfoC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("d_raw", ctypes.c_int32),
        ("d_model", ctypes.c_int32),
        ("max_hot_slots", ctypes.c_int32),
        ("active_slot_count", ctypes.c_int32),
        ("cold_record_count", ctypes.c_int32),
        ("cold_neural_trace_count", ctypes.c_int32),
        ("hindsight_episodic_count", ctypes.c_int32),
        ("hindsight_capsule_count", ctypes.c_int32),
        ("has_v9rk_bridge", ctypes.c_int32),
        ("v9rk_d_em", ctypes.c_int32),
        ("current_generation_id", ctypes.c_int32),
        ("hot_bundle_schema_version", ctypes.c_int32),
        ("cold_bundle_schema_version", ctypes.c_int32),
        ("autonomous_micro_swr_enabled", ctypes.c_int32),
        ("hot_bundle_max_bytes", ctypes.c_uint64),
        ("max_cold_bytes", ctypes.c_uint64),
        ("hindsight_main_path_invocations", ctypes.c_uint64),
        ("hindsight_main_path_hits", ctypes.c_uint64),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
    ]


class ChronosLearnIngestReceiptC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("relation_to_prior", ctypes.c_int32),
        ("active_slot_count", ctypes.c_int32),
        ("cold_record_count", ctypes.c_int32),
        ("autonomous_swr_triggered", ctypes.c_int32),
        ("origin_event_id", ctypes.c_char * 65),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
    ]


class ChronosLearnReadoutResultC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("routed_slot_count", ctypes.c_int32),
        ("epistemic_single_observation", ctypes.c_int32),
        ("transient_coexistence", ctypes.c_int32),
        ("rehydrated_neural_trace_count", ctypes.c_int32),
        ("capsule_sha256", ctypes.c_char * 65),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
        ("contains_secret_slot", ctypes.c_int32),
    ]


class ChronosLearnPersistenceReceiptC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("generation_id", ctypes.c_int32),
        ("hot_schema_version", ctypes.c_int32),
        ("rolled_back", ctypes.c_int32),
        ("reserved0", ctypes.c_int32),
        ("hot_bytes", ctypes.c_uint64),
        ("cold_bytes", ctypes.c_uint64),
        ("hot_sha256", ctypes.c_char * 65),
        ("cold_sha256", ctypes.c_char * 65),
    ]


class ChronosLearnReplayReceiptC(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("reinterpreted_cold_count", ctypes.c_int32),
        ("consolidated_slot_count", ctypes.c_int32),
        ("phase_level", ctypes.c_int32),
        ("reserved0", ctypes.c_int32),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
    ]


class ChronosLearnColdPagingStatsV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("paged_enabled", ctypes.c_int32),
        ("paged_mounted", ctypes.c_int32),
        ("total_pages", ctypes.c_int32),
        ("resident_dir_entries", ctypes.c_int32),
        ("lru_cached_pages", ctypes.c_int32),
        ("max_lru_pages", ctypes.c_int32),
        ("resident_dir_ram_bytes", ctypes.c_uint64),
        ("lru_cache_ram_bytes", ctypes.c_uint64),
        ("pread_page_decrypts", ctypes.c_uint64),
        ("lru_cache_hits", ctypes.c_uint64),
        ("sublinear_pages_skipped", ctypes.c_uint64),
        ("dirty_page_rewrites", ctypes.c_uint64),
        ("full_cold_records_unpacked", ctypes.c_uint64),
    ]


class ChronosLearnExperienceV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("source_kind", ctypes.c_int32),
        ("observation_kind", ctypes.c_int32),
        ("spatial_scope", ctypes.c_int32),
        ("sensitivity", ctypes.c_int32),
        ("valid_ttl_sec", ctypes.c_int32),
        ("outcome_status", ctypes.c_int32),
        ("archival_policy", ctypes.c_int32),
        ("d_hidden", ctypes.c_int32),
        ("n_tok", ctypes.c_int32),
        ("epistemic_precision", ctypes.c_float),
        ("source_utf8", ctypes.c_char_p),
        ("observed_at_utc_utf8", ctypes.c_char_p),
        ("ingested_at_utc_optional_utf8", ctypes.c_char_p),
        ("event_start_utc_optional_utf8", ctypes.c_char_p),
        ("event_end_utc_optional_utf8", ctypes.c_char_p),
        ("spatial_locus_optional_utf8", ctypes.c_char_p),
        ("modality_optional_utf8", ctypes.c_char_p),
        ("state_fingerprint_optional_utf8", ctypes.c_char_p),
        ("topic_utf8", ctypes.c_char_p),
        ("text_utf8", ctypes.c_char_p),
        ("e0_hidden_optional", ctypes.POINTER(ctypes.c_float)),
        ("hm_hidden_optional", ctypes.POINTER(ctypes.c_float)),
        ("episode_id_optional_utf8", ctypes.c_char_p),
        ("fragment_idx", ctypes.c_uint32),
        ("byte_span_start", ctypes.c_uint32),
        ("byte_span_end", ctypes.c_uint32),
        ("receipt_source_optional_utf8", ctypes.c_char_p),
    ]


class ChronosLearnRoutedSlotV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("score", ctypes.c_float),
        ("m_slow", ctypes.c_float),
        ("step", ctypes.c_int32),
        ("confirm_count", ctypes.c_int32),
        ("independent_support_count", ctypes.c_int32),
        ("interpretation_revision", ctypes.c_int32),
        ("from_cold", ctypes.c_int32),
        ("is_transient_exception", ctypes.c_int32),
        ("epistemic_tier", ctypes.c_int32),
        ("source_kind", ctypes.c_int32),
        ("tool_kind", ctypes.c_int32),
        ("federated_origin", ctypes.c_int32),
        ("observation_kind", ctypes.c_int32),
        ("outcome_status", ctypes.c_int32),
        ("event_start_utc_ms", ctypes.c_int64),
        ("event_end_utc_ms", ctypes.c_int64),
        ("origin_event_id", ctypes.c_char * 65),
        ("valid_start", ctypes.c_char * 40),
        ("valid_end", ctypes.c_char * 40),
        ("known_at", ctypes.c_char * 40),
    ]


class ChronosLearnRouteOptionsV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("route_mode", ctypes.c_int32),
        ("max_slots", ctypes.c_int32),
        ("neighbor_hops", ctypes.c_int32),
        ("d_hidden", ctypes.c_int32),
        ("query_n_tok", ctypes.c_int32),
        ("reserved0", ctypes.c_int32),
        ("valid_at_iso_optional_utf8", ctypes.c_char_p),
        ("known_at_iso_optional_utf8", ctypes.c_char_p),
        ("prior_tool_call_optional_utf8", ctypes.c_char_p),
        ("tool_observation_optional_utf8", ctypes.c_char_p),
        ("query_e0_hidden_optional", ctypes.POINTER(ctypes.c_float)),
        ("query_hm_hidden_optional", ctypes.POINTER(ctypes.c_float)),
    ]


class ChronosLearnFederatedResultV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("routed_slot_count", ctypes.c_int32),
        ("world_slot_count", ctypes.c_int32),
        ("self_slot_count", ctypes.c_int32),
        ("self_override_active", ctypes.c_int32),
        ("capsule_sha256", ctypes.c_char * 65),
        ("world_hot_digest", ctypes.c_char * 65),
        ("world_cold_digest", ctypes.c_char * 65),
        ("self_hot_digest", ctypes.c_char * 65),
        ("self_cold_digest", ctypes.c_char * 65),
        ("contains_secret_slot", ctypes.c_int32),
    ]


class ChronosLearnPurgeRequestV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("observed_start_utc_ms", ctypes.c_int64),
        ("observed_end_utc_ms", ctypes.c_int64),
        ("record_tombstones", ctypes.c_int32),
        ("prune_unleased_old_generations", ctypes.c_int32),
        ("origin_event_id_optional_utf8", ctypes.c_char_p),
        ("topic_exact_optional_utf8", ctypes.c_char_p),
        ("source_exact_optional_utf8", ctypes.c_char_p),
        ("state_dir_optional_utf8", ctypes.c_char_p),
        ("scope", ctypes.c_int32),
    ]


class ChronosLearnPurgeReceiptV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("purged_hot_slots", ctypes.c_int32),
        ("purged_pending_slots", ctypes.c_int32),
        ("purged_cold_records", ctypes.c_int32),
        ("purged_hindsight_records", ctypes.c_int32),
        ("purged_omega_records", ctypes.c_int32),
        ("dirty_cold_pages_rewritten", ctypes.c_int32),
        ("tombstones_recorded", ctypes.c_int32),
        ("committed_generation_id", ctypes.c_int32),
        ("old_generation_files_unlinked", ctypes.c_int32),
        ("reserved0", ctypes.c_int32),
        ("hot_bytes", ctypes.c_uint64),
        ("cold_bytes", ctypes.c_uint64),
        ("hot_sha256", ctypes.c_char * 65),
        ("cold_sha256", ctypes.c_char * 65),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
    ]


ChronosLearnReembedCallbackV2Fn = ctypes.CFUNCTYPE(
    ctypes.c_int32,
    ctypes.c_void_p,
    ctypes.c_int32,
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.c_int32,
    ctypes.POINTER(ctypes.c_float),
    ctypes.POINTER(ctypes.c_float),
)


class ChronosLearnReembedReceiptV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("upgraded_hot_count", ctypes.c_int32),
        ("upgraded_cold_count", ctypes.c_int32),
        ("remaining_plane_a1_count", ctypes.c_int32),
        ("reinterpreted_cold_count", ctypes.c_int32),
        ("consolidated_slot_count", ctypes.c_int32),
        ("dirty_cold_pages_rewritten", ctypes.c_int32),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
    ]


class ChronosLearnMergeReceiptV2C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("merged_generation_id", ctypes.c_int32),
        ("active_slot_count", ctypes.c_int32),
        ("cold_record_count", ctypes.c_int32),
        ("deduped_event_count", ctypes.c_int32),
        ("tombstone_suppressed_count", ctypes.c_int32),
        ("reserved0", ctypes.c_int32),
        ("hot_bytes", ctypes.c_uint64),
        ("cold_bytes", ctypes.c_uint64),
        ("hot_sha256", ctypes.c_char * 65),
        ("cold_sha256", ctypes.c_char * 65),
        ("hot_cognitive_digest", ctypes.c_char * 65),
        ("cold_records_digest", ctypes.c_char * 65),
    ]


class ChronosSpanMetaV1C(ctypes.Structure):
    _fields_ = [
        ("role_op_proto", ctypes.c_uint8),
        ("parent_span_idx", ctypes.c_uint8),
        ("salience_q8", ctypes.c_uint8),
        ("span_flags", ctypes.c_uint8),
        ("byte_or_box_start", ctypes.c_uint16),
        ("byte_or_box_end", ctypes.c_uint16),
    ]


class ChronosLearnArbiterCandidateV3C(ctypes.Structure):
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
        ("span_meta", ChronosSpanMetaV1C * CHRONOS_LEARN_MAX_SPANS_V3),
        ("spans_z128", ctypes.c_float * (CHRONOS_LEARN_MAX_SPANS_V3 * CHRONOS_LEARN_SPAN_DIM_V3)),
    ]


class ChronosLearnArbiterDecisionV3C(ctypes.Structure):
    _fields_ = [
        ("arbiter_class", ctypes.c_int32),
        ("src_mask", ctypes.c_uint16),
        ("dst_mask", ctypes.c_uint16),
        ("calibrated_confidence", ctypes.c_float),
        ("generated_tokens", ctypes.c_int32),
        ("arbiter_model_fp64", ctypes.c_uint64),
    ]


ChronosLearnLatentArbiterCallbackV3Fn = ctypes.CFUNCTYPE(
    ctypes.c_int32,
    ctypes.c_void_p,
    ctypes.c_int32,
    ctypes.POINTER(ChronosLearnArbiterCandidateV3C),
    ctypes.c_int32,
    ctypes.c_int32,
    ctypes.c_float,
    ctypes.POINTER(ChronosSpanMetaV1C),
    ctypes.POINTER(ctypes.c_float),
    ctypes.POINTER(ChronosLearnArbiterDecisionV3C),
)

ChronosLearnFastStateEvictCallbackV3Fn = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
    ctypes.c_char_p,
)


class ChronosLearnUnresolvedConflictV3C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("src_origin_event_id", ctypes.c_char * 65),
        ("dst_origin_event_id", ctypes.c_char * 65),
        ("pad0", ctypes.c_uint8 * 2),
        ("src_mask", ctypes.c_uint16),
        ("dst_mask", ctypes.c_uint16),
        ("arbiter_tier", ctypes.c_int32),
        ("eig", ctypes.c_float),
        ("task_value", ctypes.c_float),
        ("disturb_cost", ctypes.c_float),
        ("net_utility_u_ask", ctypes.c_float),
        ("prior_entropy", ctypes.c_float),
        ("calibrated_confidence", ctypes.c_float),
        ("t_valid_eff_ms", ctypes.c_int64),
        ("t_known_edge_ms", ctypes.c_int64),
    ]


class ChronosLearnEpistemicTelemetryV3C(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("contract_version", ctypes.c_uint32),
        ("has_v9ek_fast_kernel", ctypes.c_int32),
        ("tier2_deferred", ctypes.c_int32),
        ("v9ek_bytes", ctypes.c_uint64),
        ("tier1_fast_kernel_invocations", ctypes.c_uint64),
        ("tier2_latent_arbiter_invocations", ctypes.c_uint64),
        ("tier2_deferred_count", ctypes.c_uint64),
        ("tier2_generated_text_tokens", ctypes.c_uint64),
        ("partial_span_supersede_edges", ctypes.c_uint64),
        ("hard_contradict_edges", ctypes.c_uint64),
        ("scoped_exception_edges", ctypes.c_uint64),
        ("unresolved_conflict_edges", ctypes.c_uint64),
        ("capsule_subspan_redactions_applied", ctypes.c_uint64),
        ("external_untrusted_tier2_sync_triggers", ctypes.c_uint64),
        ("external_untrusted_overwrite_leaks", ctypes.c_uint64),
        ("tau_ambig", ctypes.c_float),
        ("last_max_h_epistemic", ctypes.c_float),
    ]


# ---------------------------------------------------------------------------
# Helpers & Library Resolution
# ---------------------------------------------------------------------------


def _shared_lib_filename() -> str:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return "libchronos_learn.dylib"
    if sys_name == "Windows":
        return "chronos_learn.dll"
    return "libchronos_learn.so"


def _check_str(value: str, field: str, *, allow_empty: bool = False) -> bytes:
    if not isinstance(value, str) or "\0" in value:
        raise ValueError(f"{field} must be a string without NUL bytes")
    if not allow_empty and not value:
        raise ValueError(f"{field} must be non-empty")
    return value.encode("utf-8")


def _decode_cstr(raw: bytes | None) -> str:
    if not raw:
        return ""
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")


def _expected_packed_float_len(d_hidden: int, packed_n_tok: int, *, is_e0: bool) -> tuple[int, int] | None:
    """Return `(expected_total_floats, finite_prefix_floats)` when `d_hidden > 0` and `packed_n_tok > 0`."""
    if d_hidden <= 0 or packed_n_tok <= 0:
        return None
    t_cnt = int(packed_n_tok) & CHRONOS_LEARN_NTOK_COUNT_MASK
    if t_cnt <= 0:
        raise ValueError(f"Invalid token count {t_cnt} in packed n_tok={packed_n_tok}")
    base_f = t_cnt * int(d_hidden)
    has_hash = bool(int(packed_n_tok) & CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG)
    has_nll = bool(int(packed_n_tok) & CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG)
    has_bytespan = bool(int(packed_n_tok) & CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG)
    if is_e0:
        return (
            base_f + (2 * t_cnt if has_hash else 0) + (t_cnt if has_bytespan else 0),
            base_f,
        )
    return (base_f + (t_cnt if has_nll else 0), base_f + (t_cnt if has_nll else 0))


def _to_float_array(
    values: Any,
    field: str,
    *,
    allow_raw_trailer: bool = False,
    expected_len: int | None = None,
    finite_prefix_len: int | None = None,
) -> ctypes.Array[ctypes.c_float] | None:
    if values is None:
        return None
    arr: ctypes.Array[ctypes.c_float] | None = None
    if isinstance(values, ctypes.Array) and getattr(values, "_type_", None) is ctypes.c_float:
        arr = values if len(values) > 0 else None
    elif allow_raw_trailer:
        raw_bytes: bytes | bytearray | memoryview | None = None
        if isinstance(values, (bytes, bytearray, memoryview)):
            raw_bytes = memoryview(values).cast("B")
        elif hasattr(values, "dtype") and hasattr(values, "tobytes"):
            if str(getattr(values, "dtype", "")) != "float32":
                values = values.astype("float32")
            raw_bytes = values.tobytes()
        if raw_bytes is not None:
            if len(raw_bytes) == 0:
                arr = None
            else:
                if len(raw_bytes) % ctypes.sizeof(ctypes.c_float) != 0:
                    raise ValueError(f"{field} byte buffer length must be a multiple of 4")
                cnt = len(raw_bytes) // ctypes.sizeof(ctypes.c_float)
                arr = (ctypes.c_float * cnt).from_buffer_copy(raw_bytes)
    fast_checked = False
    if arr is None and values is not None:
        buf: array.array[float] | None = None
        try:
            buf = array.array("f", values)
        except TypeError:
            flat: list[float] = []
            for item in values:
                if isinstance(item, (list, tuple)):
                    for sub in item:
                        flat.append(float(sub))
                else:
                    flat.append(float(item))
            if flat:
                buf = array.array("f", flat)
        if buf is None or len(buf) == 0:
            return None
        chk_fast = len(buf) if finite_prefix_len is None else min(len(buf), int(finite_prefix_len))
        if chk_fast > 0 and not math.isfinite(sum(buf if chk_fast == len(buf) else buf[:chk_fast])):
            raise ValueError(f"{field} contains non-finite float")
        fast_checked = True
        arr = (ctypes.c_float * len(buf)).from_buffer_copy(buf)
    if arr is None:
        return None
    if expected_len is not None and len(arr) != expected_len:
        raise ValueError(f"{field} length mismatch: got {len(arr)} floats, expected {expected_len}")
    if not fast_checked:
        chk_n = len(arr) if finite_prefix_len is None else min(len(arr), int(finite_prefix_len))
        for idx in range(chk_n):
            if not math.isfinite(float(arr[idx])):
                raise ValueError(f"{field} contains non-finite float")
    return arr


def _parse_routed_slots_v2(
    slots_arr: Any, count: int
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in range(count):
        s = slots_arr[i]
        out.append(
            {
                "score": float(s.score),
                "m_slow": float(s.m_slow),
                "step": int(s.step),
                "confirm_count": int(s.confirm_count),
                "independent_support_count": int(s.independent_support_count),
                "interpretation_revision": int(s.interpretation_revision),
                "from_cold": bool(s.from_cold),
                "is_transient_exception": bool(s.is_transient_exception),
                "epistemic_tier": int(s.epistemic_tier),
                "source_kind": int(s.source_kind),
                "tool_kind": int(s.tool_kind),
                "federated_origin": int(s.federated_origin),
                "observation_kind": int(s.observation_kind),
                "outcome_status": int(s.outcome_status),
                "event_start_utc_ms": int(s.event_start_utc_ms),
                "event_end_utc_ms": int(s.event_end_utc_ms),
                "origin_event_id": _decode_cstr(s.origin_event_id),
                "valid_start": _decode_cstr(s.valid_start),
                "valid_end": _decode_cstr(s.valid_end),
                "known_at": _decode_cstr(s.known_at),
            }
        )
    return out


def resolve_learn_library(library: str | Path | None = None) -> Path:
    """Resolve symbol-stripped `libchronos_learn` (bundled wheel binary first)."""
    if library is not None:
        p = Path(library).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"libchronos_learn not found: {p}")
        return p

    lib_name = _shared_lib_filename()
    bundled = Path(__file__).resolve().parent / "_native" / lib_name
    if bundled.is_file():
        return bundled.resolve()

    for env_key in ("CHRONOS_LEARN_CABI_LIBRARY", "CHRONOS_LEARN_LIBRARY"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if p.is_file():
                return p

    here = Path(__file__).resolve()
    for ancestor in here.parents:
        for rel in (
            Path(".local") / "build" / "core" / "learn" / lib_name,
            Path(".local") / "build" / "core" / "learn" / "Release" / lib_name,
            Path(".local") / "build" / "core" / "runtime" / "chronos_v9_core" / lib_name,
        ):
            cand = ancestor / rel
            if cand.is_file():
                return cand.resolve()

    raise FileNotFoundError(
        "Standalone `libchronos_learn` library not found. "
        "Install the `chronos-learn` wheel, pass library=, set CHRONOS_LEARN_LIBRARY, "
        "or build via `./harness/chronos build core`."
    )


def _bind_lib(cdll: ctypes.CDLL) -> ctypes.CDLL:
    cdll.chronos_learn_abi_version.argtypes = []
    cdll.chronos_learn_abi_version.restype = ctypes.c_uint32
    cdll.chronos_learn_last_error.argtypes = []
    cdll.chronos_learn_last_error.restype = ctypes.c_char_p

    cdll.chronos_learn_resolve_tier_profile.argtypes = [
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnTierProfileC),
    ]
    cdll.chronos_learn_resolve_tier_profile.restype = ctypes.c_int32
    cdll.chronos_learn_resolve_tier_profile_by_name.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnTierProfileC),
    ]
    cdll.chronos_learn_resolve_tier_profile_by_name.restype = ctypes.c_int32
    cdll.chronos_learn_config_init_default.argtypes = [ctypes.POINTER(ChronosLearnConfigC)]
    cdll.chronos_learn_config_init_default.restype = ctypes.c_int32

    cdll.chronos_learn_session_create.argtypes = [
        ctypes.POINTER(ChronosLearnConfigC),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    cdll.chronos_learn_session_create.restype = ctypes.c_int32
    cdll.chronos_learn_session_destroy.argtypes = [ctypes.c_void_p]
    cdll.chronos_learn_session_destroy.restype = None
    cdll.chronos_learn_session_get_info.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ChronosLearnSessionInfoC),
    ]
    cdll.chronos_learn_session_get_info.restype = ctypes.c_int32

    cdll.chronos_learn_ingest_observation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnIngestReceiptC),
    ]
    cdll.chronos_learn_ingest_observation.restype = ctypes.c_int32

    cdll.chronos_learn_route_readout.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.POINTER(ChronosLearnReadoutResultC),
    ]
    cdll.chronos_learn_route_readout.restype = ctypes.c_int32

    cdll.chronos_learn_save_generation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnPersistenceReceiptC),
    ]
    cdll.chronos_learn_save_generation.restype = ctypes.c_int32
    cdll.chronos_learn_load_generation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnPersistenceReceiptC),
    ]
    cdll.chronos_learn_load_generation.restype = ctypes.c_int32
    cdll.chronos_learn_load_hot_bundle_readonly.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
    ]
    cdll.chronos_learn_load_hot_bundle_readonly.restype = ctypes.c_int32

    cdll.chronos_learn_introspect.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    cdll.chronos_learn_introspect.restype = ctypes.c_int32
    cdll.chronos_learn_configure_autonomous_policy.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
    ]
    cdll.chronos_learn_configure_autonomous_policy.restype = ctypes.c_int32
    cdll.chronos_learn_replay.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnReplayReceiptC),
    ]
    cdll.chronos_learn_replay.restype = ctypes.c_int32

    cdll.chronos_learn_self_set_invariant.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_float,
        ctypes.c_float,
    ]
    cdll.chronos_learn_self_set_invariant.restype = ctypes.c_int32
    cdll.chronos_learn_self_query_invariant.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    cdll.chronos_learn_self_query_invariant.restype = ctypes.c_int32
    cdll.chronos_learn_self_sync_interoception.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_float,
        ctypes.c_float,
        ctypes.c_float,
        ctypes.POINTER(ctypes.c_int32),
    ]
    cdll.chronos_learn_self_sync_interoception.restype = ctypes.c_int32
    cdll.chronos_learn_self_set_intent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_double,
    ]
    cdll.chronos_learn_self_set_intent.restype = ctypes.c_int32

    cdll.chronos_learn_hindsight_observe_transition.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
    ]
    cdll.chronos_learn_hindsight_observe_transition.restype = ctypes.c_int32
    cdll.chronos_learn_hindsight_reset_session.argtypes = [ctypes.c_void_p]
    cdll.chronos_learn_hindsight_reset_session.restype = ctypes.c_int32
    cdll.chronos_learn_hindsight_route.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    cdll.chronos_learn_hindsight_route.restype = ctypes.c_int32

    cdll.chronos_learn_load_v9rk_bridge.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    cdll.chronos_learn_load_v9rk_bridge.restype = ctypes.c_int32
    cdll.chronos_learn_save_v9rk_bridge.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    cdll.chronos_learn_save_v9rk_bridge.restype = ctypes.c_int32
    cdll.chronos_learn_project_em_to_anchor.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_float),
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_float),
    ]
    cdll.chronos_learn_project_em_to_anchor.restype = ctypes.c_int32

    cdll.chronos_learn_device_get_or_create_pubkey.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    cdll.chronos_learn_device_get_or_create_pubkey.restype = ctypes.c_int32
    cdll.chronos_learn_export_portable_bundle.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
    ]
    cdll.chronos_learn_export_portable_bundle.restype = ctypes.c_int32
    cdll.chronos_learn_import_portable_bundle.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnPersistenceReceiptC),
    ]
    cdll.chronos_learn_import_portable_bundle.restype = ctypes.c_int32
    cdll.chronos_learn_zk_verify_outbound_wire_json.argtypes = [ctypes.c_char_p]
    cdll.chronos_learn_zk_verify_outbound_wire_json.restype = ctypes.c_int32
    cdll.chronos_learn_zk_export_relay_envelope.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    cdll.chronos_learn_zk_export_relay_envelope.restype = ctypes.c_int32
    cdll.chronos_learn_zk_restore_relay_envelope.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnPersistenceReceiptC),
    ]
    cdll.chronos_learn_zk_restore_relay_envelope.restype = ctypes.c_int32

    # 9 v2 entrypoints
    cdll.chronos_learn_set_capsule_format_v2.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    cdll.chronos_learn_set_capsule_format_v2.restype = ctypes.c_int32
    cdll.chronos_learn_configure_cold_paging_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
    ]
    cdll.chronos_learn_configure_cold_paging_v2.restype = ctypes.c_int32
    cdll.chronos_learn_get_cold_paging_stats_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ChronosLearnColdPagingStatsV2C),
    ]
    cdll.chronos_learn_get_cold_paging_stats_v2.restype = ctypes.c_int32
    cdll.chronos_learn_ingest_experience_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ChronosLearnExperienceV2C),
        ctypes.POINTER(ChronosLearnIngestReceiptC),
    ]
    cdll.chronos_learn_ingest_experience_v2.restype = ctypes.c_int32
    cdll.chronos_learn_route_readout_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnRouteOptionsV2C),
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.POINTER(ChronosLearnRoutedSlotV2C),
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnReadoutResultC),
    ]
    cdll.chronos_learn_route_readout_v2.restype = ctypes.c_int32
    cdll.chronos_learn_route_federated_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnRouteOptionsV2C),
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.POINTER(ChronosLearnRoutedSlotV2C),
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnFederatedResultV2C),
    ]
    cdll.chronos_learn_route_federated_v2.restype = ctypes.c_int32
    cdll.chronos_learn_purge_records_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ChronosLearnPurgeRequestV2C),
        ctypes.POINTER(ChronosLearnPurgeReceiptV2C),
    ]
    cdll.chronos_learn_purge_records_v2.restype = ctypes.c_int32
    cdll.chronos_learn_replay_reembed_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ChronosLearnReembedCallbackV2Fn,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnReembedReceiptV2C),
    ]
    cdll.chronos_learn_replay_reembed_v2.restype = ctypes.c_int32
    cdll.chronos_learn_zk_merge_retained_branch_v2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnMergeReceiptV2C),
    ]
    cdll.chronos_learn_zk_merge_retained_branch_v2.restype = ctypes.c_int32

    # 4 Wave 4.09 v3 entrypoints
    cdll.chronos_learn_load_v9ek_fast_kernel_v3.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    cdll.chronos_learn_load_v9ek_fast_kernel_v3.restype = ctypes.c_int32
    cdll.chronos_learn_set_latent_arbiter_callback_v3.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_float,
    ]
    cdll.chronos_learn_set_latent_arbiter_callback_v3.restype = ctypes.c_int32
    cdll.chronos_learn_query_unresolved_conflicts_v3.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int64,
        ctypes.c_float,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ChronosLearnUnresolvedConflictV3C),
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
    ]
    cdll.chronos_learn_query_unresolved_conflicts_v3.restype = ctypes.c_int32
    cdll.chronos_learn_get_epistemic_telemetry_v3.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ChronosLearnEpistemicTelemetryV3C),
        ctypes.POINTER(ChronosSpanMetaV1C),
        ctypes.POINTER(ctypes.c_float),
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_uint16),
    ]
    cdll.chronos_learn_get_epistemic_telemetry_v3.restype = ctypes.c_int32
    return cdll


class ChronosLearnCAbi:
    """Direct thin wrapper around a single `ChronosLearnSession*` handle."""

    def __init__(
        self,
        *,
        tier: str = "Standard",
        d_raw: int = 1024,
        d_model: int = 256,
        max_hot_slots: int = 0,
        max_cold_records: int = 0,
        max_cold_bytes: int = 0,
        state_dir: str | Path | None = None,
        v9rk_path: str | Path | None = None,
        projection_key: str | None = None,
        sketch_key: str | None = None,
        owner_key: str | None = None,
        capsule_format: int = CapsuleFormat.STRUCTURED_ANTI_BLEED,
        enable_paged_cold: bool = True,
        max_lru_pages: int = 32,
        library: str | Path | None = None,
    ) -> None:
        self._lib_path = resolve_learn_library(library)
        self._dll_dir_handle = (
            os.add_dll_directory(str(self._lib_path.parent))
            if os.name == "nt" and hasattr(os, "add_dll_directory")
            else None
        )
        self._lib = _bind_lib(ctypes.CDLL(str(self._lib_path)))
        self._handle: ctypes.c_void_p | None = None
        self._closed = False
        self._capsule_format = int(capsule_format)
        self._generation_id = 0
        self._state_dir = Path(state_dir).expanduser() if state_dir is not None else None
        self._v9rk_path = str(Path(v9rk_path).expanduser().resolve()) if v9rk_path is not None else None
        self._v9ek_path: str | None = None
        self._arbiter_c_cb: Any = None
        self._evict_c_cb: Any = None

        tier_lookup = {"standard": TierKind.STANDARD, "pro": TierKind.PRO, "max": TierKind.MAX}
        tier_key = str(tier).strip().lower()
        if tier_key not in tier_lookup:
            raise ValueError(f"Unsupported tier: {tier!r} (expected Standard, Pro, or Max)")

        if projection_key is not None:
            _check_str(projection_key, "projection_key", allow_empty=True)
        if sketch_key is not None:
            _check_str(sketch_key, "sketch_key", allow_empty=True)
        if owner_key is not None:
            _check_str(owner_key, "owner_key", allow_empty=True)

        self._projection_key = projection_key if projection_key else None
        self._sketch_key = sketch_key if sketch_key else None
        self._owner_key = owner_key if owner_key else None
        self._dirty = False

        cfg = ChronosLearnConfigC()
        rc_init = self._lib.chronos_learn_config_init_default(ctypes.byref(cfg))
        self._check("chronos_learn_config_init_default", rc_init)
        cfg.tier_kind = tier_lookup[tier_key]
        cfg.d_raw = int(d_raw)
        cfg.d_model = int(d_model)
        if max_hot_slots > 0:
            cfg.max_hot_slots = int(max_hot_slots)
        if max_cold_records > 0:
            cfg.max_cold_records = int(max_cold_records)
        if max_cold_bytes > 0:
            cfg.max_cold_bytes = int(max_cold_bytes)

        proj_b = _check_str(self._projection_key, "projection_key") if self._projection_key else None
        sketch_b = _check_str(self._sketch_key, "sketch_key") if self._sketch_key else None
        owner_b = _check_str(self._owner_key, "owner_key") if self._owner_key else None
        v9rk_b = _check_str(self._v9rk_path, "v9rk_path") if self._v9rk_path else None
        state_b = _check_str(str(self._state_dir), "state_dir") if self._state_dir is not None else None

        cfg.state_dir_optional_utf8 = state_b
        cfg.v9rk_path_optional_utf8 = v9rk_b
        cfg.projection_key_utf8 = proj_b
        cfg.sketch_key_utf8 = sketch_b
        cfg.owner_key_utf8 = owner_b

        sess = ctypes.c_void_p()
        rc = self._lib.chronos_learn_session_create(ctypes.byref(cfg), ctypes.byref(sess))
        if rc != 0 or not sess.value:
            self._check("chronos_learn_session_create", rc if rc != 0 else -2)
        self._handle = sess

        try:
            self.set_capsule_format(self._capsule_format)
            self.configure_cold_paging(enable_paged_v2=enable_paged_cold, max_lru_pages=max_lru_pages)
            info = self.get_info()
            self._generation_id = int(info.get("current_generation_id", 0))
        except BaseException:
            self.close()
            raise

    @property
    def library_path(self) -> Path:
        return self._lib_path

    @property
    def capsule_format(self) -> int:
        return self._capsule_format

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def handle(self) -> ctypes.c_void_p:
        if self._closed or self._handle is None:
            raise ChronosLearnError("handle", -2, "ChronosLearn session is closed")
        return self._handle

    def _check(self, op: str, rc: int) -> None:
        if rc != 0:
            raw = self._lib.chronos_learn_last_error()
            detail = raw.decode("utf-8", errors="replace") if raw else ""
            raise ChronosLearnError(op, int(rc), detail)

    def abi_version(self) -> int:
        return int(self._lib.chronos_learn_abi_version())

    def get_info(self) -> dict[str, Any]:
        info = ChronosLearnSessionInfoC()
        info.struct_size = ctypes.sizeof(info)
        info.contract_version = CHRONOS_LEARN_ABI_VERSION
        rc = self._lib.chronos_learn_session_get_info(self.handle, ctypes.byref(info))
        self._check("chronos_learn_session_get_info", rc)
        return {
            "d_raw": int(info.d_raw),
            "d_model": int(info.d_model),
            "max_hot_slots": int(info.max_hot_slots),
            "active_slot_count": int(info.active_slot_count),
            "cold_record_count": int(info.cold_record_count),
            "cold_neural_trace_count": int(info.cold_neural_trace_count),
            "hindsight_episodic_count": int(info.hindsight_episodic_count),
            "hindsight_capsule_count": int(info.hindsight_capsule_count),
            "has_v9rk_bridge": bool(info.has_v9rk_bridge),
            "v9rk_d_em": int(info.v9rk_d_em),
            "current_generation_id": int(info.current_generation_id),
            "hot_bundle_schema_version": int(info.hot_bundle_schema_version),
            "cold_bundle_schema_version": int(info.cold_bundle_schema_version),
            "autonomous_micro_swr_enabled": bool(info.autonomous_micro_swr_enabled),
            "hot_bundle_max_bytes": int(info.hot_bundle_max_bytes),
            "max_cold_bytes": int(info.max_cold_bytes),
            "hindsight_main_path_invocations": int(info.hindsight_main_path_invocations),
            "hindsight_main_path_hits": int(info.hindsight_main_path_hits),
            "hot_cognitive_digest": _decode_cstr(info.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(info.cold_records_digest),
        }

    def set_capsule_format(self, capsule_format: int) -> None:
        rc = self._lib.chronos_learn_set_capsule_format_v2(self.handle, int(capsule_format))
        self._check("chronos_learn_set_capsule_format_v2", rc)
        self._capsule_format = int(capsule_format)

    def configure_cold_paging(
        self,
        *,
        enable_paged_v2: bool = True,
        max_lru_pages: int = 32,
        reset_counters: bool = False,
    ) -> None:
        rc = self._lib.chronos_learn_configure_cold_paging_v2(
            self.handle,
            1 if enable_paged_v2 else 0,
            int(max_lru_pages),
            1 if reset_counters else 0,
        )
        self._check("chronos_learn_configure_cold_paging_v2", rc)

    def get_cold_paging_stats(self) -> dict[str, Any]:
        st = ChronosLearnColdPagingStatsV2C()
        st.struct_size = ctypes.sizeof(st)
        st.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        rc = self._lib.chronos_learn_get_cold_paging_stats_v2(self.handle, ctypes.byref(st))
        self._check("chronos_learn_get_cold_paging_stats_v2", rc)
        return {
            "paged_enabled": bool(st.paged_enabled),
            "paged_mounted": bool(st.paged_mounted),
            "total_pages": int(st.total_pages),
            "resident_dir_entries": int(st.resident_dir_entries),
            "lru_cached_pages": int(st.lru_cached_pages),
            "max_lru_pages": int(st.max_lru_pages),
            "resident_dir_ram_bytes": int(st.resident_dir_ram_bytes),
            "lru_cache_ram_bytes": int(st.lru_cache_ram_bytes),
            "pread_page_decrypts": int(st.pread_page_decrypts),
            "lru_cache_hits": int(st.lru_cache_hits),
            "sublinear_pages_skipped": int(st.sublinear_pages_skipped),
            "dirty_page_rewrites": int(st.dirty_page_rewrites),
            "full_cold_records_unpacked": int(st.full_cold_records_unpacked),
        }

    def load_v9rk_bridge(self, v9rk_path: str | Path) -> None:
        p = Path(v9rk_path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f".v9rk bridge not found: {p}")
        rc = self._lib.chronos_learn_load_v9rk_bridge(self.handle, _check_str(str(p), "v9rk_path"))
        self._check("chronos_learn_load_v9rk_bridge", rc)
        self._v9rk_path = str(p)

    def save_v9rk_bridge(self, v9rk_path: str | Path) -> None:
        p = Path(v9rk_path).expanduser().resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        rc = self._lib.chronos_learn_save_v9rk_bridge(self.handle, _check_str(str(p), "v9rk_path"))
        self._check("chronos_learn_save_v9rk_bridge", rc)
        self._v9rk_path = str(p)

    def self_set_invariant(
        self,
        entity_key: str,
        holder_key: str = "self",
        *,
        quantity: float = 1.0,
        confidence: float = 1.0,
    ) -> None:
        rc = self._lib.chronos_learn_self_set_invariant(
            self.handle,
            _check_str(entity_key, "entity_key"),
            _check_str(holder_key, "holder_key"),
            ctypes.c_float(float(quantity)),
            ctypes.c_float(float(confidence)),
        )
        self._check("chronos_learn_self_set_invariant", rc)
        self._dirty = True

    def self_query_invariant(self, entity_key: str, *, json_cap: int = 8192) -> dict[str, Any]:
        buf = ctypes.create_string_buffer(max(512, int(json_cap)))
        rc = self._lib.chronos_learn_self_query_invariant(
            self.handle,
            _check_str(entity_key, "entity_key"),
            buf,
            len(buf),
        )
        self._check("chronos_learn_self_query_invariant", rc)
        raw_text = buf.value.decode("utf-8", errors="replace").strip()
        return json.loads(raw_text) if raw_text else {}

    def self_set_intent(
        self,
        *,
        intent_id: str,
        trigger_condition: str,
        action_summary: str,
        now_utc_iso: str,
        horizon_minutes: float = 60.0,
    ) -> None:
        rc = self._lib.chronos_learn_self_set_intent(
            self.handle,
            _check_str(intent_id, "intent_id"),
            _check_str(trigger_condition, "trigger_condition"),
            _check_str(action_summary, "action_summary"),
            _check_str(now_utc_iso, "now_utc_iso"),
            ctypes.c_double(float(horizon_minutes)),
        )
        self._check("chronos_learn_self_set_intent", rc)
        self._dirty = True

    def hindsight_observe_transition(
        self,
        *,
        prev_spans: Sequence[str],
        action: str,
        next_spans: Sequence[str],
        step_idx: int,
        timestamp_utc: str | None = None,
        locus: str | None = None,
    ) -> dict[str, Any]:
        prev_b = [_check_str(str(s), "prev_span") for s in prev_spans]
        next_b = [_check_str(str(s), "next_span") for s in next_spans]
        prev_arr = (ctypes.c_char_p * len(prev_b))(*prev_b) if prev_b else None
        next_arr = (ctypes.c_char_p * len(next_b))(*next_b) if next_b else None
        ts_b = _check_str(timestamp_utc, "timestamp_utc") if timestamp_utc else None
        loc_b = _check_str(locus, "locus") if locus else None
        prog_c = ctypes.c_int32(0)
        cap_cnt_c = ctypes.c_int32(0)
        rc = self._lib.chronos_learn_hindsight_observe_transition(
            self.handle,
            prev_arr,
            len(prev_b),
            _check_str(action, "action"),
            next_arr,
            len(next_b),
            int(step_idx),
            ts_b,
            loc_b,
            ctypes.byref(prog_c),
            ctypes.byref(cap_cnt_c),
        )
        self._check("chronos_learn_hindsight_observe_transition", rc)
        self._dirty = True
        return {
            "progressing": bool(prog_c.value),
            "capsule_count": int(cap_cnt_c.value),
        }

    def hindsight_reset_session(self) -> None:
        rc = self._lib.chronos_learn_hindsight_reset_session(self.handle)
        self._check("chronos_learn_hindsight_reset_session", rc)
        self._dirty = True

    def hindsight_route(
        self,
        query_or_obs: str,
        *,
        limit: int = 4,
        json_cap: int = 16384,
    ) -> dict[str, Any]:
        buf = ctypes.create_string_buffer(max(1024, int(json_cap)))
        rc = self._lib.chronos_learn_hindsight_route(
            self.handle,
            _check_str(query_or_obs, "query_or_obs"),
            int(limit),
            buf,
            len(buf),
        )
        self._check("chronos_learn_hindsight_route", rc)
        raw_text = buf.value.decode("utf-8", errors="replace").strip()
        return json.loads(raw_text) if raw_text else {}

    def project_em_to_anchor(self, em_hidden: Sequence[float]) -> list[float]:
        info = self.get_info()
        d_model = int(info["d_model"])
        vec = _to_float_array(em_hidden, "em_hidden")
        if vec is None:
            raise ValueError("em_hidden must be non-empty")
        out_arr = (ctypes.c_float * d_model)()
        rc = self._lib.chronos_learn_project_em_to_anchor(
            self.handle, vec, len(vec), out_arr
        )
        self._check("chronos_learn_project_em_to_anchor", rc)
        return [float(out_arr[i]) for i in range(d_model)]

    def ingest_experience(
        self,
        *,
        source: str,
        observed_at_utc: str,
        topic: str,
        text: str,
        source_kind: int = SourceKind.OWNER_EXPLICIT,
        observation_kind: int = ObservationKind.STATE_HEAD,
        spatial_scope: int = SpatialScope.UNSPECIFIED,
        sensitivity: int = 0,
        valid_ttl_sec: int = 0,
        outcome_status: int = OutcomeStatus.UNSPECIFIED,
        archival_policy: int = ArchivalPolicy.DEFAULT,
        epistemic_precision: float = 1.0,
        ingested_at_utc: str | None = None,
        event_start_utc: str | None = None,
        event_end_utc: str | None = None,
        spatial_locus: str | None = None,
        modality: str | None = None,
        state_fingerprint: str | None = None,
        episode_id: str | None = None,
        fragment_idx: int = 0,
        byte_span_start: int = 0,
        byte_span_end: int | None = None,
        receipt_source: str | None = None,
        d_hidden: int = 0,
        n_tok: int = 0,
        e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
    ) -> dict[str, Any]:
        src_b = _check_str(source, "source")
        obs_b = _check_str(observed_at_utc, "observed_at_utc")
        top_b = _check_str(topic, "topic", allow_empty=True)
        txt_b = _check_str(text, "text", allow_empty=(e0_hidden is not None and hm_hidden is not None))
        ing_b = _check_str(ingested_at_utc, "ingested_at_utc") if ingested_at_utc else None
        est_b = _check_str(event_start_utc, "event_start_utc") if event_start_utc else None
        eed_b = _check_str(event_end_utc, "event_end_utc") if event_end_utc else None
        loc_b = _check_str(spatial_locus, "spatial_locus") if spatial_locus else None
        mod_b = _check_str(modality, "modality") if modality else None
        sfp_b = _check_str(state_fingerprint, "state_fingerprint") if state_fingerprint else None
        has_trailer = bool(
            int(n_tok)
            & (
                CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG
            )
        )
        e0_spec = _expected_packed_float_len(int(d_hidden), int(n_tok), is_e0=True) if (e0_hidden is not None and d_hidden > 0 and n_tok > 0) else None
        hm_spec = _expected_packed_float_len(int(d_hidden), int(n_tok), is_e0=False) if (hm_hidden is not None and d_hidden > 0 and n_tok > 0) else None
        e0_arr = _to_float_array(
            e0_hidden,
            "e0_hidden",
            allow_raw_trailer=has_trailer or isinstance(e0_hidden, ctypes.Array),
            expected_len=e0_spec[0] if e0_spec else None,
            finite_prefix_len=e0_spec[1] if e0_spec else None,
        )
        hm_arr = _to_float_array(
            hm_hidden,
            "hm_hidden",
            allow_raw_trailer=has_trailer or isinstance(hm_hidden, ctypes.Array),
            expected_len=hm_spec[0] if hm_spec else None,
            finite_prefix_len=hm_spec[1] if hm_spec else None,
        )

        if e0_arr is not None and hm_arr is not None:
            if d_hidden <= 0:
                if has_trailer:
                    raise ValueError("d_hidden must be > 0 when n_tok trailer flags are set")
                d_hidden = len(e0_arr)
            if n_tok <= 0:
                n_tok = 1

        exp = ChronosLearnExperienceV2C()
        exp.struct_size = ctypes.sizeof(exp)
        exp.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        exp.source_kind = int(source_kind)
        exp.observation_kind = int(observation_kind)
        exp.spatial_scope = int(spatial_scope)
        exp.sensitivity = int(sensitivity)
        exp.valid_ttl_sec = int(valid_ttl_sec)
        exp.outcome_status = int(outcome_status)
        exp.archival_policy = int(archival_policy)
        exp.d_hidden = int(d_hidden)
        exp.n_tok = int(n_tok)
        exp.epistemic_precision = float(epistemic_precision)
        exp.source_utf8 = src_b
        exp.observed_at_utc_utf8 = obs_b
        exp.ingested_at_utc_optional_utf8 = ing_b
        exp.event_start_utc_optional_utf8 = est_b
        exp.event_end_utc_optional_utf8 = eed_b
        exp.spatial_locus_optional_utf8 = loc_b
        exp.modality_optional_utf8 = mod_b
        exp.state_fingerprint_optional_utf8 = sfp_b
        exp.topic_utf8 = top_b
        exp.text_utf8 = txt_b
        exp.e0_hidden_optional = e0_arr
        exp.hm_hidden_optional = hm_arr
        if byte_span_end is None:
            byte_span_end = byte_span_start + len(txt_b) if episode_id else 0
        if any(v < 0 or v > 0xFFFFFFFF for v in (fragment_idx, byte_span_start, byte_span_end)):
            raise ValueError("fragment index and byte offsets must fit uint32")
        exp.episode_id_optional_utf8 = _check_str(episode_id, "episode_id") if episode_id is not None else None
        exp.fragment_idx = fragment_idx
        exp.byte_span_start = byte_span_start
        exp.byte_span_end = byte_span_end
        exp.receipt_source_optional_utf8 = _check_str(receipt_source, "receipt_source") if receipt_source is not None else None

        rec = ChronosLearnIngestReceiptC()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        rc = self._lib.chronos_learn_ingest_experience_v2(
            self.handle, ctypes.byref(exp), ctypes.byref(rec)
        )
        self._check("chronos_learn_ingest_experience_v2", rc)
        self._dirty = True
        return {
            "relation_to_prior": int(rec.relation_to_prior),
            "active_slot_count": int(rec.active_slot_count),
            "cold_record_count": int(rec.cold_record_count),
            "autonomous_swr_triggered": bool(rec.autonomous_swr_triggered),
            "origin_event_id": _decode_cstr(rec.origin_event_id),
            "hot_cognitive_digest": _decode_cstr(rec.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(rec.cold_records_digest),
        }

    def route_readout(
        self,
        query: str,
        *,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at_iso: str | None = None,
        known_at_iso: str | None = None,
        prior_tool_call: str | None = None,
        tool_observation: str | None = None,
        d_hidden: int = 0,
        query_n_tok: int = 0,
        query_modality_kind: int = 0,
        query_e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        capsule_cap: int = 65536,
        clean_chat_cap: int = 16384,
        slots_cap: int = 16,
    ) -> dict[str, Any]:
        q_b = _check_str(
            query,
            "query",
            allow_empty=(query_e0_hidden is not None and query_hm_hidden is not None),
        )
        val_b = _check_str(valid_at_iso, "valid_at_iso") if valid_at_iso else None
        knw_b = _check_str(known_at_iso, "known_at_iso") if known_at_iso else None
        ptc_b = _check_str(prior_tool_call, "prior_tool_call") if prior_tool_call else None
        tob_b = _check_str(tool_observation, "tool_observation") if tool_observation else None
        q_has_trailer = bool(
            int(query_n_tok)
            & (
                CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG
            )
        )
        qe0_spec = _expected_packed_float_len(int(d_hidden), int(query_n_tok), is_e0=True) if (query_e0_hidden is not None and d_hidden > 0 and query_n_tok > 0) else None
        qhm_spec = _expected_packed_float_len(int(d_hidden), int(query_n_tok), is_e0=False) if (query_hm_hidden is not None and d_hidden > 0 and query_n_tok > 0) else None
        qe0_arr = _to_float_array(
            query_e0_hidden,
            "query_e0_hidden",
            allow_raw_trailer=q_has_trailer or isinstance(query_e0_hidden, ctypes.Array),
            expected_len=qe0_spec[0] if qe0_spec else None,
            finite_prefix_len=qe0_spec[1] if qe0_spec else None,
        )
        qhm_arr = _to_float_array(
            query_hm_hidden,
            "query_hm_hidden",
            allow_raw_trailer=q_has_trailer or isinstance(query_hm_hidden, ctypes.Array),
            expected_len=qhm_spec[0] if qhm_spec else None,
            finite_prefix_len=qhm_spec[1] if qhm_spec else None,
        )

        if qe0_arr is not None and qhm_arr is not None:
            if d_hidden <= 0:
                if q_has_trailer:
                    raise ValueError("d_hidden must be > 0 when query_n_tok trailer flags are set")
                d_hidden = len(qe0_arr)
            if query_n_tok <= 0:
                query_n_tok = 1

        opts = ChronosLearnRouteOptionsV2C()
        opts.struct_size = ctypes.sizeof(opts)
        opts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        opts.route_mode = int(route_mode)
        opts.max_slots = int(max_slots)
        opts.neighbor_hops = int(neighbor_hops)
        opts.d_hidden = int(d_hidden)
        opts.query_n_tok = int(query_n_tok)
        opts.reserved0 = int(query_modality_kind) if (qe0_arr is not None and qhm_arr is not None) else 0
        opts.valid_at_iso_optional_utf8 = val_b
        opts.known_at_iso_optional_utf8 = knw_b
        opts.prior_tool_call_optional_utf8 = ptc_b
        opts.tool_observation_optional_utf8 = tob_b
        opts.query_e0_hidden_optional = qe0_arr
        opts.query_hm_hidden_optional = qhm_arr

        cap_buf = ctypes.create_string_buffer(max(256, int(capsule_cap)))
        chat_buf = ctypes.create_string_buffer(max(256, int(clean_chat_cap)))
        slot_n = max(1, int(slots_cap))
        slots_arr = (ChronosLearnRoutedSlotV2C * slot_n)()
        for idx in range(slot_n):
            slots_arr[idx].struct_size = ctypes.sizeof(ChronosLearnRoutedSlotV2C)
            slots_arr[idx].contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        res = ChronosLearnReadoutResultC()
        res.struct_size = ctypes.sizeof(res)
        res.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        rc = self._lib.chronos_learn_route_readout_v2(
            self.handle,
            q_b,
            ctypes.byref(opts),
            cap_buf,
            len(cap_buf),
            chat_buf,
            len(chat_buf),
            slots_arr,
            slot_n,
            ctypes.byref(res),
        )
        self._check("chronos_learn_route_readout_v2", rc)
        routed_n = int(res.routed_slot_count)
        return {
            "capsule": cap_buf.value.decode("utf-8", errors="replace"),
            "clean_chat": chat_buf.value.decode("utf-8", errors="replace"),
            "routed_slot_count": routed_n,
            "capsule_format": self._capsule_format,
            "slots": _parse_routed_slots_v2(slots_arr, min(routed_n, slot_n)),
            "epistemic_single_observation": bool(res.epistemic_single_observation),
            "transient_coexistence": bool(res.transient_coexistence),
            "rehydrated_neural_trace_count": int(res.rehydrated_neural_trace_count),
            "capsule_sha256": _decode_cstr(res.capsule_sha256),
            "hot_cognitive_digest": _decode_cstr(res.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(res.cold_records_digest),
            "contains_secret_slot": bool(res.contains_secret_slot),
        }

    def route_federated(
        self,
        self_cabi: ChronosLearnCAbi | None,
        query: str,
        *,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at_iso: str | None = None,
        known_at_iso: str | None = None,
        d_hidden: int = 0,
        query_n_tok: int = 0,
        query_modality_kind: int = 0,
        query_e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        capsule_cap: int = 65536,
        slots_cap: int = 16,
    ) -> dict[str, Any]:
        q_b = _check_str(
            query,
            "query",
            allow_empty=(query_e0_hidden is not None and query_hm_hidden is not None),
        )
        val_b = _check_str(valid_at_iso, "valid_at_iso") if valid_at_iso else None
        knw_b = _check_str(known_at_iso, "known_at_iso") if known_at_iso else None
        q_has_trailer = bool(
            int(query_n_tok)
            & (
                CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG
            )
        )
        qe0_spec = (
            _expected_packed_float_len(int(d_hidden), int(query_n_tok), is_e0=True)
            if (query_e0_hidden is not None and d_hidden > 0 and query_n_tok > 0)
            else None
        )
        qhm_spec = (
            _expected_packed_float_len(int(d_hidden), int(query_n_tok), is_e0=False)
            if (query_hm_hidden is not None and d_hidden > 0 and query_n_tok > 0)
            else None
        )
        qe0_arr = _to_float_array(
            query_e0_hidden,
            "query_e0_hidden",
            allow_raw_trailer=q_has_trailer or isinstance(query_e0_hidden, ctypes.Array),
            expected_len=qe0_spec[0] if qe0_spec else None,
            finite_prefix_len=qe0_spec[1] if qe0_spec else None,
        )
        qhm_arr = _to_float_array(
            query_hm_hidden,
            "query_hm_hidden",
            allow_raw_trailer=q_has_trailer or isinstance(query_hm_hidden, ctypes.Array),
            expected_len=qhm_spec[0] if qhm_spec else None,
            finite_prefix_len=qhm_spec[1] if qhm_spec else None,
        )
        if qe0_arr is not None and qhm_arr is not None:
            if d_hidden <= 0:
                if q_has_trailer:
                    raise ValueError("d_hidden must be > 0 when query_n_tok trailer flags are set")
                d_hidden = len(qe0_arr)
            if query_n_tok <= 0:
                query_n_tok = 1
        opts = ChronosLearnRouteOptionsV2C()
        opts.struct_size = ctypes.sizeof(opts)
        opts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        opts.route_mode = int(route_mode)
        opts.max_slots = int(max_slots)
        opts.neighbor_hops = int(neighbor_hops)
        opts.d_hidden = int(d_hidden)
        opts.query_n_tok = int(query_n_tok)
        opts.reserved0 = int(query_modality_kind) if (qe0_arr is not None and qhm_arr is not None) else 0
        opts.valid_at_iso_optional_utf8 = val_b
        opts.known_at_iso_optional_utf8 = knw_b
        opts.query_e0_hidden_optional = qe0_arr
        opts.query_hm_hidden_optional = qhm_arr

        cap_buf = ctypes.create_string_buffer(max(256, int(capsule_cap)))
        slot_n = max(1, int(slots_cap))
        slots_arr = (ChronosLearnRoutedSlotV2C * slot_n)()
        for idx in range(slot_n):
            slots_arr[idx].struct_size = ctypes.sizeof(ChronosLearnRoutedSlotV2C)
            slots_arr[idx].contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        res = ChronosLearnFederatedResultV2C()
        res.struct_size = ctypes.sizeof(res)
        res.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        self_ptr = self_cabi.handle if self_cabi is not None else None
        rc = self._lib.chronos_learn_route_federated_v2(
            self.handle,
            self_ptr,
            q_b,
            ctypes.byref(opts),
            cap_buf,
            len(cap_buf),
            slots_arr,
            slot_n,
            ctypes.byref(res),
        )
        self._check("chronos_learn_route_federated_v2", rc)
        routed_n = int(res.routed_slot_count)
        return {
            "capsule": cap_buf.value.decode("utf-8", errors="replace"),
            "routed_slot_count": routed_n,
            "world_slot_count": int(res.world_slot_count),
            "self_slot_count": int(res.self_slot_count),
            "self_override_active": bool(res.self_override_active),
            "slots": _parse_routed_slots_v2(slots_arr, min(routed_n, slot_n)),
            "capsule_sha256": _decode_cstr(res.capsule_sha256),
            "world_hot_digest": _decode_cstr(res.world_hot_digest),
            "world_cold_digest": _decode_cstr(res.world_cold_digest),
            "self_hot_digest": _decode_cstr(res.self_hot_digest),
            "self_cold_digest": _decode_cstr(res.self_cold_digest),
            "contains_secret_slot": bool(res.contains_secret_slot),
        }

    def introspect(
        self,
        *,
        source_filter: str | None = None,
        include_cold: bool = True,
        limit: int = 64,
        offset: int = 0,
        json_cap: int = 262144,
    ) -> dict[str, Any]:
        src_b = _check_str(source_filter, "source_filter") if source_filter else None
        buf = ctypes.create_string_buffer(max(4096, int(json_cap)))
        rc = self._lib.chronos_learn_introspect(
            self.handle,
            src_b,
            1 if include_cold else 0,
            int(limit),
            int(offset),
            buf,
            len(buf),
        )
        self._check("chronos_learn_introspect", rc)
        raw_text = buf.value.decode("utf-8", errors="replace").strip()
        payload = json.loads(raw_text) if raw_text else {}
        return {
            "snapshot": payload,
            "info": self.get_info(),
            "cold_paging": self.get_cold_paging_stats(),
        }

    def purge_records(
        self,
        *,
        origin_event_id: str | None = None,
        topic_exact: str | None = None,
        source_exact: str | None = None,
        observed_start_utc_ms: int = -1,
        observed_end_utc_ms: int = -1,
        scope: int = PurgeScope.AUTO,
        record_tombstones: bool = True,
        prune_unleased_old_generations: bool = True,
        state_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        oid_b = _check_str(origin_event_id, "origin_event_id") if origin_event_id else None
        top_b = _check_str(topic_exact, "topic_exact") if topic_exact else None
        src_b = _check_str(source_exact, "source_exact") if source_exact else None
        eff_dir = state_dir if state_dir is not None else self._state_dir
        dir_b = _check_str(str(Path(eff_dir).expanduser()), "state_dir") if eff_dir is not None else None

        req = ChronosLearnPurgeRequestV2C()
        req.struct_size = ctypes.sizeof(req)
        req.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        req.observed_start_utc_ms = int(observed_start_utc_ms)
        req.observed_end_utc_ms = int(observed_end_utc_ms)
        req.scope = int(scope)
        req.record_tombstones = 1 if record_tombstones else 0
        req.prune_unleased_old_generations = 1 if prune_unleased_old_generations else 0
        req.origin_event_id_optional_utf8 = oid_b
        req.topic_exact_optional_utf8 = top_b
        req.source_exact_optional_utf8 = src_b
        req.state_dir_optional_utf8 = dir_b

        rec = ChronosLearnPurgeReceiptV2C()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        rc = self._lib.chronos_learn_purge_records_v2(
            self.handle, ctypes.byref(req), ctypes.byref(rec)
        )
        self._check("chronos_learn_purge_records_v2", rc)
        if rec.committed_generation_id > 0:
            self._generation_id = int(rec.committed_generation_id)
            self._dirty = False
        else:
            self._dirty = True
        return {
            "purged_hot_slots": int(rec.purged_hot_slots),
            "purged_pending_slots": int(rec.purged_pending_slots),
            "purged_cold_records": int(rec.purged_cold_records),
            "purged_hindsight_records": int(rec.purged_hindsight_records),
            "purged_omega_records": int(rec.purged_omega_records),
            "dirty_cold_pages_rewritten": int(rec.dirty_cold_pages_rewritten),
            "tombstones_recorded": int(rec.tombstones_recorded),
            "committed_generation_id": int(rec.committed_generation_id),
            "old_generation_files_unlinked": int(rec.old_generation_files_unlinked),
            "hot_bytes": int(rec.hot_bytes),
            "cold_bytes": int(rec.cold_bytes),
            "hot_sha256": _decode_cstr(rec.hot_sha256),
            "cold_sha256": _decode_cstr(rec.cold_sha256),
            "hot_cognitive_digest": _decode_cstr(rec.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(rec.cold_records_digest),
        }

    def save_generation(
        self,
        state_dir: str | Path | None = None,
        generation_id: int | None = None,
    ) -> dict[str, Any]:
        target = Path(state_dir).expanduser() if state_dir is not None else self._state_dir
        if target is None:
            raise ValueError("state_dir is required to save a generation")
        target.mkdir(parents=True, exist_ok=True)
        gen = int(generation_id) if generation_id is not None else (self._generation_id + 1)
        rec = ChronosLearnPersistenceReceiptC()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        rc = self._lib.chronos_learn_save_generation(
            self.handle, _check_str(str(target), "state_dir"), gen, ctypes.byref(rec)
        )
        self._check("chronos_learn_save_generation", rc)
        self._state_dir = target
        self._generation_id = int(rec.generation_id)
        self._dirty = False
        return {
            "generation_id": int(rec.generation_id),
            "hot_schema_version": int(rec.hot_schema_version),
            "rolled_back": bool(rec.rolled_back),
            "hot_bytes": int(rec.hot_bytes),
            "cold_bytes": int(rec.cold_bytes),
            "hot_sha256": _decode_cstr(rec.hot_sha256),
            "cold_sha256": _decode_cstr(rec.cold_sha256),
        }

    def load_hot_bundle_readonly(self, hot_bundle_path: str | Path) -> str:
        """Load a V9HX hot bundle (v2 sparse/dense or legacy v1 3.10 MiB) read-only."""
        p = Path(hot_bundle_path).expanduser()
        sha_buf = ctypes.create_string_buffer(65)
        rc = self._lib.chronos_learn_load_hot_bundle_readonly(
            self.handle,
            _check_str(str(p), "hot_bundle_path"),
            sha_buf,
        )
        self._check("chronos_learn_load_hot_bundle_readonly", rc)
        self._dirty = True
        return sha_buf.value.decode("utf-8", errors="replace")

    def load_generation(
        self,
        state_dir: str | Path | None = None,
        *,
        allow_rollback: bool = False,
    ) -> dict[str, Any]:
        target = Path(state_dir).expanduser() if state_dir is not None else self._state_dir
        if target is None:
            raise ValueError("state_dir is required to load a generation")
        rec = ChronosLearnPersistenceReceiptC()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        rc = self._lib.chronos_learn_load_generation(
            self.handle,
            _check_str(str(target), "state_dir"),
            1 if allow_rollback else 0,
            ctypes.byref(rec),
        )
        self._check("chronos_learn_load_generation", rc)
        self._state_dir = target
        self._generation_id = int(rec.generation_id)
        self._dirty = False
        return {
            "generation_id": int(rec.generation_id),
            "hot_schema_version": int(rec.hot_schema_version),
            "rolled_back": bool(rec.rolled_back),
            "hot_bytes": int(rec.hot_bytes),
            "cold_bytes": int(rec.cold_bytes),
            "hot_sha256": _decode_cstr(rec.hot_sha256),
            "cold_sha256": _decode_cstr(rec.cold_sha256),
        }

    def replay(
        self,
        *,
        clue: str | None = None,
        now_utc_iso: str,
        phase_level: int = 1,
    ) -> dict[str, Any]:
        clue_b = _check_str(clue, "clue") if clue else None
        now_b = _check_str(now_utc_iso, "now_utc_iso")
        rec = ChronosLearnReplayReceiptC()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        rc = self._lib.chronos_learn_replay(
            self.handle, clue_b, now_b, int(phase_level), ctypes.byref(rec)
        )
        self._check("chronos_learn_replay", rc)
        self._dirty = True
        return {
            "reinterpreted_cold_count": int(rec.reinterpreted_cold_count),
            "consolidated_slot_count": int(rec.consolidated_slot_count),
            "phase_level": int(rec.phase_level),
            "hot_cognitive_digest": _decode_cstr(rec.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(rec.cold_records_digest),
        }

    def replay_reembed(
        self,
        *,
        max_reembed_records: int,
        callback_d_vec: int,
        embed_fn: Callable[
            [list[str], list[str], list[str], list[str], int],
            tuple[Sequence[Sequence[float]], Sequence[Sequence[float]]],
        ]
        | None,
        clue: str | None = None,
        now_utc_iso: str | None = None,
        idle_phase_level: int = 1,
    ) -> dict[str, Any]:
        clue_b = _check_str(clue, "clue") if clue else None
        now_b = _check_str(now_utc_iso, "now_utc_iso") if now_utc_iso else None
        callback_exc: list[BaseException] = []

        if embed_fn is not None:
            def _trampoline(
                _user_ctx: Any,
                count: int,
                oids_p: Any,
                srcs_p: Any,
                tops_p: Any,
                txts_p: Any,
                d_vec: int,
                e0_out: Any,
                hm_out: Any,
            ) -> int:
                try:
                    oids = [oids_p[i].decode("utf-8", errors="replace") if oids_p[i] else "" for i in range(count)]
                    srcs = [srcs_p[i].decode("utf-8", errors="replace") if srcs_p[i] else "" for i in range(count)]
                    tops = [tops_p[i].decode("utf-8", errors="replace") if tops_p[i] else "" for i in range(count)]
                    txts = [txts_p[i].decode("utf-8", errors="replace") if txts_p[i] else "" for i in range(count)]
                    e0_batch, hm_batch = embed_fn(oids, srcs, tops, txts, int(d_vec))
                    if len(e0_batch) != count or len(hm_batch) != count:
                        return -22
                    row_bytes = d_vec * ctypes.sizeof(ctypes.c_float)
                    e0_base_addr = ctypes.addressof(e0_out.contents)
                    hm_base_addr = ctypes.addressof(hm_out.contents)
                    for i in range(count):
                        row_e0 = e0_batch[i]
                        row_hm = hm_batch[i]
                        if isinstance(row_e0, (bytes, bytearray, memoryview)):
                            b_e0 = bytes(row_e0)
                            if len(b_e0) != row_bytes:
                                return -22
                            ctypes.memmove(e0_base_addr + i * row_bytes, b_e0, row_bytes)
                        elif hasattr(row_e0, "dtype") and hasattr(row_e0, "tobytes"):
                            if len(row_e0) != d_vec:
                                return -22
                            b_e0 = (row_e0 if str(row_e0.dtype) == "float32" else row_e0.astype("float32")).tobytes()
                            ctypes.memmove(e0_base_addr + i * row_bytes, b_e0, row_bytes)
                        else:
                            if len(row_e0) != d_vec:
                                return -22
                            base = i * d_vec
                            for j in range(d_vec):
                                e0_out[base + j] = float(row_e0[j])
                        if isinstance(row_hm, (bytes, bytearray, memoryview)):
                            b_hm = bytes(row_hm)
                            if len(b_hm) != row_bytes:
                                return -22
                            ctypes.memmove(hm_base_addr + i * row_bytes, b_hm, row_bytes)
                        elif hasattr(row_hm, "dtype") and hasattr(row_hm, "tobytes"):
                            if len(row_hm) != d_vec:
                                return -22
                            b_hm = (row_hm if str(row_hm.dtype) == "float32" else row_hm.astype("float32")).tobytes()
                            ctypes.memmove(hm_base_addr + i * row_bytes, b_hm, row_bytes)
                        else:
                            if len(row_hm) != d_vec:
                                return -22
                            base = i * d_vec
                            for j in range(d_vec):
                                hm_out[base + j] = float(row_hm[j])
                    return 0
                except BaseException as exc:  # pragma: no cover
                    callback_exc.append(exc)
                    return -5

            c_cb = ChronosLearnReembedCallbackV2Fn(_trampoline)
        else:
            c_cb = ChronosLearnReembedCallbackV2Fn(0)

        rec = ChronosLearnReembedReceiptV2C()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        rc = self._lib.chronos_learn_replay_reembed_v2(
            self.handle,
            int(max_reembed_records),
            int(callback_d_vec),
            c_cb,
            None,
            clue_b,
            now_b,
            int(idle_phase_level),
            ctypes.byref(rec),
        )
        if callback_exc:
            raise callback_exc[0]
        self._check("chronos_learn_replay_reembed_v2", rc)
        self._dirty = True
        return {
            "upgraded_hot_count": int(rec.upgraded_hot_count),
            "upgraded_cold_count": int(rec.upgraded_cold_count),
            "remaining_plane_a1_count": int(rec.remaining_plane_a1_count),
            "reinterpreted_cold_count": int(rec.reinterpreted_cold_count),
            "consolidated_slot_count": int(rec.consolidated_slot_count),
            "dirty_cold_pages_rewritten": int(rec.dirty_cold_pages_rewritten),
            "hot_cognitive_digest": _decode_cstr(rec.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(rec.cold_records_digest),
        }

    def merge_retained_branch(
        self,
        head_state_dir: str | Path,
        branch_state_dir: str | Path,
        target_merged_state_dir: str | Path,
    ) -> dict[str, Any]:
        rec = ChronosLearnMergeReceiptV2C()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        rc = self._lib.chronos_learn_zk_merge_retained_branch_v2(
            self.handle,
            _check_str(str(head_state_dir), "head_state_dir"),
            _check_str(str(branch_state_dir), "branch_state_dir"),
            _check_str(str(target_merged_state_dir), "target_merged_state_dir"),
            ctypes.byref(rec),
        )
        self._check("chronos_learn_zk_merge_retained_branch_v2", rc)
        return {
            "merged_generation_id": int(rec.merged_generation_id),
            "active_slot_count": int(rec.active_slot_count),
            "cold_record_count": int(rec.cold_record_count),
            "deduped_event_count": int(rec.deduped_event_count),
            "tombstone_suppressed_count": int(rec.tombstone_suppressed_count),
            "hot_bytes": int(rec.hot_bytes),
            "cold_bytes": int(rec.cold_bytes),
            "hot_sha256": _decode_cstr(rec.hot_sha256),
            "cold_sha256": _decode_cstr(rec.cold_sha256),
            "hot_cognitive_digest": _decode_cstr(rec.hot_cognitive_digest),
            "cold_records_digest": _decode_cstr(rec.cold_records_digest),
        }

    def verify_outbound_wire_json(self, wire_json: str) -> None:
        rc = self._lib.chronos_learn_zk_verify_outbound_wire_json(
            _check_str(wire_json, "wire_json")
        )
        self._check("chronos_learn_zk_verify_outbound_wire_json", rc)

    def export_relay_envelope(
        self,
        state_dir: str | Path | None = None,
        *,
        space_id: str | None = None,
        device_id: str | None = None,
        envelope_cap: int = 8 * 1024 * 1024,
    ) -> str:
        eff_dir = Path(state_dir).expanduser() if state_dir is not None else self._state_dir
        if eff_dir is None:
            raise ValueError("state_dir is required to export a relay envelope")
        buf = ctypes.create_string_buffer(max(4096, int(envelope_cap)))
        rc = self._lib.chronos_learn_zk_export_relay_envelope(
            self.handle,
            _check_str(str(eff_dir), "state_dir"),
            _check_str(space_id, "space_id") if space_id else None,
            _check_str(device_id, "device_id") if device_id else None,
            buf,
            len(buf),
        )
        self._check("chronos_learn_zk_export_relay_envelope", rc)
        return buf.value.decode("utf-8", errors="replace")

    def restore_relay_envelope(
        self,
        envelope_json: str,
        target_state_dir: str | Path,
        *,
        install_mode: int = 1,
    ) -> dict[str, Any]:
        target = Path(target_state_dir).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        rec = ChronosLearnPersistenceReceiptC()
        rec.struct_size = ctypes.sizeof(rec)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        rc = self._lib.chronos_learn_zk_restore_relay_envelope(
            self.handle,
            _check_str(envelope_json, "envelope_json"),
            _check_str(str(target), "target_state_dir"),
            int(install_mode),
            ctypes.byref(rec),
        )
        self._check("chronos_learn_zk_restore_relay_envelope", rc)
        self._state_dir = target
        self._generation_id = int(rec.generation_id)
        self._dirty = False
        return {
            "generation_id": int(rec.generation_id),
            "hot_schema_version": int(rec.hot_schema_version),
            "rolled_back": bool(rec.rolled_back),
            "hot_bytes": int(rec.hot_bytes),
            "cold_bytes": int(rec.cold_bytes),
            "hot_sha256": _decode_cstr(rec.hot_sha256),
            "cold_sha256": _decode_cstr(rec.cold_sha256),
        }

    @staticmethod
    def device_public_key(
        *,
        keystore_dir: str | Path | None = None,
        library: str | Path | None = None,
    ) -> str:
        lib_path = resolve_learn_library(library)
        dll_dir_handle = (
            os.add_dll_directory(str(lib_path.parent))
            if os.name == "nt" and hasattr(os, "add_dll_directory")
            else None
        )
        try:
            cdll = _bind_lib(ctypes.CDLL(str(lib_path)))
            ks_b = (
                _check_str(str(Path(keystore_dir).expanduser()), "keystore_dir")
                if keystore_dir is not None
                else None
            )
            buf = ctypes.create_string_buffer(128)
            rc = cdll.chronos_learn_device_get_or_create_pubkey(ks_b, buf, len(buf))
            if rc != 0:
                raw = cdll.chronos_learn_last_error()
                detail = raw.decode("utf-8", errors="replace") if raw else ""
                raise ChronosLearnError("chronos_learn_device_get_or_create_pubkey", int(rc), detail)
            return buf.value.decode("utf-8", errors="replace")
        finally:
            if dll_dir_handle is not None:
                dll_dir_handle.close()

    def export_portable_bundle(
        self,
        bundle_out_path: str | Path,
        *,
        state_dir: str | Path | None = None,
        passphrase: str | None = None,
        peer_pubkey: str | None = None,
    ) -> Path:
        if passphrase is not None:
            _check_str(passphrase, "passphrase", allow_empty=True)
        if peer_pubkey is not None:
            _check_str(peer_pubkey, "peer_pubkey", allow_empty=True)
        out_p = Path(bundle_out_path).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        eff_dir = Path(state_dir).expanduser() if state_dir is not None else self._state_dir
        if eff_dir is not None and self._dirty and (eff_dir / "generation_manifest.json").is_file():
            self.save_generation(state_dir=eff_dir)
        state_b = _check_str(str(eff_dir), "state_dir") if eff_dir is not None else None
        out_b = _check_str(str(out_p), "bundle_out_path")
        pass_b = _check_str(passphrase, "passphrase") if passphrase else None
        peer_b = _check_str(peer_pubkey, "peer_pubkey") if peer_pubkey else None
        rc = self._lib.chronos_learn_export_portable_bundle(
            self.handle,
            state_b,
            out_b,
            pass_b,
            peer_b,
        )
        self._check("chronos_learn_export_portable_bundle", rc)
        if eff_dir is not None:
            self._state_dir = eff_dir
            info = self.get_info()
            self._generation_id = max(self._generation_id, int(info.get("current_generation_id", 0)))
            self._dirty = False
        return out_p

    @staticmethod
    def import_portable_bundle(
        bundle_path: str | Path,
        target_state_dir: str | Path,
        *,
        passphrase: str | None = None,
        keystore_dir: str | Path | None = None,
        library: str | Path | None = None,
    ) -> dict[str, Any]:
        lib_path = resolve_learn_library(library)
        dll_dir_handle = (
            os.add_dll_directory(str(lib_path.parent))
            if os.name == "nt" and hasattr(os, "add_dll_directory")
            else None
        )
        try:
            cdll = _bind_lib(ctypes.CDLL(str(lib_path)))
            if passphrase is not None:
                _check_str(passphrase, "passphrase", allow_empty=True)
            bundle_b = _check_str(str(Path(bundle_path).expanduser()), "bundle_path")
            target_b = _check_str(str(Path(target_state_dir).expanduser()), "target_state_dir")
            pass_b = _check_str(passphrase, "passphrase") if passphrase else None
            ks_b = (
                _check_str(str(Path(keystore_dir).expanduser()), "keystore_dir")
                if keystore_dir is not None
                else None
            )
            rec = ChronosLearnPersistenceReceiptC()
            rec.struct_size = ctypes.sizeof(rec)
            rec.contract_version = CHRONOS_LEARN_ABI_VERSION
            rc = cdll.chronos_learn_import_portable_bundle(
                bundle_b,
                target_b,
                pass_b,
                ks_b,
                ctypes.byref(rec),
            )
            if rc != 0:
                raw = cdll.chronos_learn_last_error()
                detail = raw.decode("utf-8", errors="replace") if raw else ""
                raise ChronosLearnError("chronos_learn_import_portable_bundle", int(rc), detail)
            return {
                "generation_id": int(rec.generation_id),
                "hot_schema_version": int(rec.hot_schema_version),
                "rolled_back": bool(rec.rolled_back),
                "hot_bytes": int(rec.hot_bytes),
                "cold_bytes": int(rec.cold_bytes),
                "hot_sha256": _decode_cstr(rec.hot_sha256),
                "cold_sha256": _decode_cstr(rec.cold_sha256),
            }
        finally:
            if dll_dir_handle is not None:
                dll_dir_handle.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._handle is not None:
            try:
                self._lib.chronos_learn_session_destroy(self._handle)
            finally:
                self._handle = None
                self._arbiter_c_cb = None
                self._evict_c_cb = None

    def load_v9ek_fast_kernel(self, v9ek_path: str | Path) -> None:
        p = Path(v9ek_path).expanduser().resolve()
        rc = self._lib.chronos_learn_load_v9ek_fast_kernel_v3(
            self.handle,
            _check_str(str(p), "v9ek_path"),
        )
        self._check("chronos_learn_load_v9ek_fast_kernel_v3", rc)
        self._v9ek_path = str(p)

    def configure_em_cache(self, em_cache_dir: str | Path | None) -> None:
        spec = "em_cache:" if em_cache_dir is None else f"em_cache:{Path(em_cache_dir).expanduser()}"
        rc = self._lib.chronos_learn_load_v9ek_fast_kernel_v3(
            self.handle,
            _check_str(spec, "em_cache_dir"),
        )
        self._check("chronos_learn_load_v9ek_fast_kernel_v3", rc)

    def set_latent_arbiter_callback(
        self,
        arbiter_fn: Callable[[list[dict[str, Any]], int, int, float, list[dict[str, int]], list[float]], tuple[int, list[dict[str, Any]]]] | None = None,
        purge_evict_fn: Callable[[str], None] | None = None,
        *,
        tau_ambig: float = 0.42,
    ) -> None:
        arb_c: Any = None
        ev_c: Any = None
        if arbiter_fn is not None:
            @ChronosLearnLatentArbiterCallbackV3Fn
            def _arb_trampoline(
                _ctx: Any,
                cand_cnt: int,
                cands_ptr: Any,
                new_k: int,
                new_src_kind: int,
                new_prec: float,
                new_meta_ptr: Any,
                new_spans_ptr: Any,
                dec_out_ptr: Any,
            ) -> int:
                try:
                    cands: list[dict[str, Any]] = []
                    for i in range(int(cand_cnt)):
                        c = cands_ptr[i]
                        km = max(1, min(int(c.active_span_count), CHRONOS_LEARN_MAX_SPANS_V3))
                        metas = [
                            {
                                "role_op_proto": int(c.span_meta[j].role_op_proto),
                                "parent_span_idx": int(c.span_meta[j].parent_span_idx),
                                "salience_q8": int(c.span_meta[j].salience_q8),
                                "span_flags": int(c.span_meta[j].span_flags),
                                "byte_or_box_start": int(c.span_meta[j].byte_or_box_start),
                                "byte_or_box_end": int(c.span_meta[j].byte_or_box_end),
                            }
                            for j in range(km)
                        ]
                        cands.append(
                            {
                                "origin_event_id": _decode_cstr(c.origin_event_id),
                                "active_span_count": km,
                                "active_subspan_mask": int(c.active_subspan_mask),
                                "original_span_count": int(c.original_span_count),
                                "source_kind": int(c.source_kind),
                                "epistemic_precision": float(c.epistemic_precision),
                                "h_epistemic_tier1": float(c.h_epistemic_tier1),
                                "delta_valid_ms": int(c.delta_valid_ms),
                                "span_meta": metas,
                                "spans_z128": [
                                    float(c.spans_z128[idx]) for idx in range(km * CHRONOS_LEARN_SPAN_DIM_V3)
                                ],
                            }
                        )
                    nk = max(1, min(int(new_k), CHRONOS_LEARN_MAX_SPANS_V3))
                    n_meta = [
                        {
                            "role_op_proto": int(new_meta_ptr[j].role_op_proto),
                            "parent_span_idx": int(new_meta_ptr[j].parent_span_idx),
                            "salience_q8": int(new_meta_ptr[j].salience_q8),
                            "span_flags": int(new_meta_ptr[j].span_flags),
                            "byte_or_box_start": int(new_meta_ptr[j].byte_or_box_start),
                            "byte_or_box_end": int(new_meta_ptr[j].byte_or_box_end),
                        }
                        for j in range(nk)
                    ]
                    n_spans = [float(new_spans_ptr[idx]) for idx in range(nk * CHRONOS_LEARN_SPAN_DIM_V3)]
                    rc_py, decs = arbiter_fn(cands, nk, int(new_src_kind), float(new_prec), n_meta, n_spans)
                    if rc_py == 0:
                        for i in range(min(int(cand_cnt), len(decs))):
                            d = decs[i]
                            dec_out_ptr[i].arbiter_class = int(d.get("arbiter_class", 3))
                            dec_out_ptr[i].src_mask = int(d.get("src_mask", 0)) & 0xFFFF
                            dec_out_ptr[i].dst_mask = int(d.get("dst_mask", 0)) & 0xFFFF
                            dec_out_ptr[i].calibrated_confidence = float(d.get("calibrated_confidence", 0.5))
                            dec_out_ptr[i].generated_tokens = int(d.get("generated_tokens", 0))
                            dec_out_ptr[i].arbiter_model_fp64 = int(d.get("arbiter_model_fp64", 0)) & 0xFFFFFFFFFFFFFFFF
                    return int(rc_py)
                except BaseException:
                    return -5

            arb_c = _arb_trampoline

        if purge_evict_fn is not None:
            @ChronosLearnFastStateEvictCallbackV3Fn
            def _evict_trampoline(_ctx: Any, oid_ptr: bytes | None) -> None:
                try:
                    purge_evict_fn(_decode_cstr(oid_ptr))
                except BaseException:
                    pass

            ev_c = _evict_trampoline

        rc = self._lib.chronos_learn_set_latent_arbiter_callback_v3(
            self.handle,
            ctypes.cast(arb_c, ctypes.c_void_p) if arb_c is not None else None,
            ctypes.cast(ev_c, ctypes.c_void_p) if ev_c is not None else None,
            None,
            ctypes.c_float(float(tau_ambig)),
        )
        self._check("chronos_learn_set_latent_arbiter_callback_v3", rc)
        self._arbiter_c_cb = arb_c
        self._evict_c_cb = ev_c

    def query_unresolved_conflicts(
        self,
        *,
        now_utc_ms: int = -1,
        disturb_lambda: float = 0.08,
        limit: int = 32,
        offset: int = 0,
    ) -> dict[str, Any]:
        cap = max(1, int(limit))
        arr = (ChronosLearnUnresolvedConflictV3C * cap)()
        for i in range(cap):
            arr[i].struct_size = ctypes.sizeof(ChronosLearnUnresolvedConflictV3C)
            arr[i].contract_version = CHRONOS_LEARN_ABI_V3_VERSION
        tot = ctypes.c_int32(0)
        rc = self._lib.chronos_learn_query_unresolved_conflicts_v3(
            self.handle,
            ctypes.c_int64(int(now_utc_ms)),
            ctypes.c_float(float(disturb_lambda)),
            ctypes.c_int32(int(limit)),
            ctypes.c_int32(int(offset)),
            arr,
            ctypes.c_int32(cap),
            ctypes.byref(tot),
        )
        if rc < 0:
            self._check("chronos_learn_query_unresolved_conflicts_v3", rc)
        items: list[dict[str, Any]] = []
        for i in range(int(rc)):
            it = arr[i]
            items.append(
                {
                    "src_origin_event_id": _decode_cstr(it.src_origin_event_id),
                    "dst_origin_event_id": _decode_cstr(it.dst_origin_event_id),
                    "src_mask": int(it.src_mask),
                    "dst_mask": int(it.dst_mask),
                    "arbiter_tier": int(it.arbiter_tier),
                    "eig": float(it.eig),
                    "task_value": float(it.task_value),
                    "disturb_cost": float(it.disturb_cost),
                    "net_utility_u_ask": float(it.net_utility_u_ask),
                    "prior_entropy": float(it.prior_entropy),
                    "calibrated_confidence": float(it.calibrated_confidence),
                    "t_valid_eff_ms": int(it.t_valid_eff_ms),
                    "t_known_edge_ms": int(it.t_known_edge_ms),
                }
            )
        return {"total_unresolved": int(tot.value), "conflicts": items}

    def get_epistemic_telemetry(self, origin_event_id: str | None = None) -> dict[str, Any]:
        tel = ChronosLearnEpistemicTelemetryV3C()
        tel.struct_size = ctypes.sizeof(tel)
        tel.contract_version = CHRONOS_LEARN_ABI_V3_VERSION
        oid_b = _check_str(origin_event_id, "origin_event_id") if origin_event_id else None
        meta_arr = (ChronosSpanMetaV1C * CHRONOS_LEARN_MAX_SPANS_V3)() if oid_b else None
        spans_arr = (
            (ctypes.c_float * (CHRONOS_LEARN_MAX_SPANS_V3 * CHRONOS_LEARN_SPAN_DIM_V3))() if oid_b else None
        )
        act_mask = ctypes.c_uint16(0)
        rc = self._lib.chronos_learn_get_epistemic_telemetry_v3(
            self.handle,
            oid_b,
            ctypes.byref(tel),
            meta_arr,
            spans_arr,
            CHRONOS_LEARN_MAX_SPANS_V3 if oid_b else 0,
            ctypes.byref(act_mask) if oid_b else None,
        )
        if rc < 0:
            self._check("chronos_learn_get_epistemic_telemetry_v3", rc)
        out: dict[str, Any] = {
            "has_v9ek_fast_kernel": bool(tel.has_v9ek_fast_kernel),
            "tier2_deferred": int(tel.tier2_deferred),
            "v9ek_bytes": int(tel.v9ek_bytes),
            "tier1_fast_kernel_invocations": int(tel.tier1_fast_kernel_invocations),
            "tier2_latent_arbiter_invocations": int(tel.tier2_latent_arbiter_invocations),
            "tier2_deferred_count": int(tel.tier2_deferred_count),
            "tier2_generated_text_tokens": int(tel.tier2_generated_text_tokens),
            "partial_span_supersede_edges": int(tel.partial_span_supersede_edges),
            "hard_contradict_edges": int(tel.hard_contradict_edges),
            "scoped_exception_edges": int(tel.scoped_exception_edges),
            "unresolved_conflict_edges": int(tel.unresolved_conflict_edges),
            "capsule_subspan_redactions_applied": int(tel.capsule_subspan_redactions_applied),
            "external_untrusted_tier2_sync_triggers": int(tel.external_untrusted_tier2_sync_triggers),
            "external_untrusted_overwrite_leaks": int(tel.external_untrusted_overwrite_leaks),
            "tau_ambig": float(tel.tau_ambig),
            "last_max_h_epistemic": float(tel.last_max_h_epistemic),
        }
        if oid_b is not None and meta_arr is not None and spans_arr is not None:
            k_cnt = max(0, min(int(rc), CHRONOS_LEARN_MAX_SPANS_V3))
            out["span_count"] = k_cnt
            out["active_subspan_mask"] = int(act_mask.value)
            out["span_meta"] = [
                {
                    "role_op_proto": int(meta_arr[j].role_op_proto),
                    "parent_span_idx": int(meta_arr[j].parent_span_idx),
                    "salience_q8": int(meta_arr[j].salience_q8),
                    "span_flags": int(meta_arr[j].span_flags),
                    "byte_or_box_start": int(meta_arr[j].byte_or_box_start),
                    "byte_or_box_end": int(meta_arr[j].byte_or_box_end),
                }
                for j in range(k_cnt)
            ]
            out["spans_z128"] = [float(spans_arr[idx]) for idx in range(k_cnt * CHRONOS_LEARN_SPAN_DIM_V3)]
        return out

    def __enter__(self) -> ChronosLearnCAbi:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


ChronosLearnCABI = ChronosLearnCAbi
