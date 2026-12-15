# Copyright (c) 2026 AtomGradient
"""Thin Python coupling helpers for the 4 `Continual Learning x Four-Modality` channels (Wave 4.0 M4).

All inference and memory calls execute directly through compiled `libchronos_learn`
and `libchronos_infer` C ABIs without importing `core/python` or `libv9_python`.
When an `llm_tap_session` (`LLMSession`) is provided, VLM and ASR channels tap
live `[T x H]` continuous `Plane A2` sequence dual-hidden states; otherwise they
surface explicit `plane_degraded = True` telemetry rather than silently pretending
to operate on `Plane A2`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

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
    recall_kwargs: dict[str, Any] = {}
    if tap is not None:
        recall_kwargs = {
            "d_hidden": tap.hidden_size,
            "query_n_tok": tap.learn_packed_ntok if tap.is_sequence else 1,
            "query_e0_hidden": tap.e0_learn_buf if tap.e0_learn_buf is not None else tap.e0,
            "query_hm_hidden": tap.hm_learn_buf if tap.hm_learn_buf is not None else tap.hm,
        }
    routed = memory.recall(
        question,
        max_slots=max_slots,
        valid_at=valid_at,
        known_at=known_at,
        **recall_kwargs,
    )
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
