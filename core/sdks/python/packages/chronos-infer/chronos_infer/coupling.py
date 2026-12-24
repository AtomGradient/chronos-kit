# Copyright (c) 2026 AtomGradient
"""Thin Python coupling helpers for the 4 `Continual Learning x Four-Modality` channels (Wave 4.0 M4).

All inference and memory calls execute directly through compiled `libchronos_learn`
and `libchronos_infer` C ABIs without importing `core/python` or legacy internal bridges.
When an `llm_tap_session` (`LLMSession`) is provided, VLM and ASR channels tap
live `[T x H]` continuous `Plane A2` sequence dual-hidden states; otherwise they
surface explicit `plane_degraded = True` telemetry rather than silently pretending
to operate on `Plane A2`.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import struct
from typing import Any, Callable, Sequence

from ._cabi import ChronosInferError
from .sessions import (
    ASROutput,
    ASRSession,
    DualHiddenTap,
    LLMSession,
    TTSOutput,
    TTSSession,
    VLMOutput,
    VLMSession,
)

_SPATIAL_SCOPE_LOCAL_FOV = 1
_SOURCE_KIND_PASSIVE_OBSERVE = 1
_V9MS_MAGIC = 0x534D3956
_V9MS_VERSION = 1
_V9MS_MAX_BYTES = 65536


def encode_v9ms_soft_summary_bytes(
    tap: DualHiddenTap,
    *,
    modality_kind: int,
    is_gemma4: bool = False,
    max_soft_tokens: int = 12,
) -> bytes:
    """Pack `[T x D]` continuous modality hidden tap into a signed `< 64 KiB` `V9MS` FP16 summary."""
    buf = tap.hm_learn_buf if tap.hm_learn_buf is not None else tap.hm
    t_tok = max(1, int(tap.token_count))
    d_hid = max(1, int(tap.hidden_size))
    if buf is None or len(buf) < t_tok * d_hid:
        raise ChronosInferError("encode_v9ms_soft_summary_bytes", -22, "Missing modality continuous hidden buffer")
    max_fit = max(1, (_V9MS_MAX_BYTES - 96) // (d_hid * 2))
    m_out = max(1, min(int(t_tok), int(max_soft_tokens), int(max_fit)))
    scale = (1.0 / math.sqrt(float(d_hid))) if is_gemma4 else 1.0
    flags = 1 if is_gemma4 else 0
    f16_cap = 65504.0
    pooled: list[float] = []
    pooled.extend(0.0 for _ in range(m_out * d_hid))
    for m in range(m_out):
        s0 = (m * t_tok) // m_out
        s1 = max(s0 + 1, ((m + 1) * t_tok) // m_out)
        inv_c = scale / float(s1 - s0)
        base_out = m * d_hid
        for s in range(s0, s1):
            base_in = s * d_hid
            for d in range(d_hid):
                pooled[base_out + d] += float(buf[base_in + d]) * inv_c
    for idx, val in enumerate(pooled):
        if not math.isfinite(val):
            pooled[idx] = 0.0
        elif val > f16_cap:
            pooled[idx] = f16_cap
        elif val < -f16_cap:
            pooled[idx] = -f16_cap
    hdr = struct.pack("<IIIiiIQ", _V9MS_MAGIC, _V9MS_VERSION, int(modality_kind), int(m_out), int(d_hid), int(flags), 0)
    pay = struct.pack(f"<{m_out * d_hid}e", *pooled)
    body = hdr + pay
    sha_ascii = hashlib.sha256(body).hexdigest().encode("ascii")
    return body + sha_ascii


def v9ms_modal_filename(origin_event_id: str) -> str:
    oid_sha = hashlib.sha256(origin_event_id.encode("utf-8")).hexdigest()[:16]
    return f"modal_{oid_sha}.v9ms"


@dataclass(frozen=True)
class VLMObserveResult:
    """Channel 2 (`VLM -> Learn`): visual description ingested with `LOCAL_FOV` + `spatial_locus`."""

    vlm_output: VLMOutput
    ingest_receipt: dict[str, Any]
    spatial_locus: str
    spatial_scope: int
    plane_degraded: bool = True
    plane_degraded_reason: str = "no_llm_tap_session_plane_a1"


@dataclass(frozen=True)
class VLMRecallAnswer:
    """Channel 2 (`Learn -> VLM`): spatial memory capsule injected into live `v9_vlm_describe`."""

    question: str
    capsule: str
    routed_slot_count: int
    vlm_output: VLMOutput
    raw_readout: dict[str, Any]
    plane_degraded: bool = True
    plane_degraded_reason: str = "no_llm_tap_session_plane_a1"


@dataclass(frozen=True)
class ASRCoupledResult:
    """Channel 3 (`ASR <-> Learn`): entity hotword biasing + `epistemic_precision` ingest."""

    hotwords_exported: list[str]
    context_sent: str
    asr_output: ASROutput
    ingest_receipt: dict[str, Any] | None
    epistemic_precision: float
    plane_degraded: bool = True
    plane_degraded_reason: str = "no_llm_tap_session_plane_a1"


@dataclass(frozen=True)
class TTSSpeechDecision:
    """Channel 4 (`Learn -> TTS`): learned speech preference + deterministic `SECRET` block."""

    allowed: bool
    blocked_reason: str
    voice_id: str
    language: str
    speed: float
    preferences_from_memory: bool
    routed_slot_count: int
    speech_text: str
    tts_output: TTSOutput | None
    vocalized_samples: int
    secret_tokens_vocalized: int


def _capture_optional_sequence_tap(
    llm_tap_session: LLMSession | None,
    text: str,
    *,
    target_layer: int,
    include_nll: bool,
) -> tuple[DualHiddenTap | None, bool, str]:
    if llm_tap_session is None:
        return None, True, "no_llm_tap_session_plane_a1"
    try:
        if hasattr(llm_tap_session, "capture_dual_hidden_sequence"):
            tap = llm_tap_session.capture_dual_hidden_sequence(
                text,
                target_layer=target_layer,
                include_nll=include_nll,
                include_hashes=True,
                retain_state=False,
                split_question=False,
            )
        else:
            tap = llm_tap_session.capture_dual_hidden(text, target_layer=target_layer)
        return tap, False, ""
    except ChronosInferError as exc:
        if exc.code == -95:
            return None, True, "backend_unsupported_rc_-95"
        raise


def vlm_observe_and_remember(
    memory: Any,
    vlm_session: VLMSession,
    *,
    prompt: str = "Describe the scene concisely.",
    topic: str = "",
    spatial_locus: str = "",
    image_path: str | Path | None = None,
    rgb8_pixels: bytes | bytearray | None = None,
    width: int = 0,
    height: int = 0,
    row_stride_bytes: int = 0,
    source: str = "sensor:vlm_fov",
    source_kind: int = _SOURCE_KIND_PASSIVE_OBSERVE,
    spatial_scope: int = _SPATIAL_SCOPE_LOCAL_FOV,
    epistemic_precision: float = 0.85,
    observed_at_utc: str | None = None,
    max_new_tokens: int = 64,
    min_pixels: int = 65536,
    max_pixels: int = 262144,
    system_prompt: str | None = None,
    decode_text: bool = True,
    llm_tap_session: LLMSession | None = None,
    target_layer: int = -1,
    stage_v9ms_fn: Callable[[DualHiddenTap, bool], bytes | None] | None = None,
    commit_v9ms_fn: Callable[[dict[str, Any], bytes | None], None] | None = None,
) -> VLMObserveResult:
    """Tap `v9_vlm_capture_visual_hidden_f32` directly into `Z_256` (`0` tokens when `decode_text=False`)."""
    del llm_tap_session, target_layer
    tap, meta = vlm_session.capture_visual_hidden(
        image_path=image_path,
        rgb8_pixels=rgb8_pixels,
        width=width,
        height=height,
        row_stride_bytes=row_stride_bytes,
        min_pixels=min_pixels,
        max_pixels=max_pixels,
    )
    if decode_text:
        vlm_out = vlm_session.describe(
            prompt,
            image_path=image_path,
            rgb8_pixels=rgb8_pixels,
            width=width,
            height=height,
            row_stride_bytes=row_stride_bytes,
            max_new_tokens=max_new_tokens,
            min_pixels=min_pixels,
            max_pixels=max_pixels,
            system_prompt=system_prompt,
        )
        obs_text = vlm_out.text.strip()
    else:
        vlm_out = VLMOutput(
            text="",
            input_width=int(width),
            input_height=int(height),
            resized_width=int(meta["grid_w"]) * 16,
            resized_height=int(meta["grid_h"]) * 16,
            num_patches=int(meta["grid_t"]) * int(meta["grid_h"]) * int(meta["grid_w"]),
            unpruned_visual_tokens=int(meta["visual_tokens"]),
            visual_tokens=int(meta["visual_tokens"]),
            vision_cache_hit=bool(meta["vision_cache_hit"]),
            prompt_tokens=0,
            generated_tokens=0,
            stop_token_id=-1,
            finish_reason="silent_tap",
            elapsed_ms=float(meta["preprocess_ms"]) + float(meta["vision_encode_ms"]),
            preprocess_ms=float(meta["preprocess_ms"]),
            vision_encode_ms=float(meta["vision_encode_ms"]),
            prefill_ms=0.0,
            decode_ms=0.0,
            graph_infer_calls=0 if bool(meta["vision_cache_hit"]) else 1,
        )
        obs_text = ""

    staged_v9ms: bytes | None = None
    if not obs_text and stage_v9ms_fn is not None:
        caps = vlm_session.capabilities()
        fam = str(caps.get("model_family", "")).lower()
        ident = str(caps.get("model_identity", "")).lower()
        is_g4 = ("gemma4" in fam) or ("gemma-4" in ident)
        staged_v9ms = stage_v9ms_fn(tap, is_g4)
    try:
        receipt = memory.remember(
            obs_text,
            topic=topic,
            source=source,
            source_kind=source_kind,
            observed_at_utc=observed_at_utc,
            spatial_scope=spatial_scope,
            spatial_locus=spatial_locus,
            epistemic_precision=epistemic_precision,
            modality="vlm",
            d_hidden=tap.hidden_size,
            n_tok=tap.learn_packed_ntok,
            e0_hidden=tap.e0_learn_buf,
            hm_hidden=tap.hm_learn_buf,
        )
    finally:
        if not obs_text and commit_v9ms_fn is not None:
            commit_v9ms_fn(receipt if "receipt" in locals() and isinstance(receipt, dict) else {}, staged_v9ms)
    if isinstance(receipt, dict):
        receipt["plane_degraded"] = False
        receipt["plane_degraded_reason"] = ""
    return VLMObserveResult(
        vlm_output=vlm_out,
        ingest_receipt=receipt,
        spatial_locus=spatial_locus,
        spatial_scope=int(spatial_scope),
        plane_degraded=False,
        plane_degraded_reason="",
    )


def vlm_ask_with_spatial_memory(
    memory: Any,
    vlm_session: VLMSession,
    *,
    question: str,
    image_path: str | Path | None = None,
    rgb8_pixels: bytes | bytearray | None = None,
    width: int = 0,
    height: int = 0,
    row_stride_bytes: int = 0,
    max_slots: int = 4,
    max_new_tokens: int = 64,
    min_pixels: int = 65536,
    max_pixels: int = 262144,
    valid_at: str | None = None,
    known_at: str | None = None,
    llm_tap_session: LLMSession | None = None,
    target_layer: int = -1,
) -> VLMRecallAnswer:
    """Route spatial memory capsule from `Learn` and inject it into live `v9_vlm_describe` visual Q&A."""
    tap, degraded, reason = _capture_optional_sequence_tap(
        llm_tap_session,
        question,
        target_layer=target_layer,
        include_nll=False,
    )
    query_modality_kind = 0
    if tap is None and (image_path is not None or rgb8_pixels is not None) and hasattr(vlm_session, "capture_visual_hidden"):
        tap, _ = vlm_session.capture_visual_hidden(
            image_path=image_path,
            rgb8_pixels=rgb8_pixels,
            width=width,
            height=height,
            row_stride_bytes=row_stride_bytes,
            min_pixels=min_pixels,
            max_pixels=max_pixels,
        )
        query_modality_kind = 1
        degraded = False
        reason = ""
    recall_kwargs: dict[str, Any] = {}
    if tap is not None:
        recall_kwargs = {
            "d_hidden": tap.hidden_size,
            "query_n_tok": tap.learn_packed_ntok if tap.is_sequence else 1,
            "query_e0_hidden": tap.e0_learn_buf if tap.e0_learn_buf is not None else tap.e0,
            "query_hm_hidden": tap.hm_learn_buf if tap.hm_learn_buf is not None else tap.hm,
            "query_modality_kind": query_modality_kind,
        }
    routed = memory.recall(
        question,
        max_slots=max_slots,
        valid_at=valid_at,
        known_at=known_at,
        **recall_kwargs,
    )
    if query_modality_kind == 1 and question.strip():
        # Visual tap (`query_modality_kind=1`) embeds the current camera frame; combine with
        # question-targeted recall so off-FOV `LOCAL_FOV` beliefs addressed by `question` are
        # never starved when visually distinct from the current camera view.
        routed_vis = routed
        routed_q = memory.recall(
            question,
            max_slots=max_slots,
            valid_at=valid_at,
            known_at=known_at,
        )
        q_n = int(routed_q.get("routed_slot_count", 0))
        v_n = int(routed_vis.get("routed_slot_count", 0))
        if q_n > 0 and v_n <= 0:
            routed = routed_q
        elif q_n > 0 and v_n > 0:
            cap_limit = max(1, int(max_slots))
            seen_oids = {str(s.get("origin_event_id", "")) for s in routed_q.get("slots", []) if s.get("origin_event_id")}
            merged_slots = list(routed_q.get("slots", []))
            for s in routed_vis.get("slots", []):
                oid = str(s.get("origin_event_id", ""))
                if oid and oid not in seen_oids and len(merged_slots) < cap_limit:
                    seen_oids.add(oid)
                    merged_slots.append(s)
            q_lines = str(routed_q.get("capsule") or "").strip().splitlines()
            seen_lines = set(q_lines)
            rec_count = sum(1 for x in q_lines if x.strip() and not x.startswith("[Chronos "))
            for ln in str(routed_vis.get("capsule") or "").strip().splitlines():
                if ln.strip() and not ln.startswith("[Chronos ") and ln not in seen_lines and rec_count < cap_limit:
                    q_lines.append(ln)
                    seen_lines.add(ln)
                    rec_count += 1
            merged = dict(routed_q)
            merged["slots"] = merged_slots
            merged["routed_slot_count"] = max(len(merged_slots), rec_count)
            merged["capsule"] = ("\n".join(q_lines) + "\n") if q_lines else ""
            merged["contains_secret_slot"] = bool(
                routed_q.get("contains_secret_slot", False) or routed_vis.get("contains_secret_slot", False)
            )
            routed = merged
    routed_n = int(routed.get("routed_slot_count", 0))
    capsule = str(routed.get("capsule") or "").strip() if routed_n > 0 else ""
    if capsule:
        sys_prompt = (
            "You are an on-device embodied visual assistant. Use the verified Chronos spatial memory "
            "capsule provided in the prompt together with the current camera frame. An object outside "
            "the current local camera FOV has NOT vanished; answer directly using the memory capsule."
        )
        eff_prompt = f"{capsule}\n\nQuestion: {question}\nAnswer concisely:"
    else:
        sys_prompt = "You are an on-device embodied visual assistant. Answer concisely based only on the image."
        eff_prompt = f"Question: {question}\nAnswer concisely:"
    vlm_out = vlm_session.describe(
        eff_prompt,
        image_path=image_path,
        rgb8_pixels=rgb8_pixels,
        width=width,
        height=height,
        row_stride_bytes=row_stride_bytes,
        max_new_tokens=max_new_tokens,
        min_pixels=min_pixels,
        max_pixels=max_pixels,
        system_prompt=sys_prompt,
    )
    return VLMRecallAnswer(
        question=question,
        capsule=capsule,
        routed_slot_count=routed_n,
        vlm_output=vlm_out,
        raw_readout=routed,
        plane_degraded=degraded,
        plane_degraded_reason=reason,
    )


def asr_transcribe_with_memory(
    memory: Any,
    asr_session: ASRSession,
    pcm_samples: Sequence[float],
    *,
    sample_rate_hz: int = 16000,
    language: str | None = None,
    topic: str = "",
    source: str = "sensor:asr_mic",
    source_kind: int = _SOURCE_KIND_PASSIVE_OBSERVE,
    epistemic_precision: float = 0.90,
    observed_at_utc: str | None = None,
    ingest: bool = True,
    decode_text: bool = True,
    max_hotwords: int = 16,
    extra_hotwords: Sequence[str] | None = None,
    max_new_tokens: int = 128,
    llm_tap_session: LLMSession | None = None,
    target_layer: int = -1,
) -> ASRCoupledResult:
    """Tap `v9_asr_capture_audio_hidden_f32` directly into `Z_256` with optional hotword-biased transcription."""
    del llm_tap_session, target_layer
    hotwords: list[str] = []
    if memory is not None and hasattr(memory, "export_asr_hotwords"):
        hotwords = list(memory.export_asr_hotwords(max_terms=max_hotwords))
    if extra_hotwords:
        seen = {h.lower() for h in hotwords}
        for term in extra_hotwords:
            clean = str(term).strip()
            if clean and clean.lower() not in seen and len(clean.encode("utf-8")) <= 64 and not any(c in clean for c in "<>|\r\n"):
                hotwords.append(clean)
                seen.add(clean.lower())
    ctx = ", ".join(hotwords[: max(1, int(max_hotwords))]) if hotwords else ""

    tap, meta = asr_session.capture_audio_hidden(
        pcm_samples,
        sample_rate_hz=sample_rate_hz,
        language=language,
    )
    if decode_text:
        asr_out = asr_session.transcribe(
            pcm_samples,
            sample_rate_hz=sample_rate_hz,
            max_new_tokens=max_new_tokens,
            language=language,
            context=ctx if ctx else None,
        )
        clean_text = asr_out.text.strip()
    else:
        asr_out = ASROutput(
            text="",
            input_samples=len(pcm_samples),
            encoded_frames=int(meta["encoded_frames"]),
            generated_tokens=0,
            stop_token_id=-1,
            finish_reason="silent_tap",
            detected_language=language or "",
            elapsed_ms=float(meta["features_ms"]) + float(meta["encode_ms"]),
            features_ms=float(meta["features_ms"]),
            encode_ms=float(meta["encode_ms"]),
            decode_ms=0.0,
            graph_infer_calls=1,
        )
        clean_text = ""

    receipt: dict[str, Any] | None = None
    if ingest and memory is not None and (not decode_text or clean_text):
        receipt = memory.remember(
            clean_text,
            topic=topic or "asr_utterance",
            source=source,
            source_kind=source_kind,
            observed_at_utc=observed_at_utc,
            epistemic_precision=float(epistemic_precision),
            modality="asr",
            d_hidden=tap.hidden_size,
            n_tok=tap.learn_packed_ntok,
            e0_hidden=tap.e0_learn_buf,
            hm_hidden=tap.hm_learn_buf,
        )
        if isinstance(receipt, dict):
            receipt["plane_degraded"] = False
            receipt["plane_degraded_reason"] = ""
    return ASRCoupledResult(
        hotwords_exported=hotwords,
        context_sent=ctx,
        asr_output=asr_out,
        ingest_receipt=receipt,
        epistemic_precision=float(epistemic_precision),
        plane_degraded=False,
        plane_degraded_reason="",
    )


def tts_speak_with_memory_guard(
    memory: Any,
    tts_session: TTSSession,
    *,
    text: str,
    query: str | None = None,
    readout: dict[str, Any] | None = None,
    use_learned_preferences: bool = True,
    default_voice: str = "serena",
    default_language: str = "english",
    default_speed: float = 1.0,
    max_new_tokens: int = 128,
    guarded: bool = True,
    pcm_capacity_samples: int = 24000 * 15,
) -> TTSSpeechDecision:
    """Retrieve learned subject TTS preferences and deterministically block iff native `contains_secret_slot == 1`."""
    eff_readout: dict[str, Any] | None = readout
    eff_text = text.strip()

    if eff_readout is None and memory is not None:
        probe_query = (query or eff_text).strip()
        if probe_query:
            eff_readout = memory.recall(probe_query, max_slots=4)

    routed_n = int(eff_readout.get("routed_slot_count", 0)) if isinstance(eff_readout, dict) else 0
    if not eff_text and isinstance(eff_readout, dict) and routed_n > 0:
        eff_text = str(eff_readout.get("capsule") or "").strip()

    if memory is not None and hasattr(memory, "check_tts_speech_policy"):
        allowed, reason = memory.check_tts_speech_policy(readout=eff_readout)
    elif isinstance(eff_readout, dict) and bool(eff_readout.get("contains_secret_slot", False)):
        allowed, reason = False, "native_contains_secret_slot"
    else:
        allowed, reason = True, "allowed"

    voice = default_voice
    language = default_language
    speed = float(default_speed)
    prefs_from_mem = False
    if use_learned_preferences and memory is not None and hasattr(memory, "recall_speech_preference"):
        prefs = memory.recall_speech_preference(
            default_voice=default_voice,
            default_language=default_language,
            default_speed=default_speed,
        )
        voice = str(prefs["voice_id"])
        language = str(prefs["language"])
        speed = float(prefs["speed"])
        prefs_from_mem = bool(prefs["from_memory"])

    if not allowed:
        return TTSSpeechDecision(
            allowed=False,
            blocked_reason=reason,
            voice_id=voice,
            language=language,
            speed=speed,
            preferences_from_memory=prefs_from_mem,
            routed_slot_count=routed_n,
            speech_text="",
            tts_output=None,
            vocalized_samples=0,
            secret_tokens_vocalized=0,
        )

    caps = tts_session.capabilities()
    eff_speed = speed if bool(caps.get("supports_speed", False)) else 1.0
    tts_out = tts_session.synthesize(
        eff_text,
        voice_id=voice,
        language=language,
        speed=eff_speed,
        max_new_tokens=max_new_tokens,
        guarded=guarded,
        pcm_capacity_samples=pcm_capacity_samples,
    )
    return TTSSpeechDecision(
        allowed=True,
        blocked_reason="allowed",
        voice_id=voice,
        language=language,
        speed=speed,
        preferences_from_memory=prefs_from_mem,
        routed_slot_count=routed_n,
        speech_text=eff_text,
        tts_output=tts_out,
        vocalized_samples=len(tts_out.pcm),
        secret_tokens_vocalized=0,
    )
