# Copyright (c) 2026 AtomGradient
"""5-line minimal high-level facade (`ChronosMemory`) over standalone `libchronos_learn`.

Supports zero-config `remember()`, `ask()`, `introspect()`, and `purge()`, defaults to
anti-bleed `capsule_format = 3` (`CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED`), and
plugs into any external LLM callable (OpenAI, Claude, Ollama, llama.cpp) in 3 lines
without `chronos-infer` installed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from .prototypes import StrategyPrototypesBundle, load_strategy_prototypes

from ._cabi import (
    ArchivalPolicy,
    CapsuleFormat,
    ChronosLearnCAbi,
    ObservationKind,
    OutcomeStatus,
    PurgeScope,
    RouteMode,
    SensitivityLevel,
    SourceKind,
    SpatialScope,
)


def _utc_now_iso() -> str:
    # Preserve the host clock at the native cut precision. Rounding to whole
    # seconds turns sequential writes into concurrent evidence on replay.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _approx_token_count(text: str) -> int:
    stripped = text.strip()
    if not stripped:
        return 0
    return len(stripped.split())


@dataclass(frozen=True)
class MemoryAnswer:
    """Structured result returned by `ChronosMemory.ask(...)`."""

    question: str
    answer: str
    capsule: str
    routed_slot_count: int
    capsule_format: int
    zero_gate: bool
    injected_tokens: int
    slots: list[dict[str, Any]]
    capsule_sha256: str
    prompt_sent: str
    raw_readout: dict[str, Any]


class ChronosMemory:
    """Zero-config continual-learning memory facade backed by `libchronos_learn`.

    3-line standalone integration with any external LLM::

        mem = ChronosMemory()
        mem.remember("Lab-7 freezer setpoint is -80C.", topic="lab7_freezer")
        ans = mem.ask("What is Lab-7 freezer setpoint?", llm=my_llm_fn)
    """

    def __init__(
        self,
        *,
        state_dir: str | Path | None = None,
        tier: str = "Standard",
        d_raw: int = 1024,
        d_model: int = 256,
        max_hot_slots: int = 0,
        max_cold_records: int = 0,
        max_cold_bytes: int = 0,
        capsule_format: int = CapsuleFormat.STRUCTURED_ANTI_BLEED,
        v9rk_path: str | Path | None = None,
        projection_key: str | None = None,
        sketch_key: str | None = None,
        owner_key: str | None = None,
        enable_paged_cold: bool = True,
        max_lru_pages: int = 32,
        library: str | Path | None = None,
    ) -> None:
        self._em_cache_dir: Path | None = None
        self._cabi = ChronosLearnCAbi(
            tier=tier,
            d_raw=d_raw,
            d_model=d_model,
            max_hot_slots=max_hot_slots,
            max_cold_records=max_cold_records,
            max_cold_bytes=max_cold_bytes,
            state_dir=state_dir,
            v9rk_path=v9rk_path,
            projection_key=projection_key,
            sketch_key=sketch_key,
            owner_key=owner_key,
            capsule_format=capsule_format,
            enable_paged_cold=enable_paged_cold,
            max_lru_pages=max_lru_pages,
            library=library,
        )

    @property
    def cabi(self) -> ChronosLearnCAbi:
        return self._cabi

    @property
    def capsule_format(self) -> int:
        return self._cabi.capsule_format

    @property
    def closed(self) -> bool:
        return self._cabi.closed

    def set_capsule_format(self, capsule_format: int) -> None:
        self._cabi.set_capsule_format(capsule_format)

    def load_v9rk(self, v9rk_path: str | Path) -> None:
        """Load authenticated `.v9rk` (`0x4B523956`) P1+P2 coupling kernel companion."""
        self._cabi.load_v9rk_bridge(v9rk_path)

    def load_v9rk_bridge(self, v9rk_path: str | Path) -> None:
        """Load authenticated `.v9rk` (`0x4B523956`) P1+P2 coupling kernel companion."""
        self._cabi.load_v9rk_bridge(v9rk_path)

    def save_v9rk_bridge(self, v9rk_path: str | Path) -> None:
        """Persist the active `.v9rk` (`0x4B523956`) coupling bridge."""
        self._cabi.save_v9rk_bridge(v9rk_path)

    def load_v9ek_fast_kernel(self, v9ek_path: str | Path) -> None:
        """Load authenticated `.v9ek` (`0x4B453956`) Tier-1 multi-span epistemic fast kernel."""
        self._cabi.load_v9ek_fast_kernel(v9ek_path)

    def configure_em_cache(self, em_cache_dir: str | Path | None) -> None:
        """Bind disposable `em_cache/` directory for `ek_gate` and `strategy_prototypes.v9sp` consolidation."""
        self._cabi.configure_em_cache(em_cache_dir)
        self._em_cache_dir = Path(em_cache_dir) if em_cache_dir else None

    def load_strategy_prototypes(
        self,
        v9sp_path: str | Path | None = None,
    ) -> StrategyPrototypesBundle:
        """Load authenticated `strategy_prototypes.v9sp` from explicit path or bound `em_cache/`."""
        target = Path(v9sp_path) if v9sp_path is not None else (
            (self._em_cache_dir / "strategy_prototypes.v9sp") if self._em_cache_dir is not None else None
        )
        if target is None:
            raise ValueError("No v9sp_path provided and no em_cache directory bound on ChronosMemory")
        return load_strategy_prototypes(target)

    def set_latent_arbiter_callback(
        self,
        arbiter_fn: Callable[..., tuple[int, list[dict[str, Any]]]] | None = None,
        purge_evict_fn: Callable[[str], None] | None = None,
        *,
        tau_ambig: float = 0.42,
    ) -> None:
        self._cabi.set_latent_arbiter_callback(
            arbiter_fn,
            purge_evict_fn,
            tau_ambig=tau_ambig,
        )

    def query_unresolved_conflicts(
        self,
        *,
        now_utc_ms: int = -1,
        disturb_lambda: float = 0.08,
        limit: int = 32,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._cabi.query_unresolved_conflicts(
            now_utc_ms=now_utc_ms,
            disturb_lambda=disturb_lambda,
            limit=limit,
            offset=offset,
        )

    def get_epistemic_telemetry(self, origin_event_id: str | None = None) -> dict[str, Any]:
        return self._cabi.get_epistemic_telemetry(origin_event_id=origin_event_id)

    def observe_hindsight_transition(
        self,
        *,
        prev_spans: Sequence[str],
        action: str,
        next_spans: Sequence[str],
        step_idx: int,
        timestamp_utc: str | None = None,
        locus: str | None = None,
    ) -> dict[str, Any]:
        """Observe an objective state transition via native `chronos_learn_hindsight_observe_transition`."""
        return self._cabi.hindsight_observe_transition(
            prev_spans=prev_spans,
            action=action,
            next_spans=next_spans,
            step_idx=step_idx,
            timestamp_utc=timestamp_utc,
            locus=locus,
        )

    def route_hindsight(self, query_or_obs: str, *, limit: int = 4) -> dict[str, Any]:
        """Route consolidated causal hindsight capsules via native `chronos_learn_hindsight_route`."""
        return self._cabi.hindsight_route(query_or_obs, limit=limit)

    def set_self_invariant(
        self,
        entity_key: str,
        holder_key: str = "self",
        *,
        quantity: float = 1.0,
        confidence: float = 1.0,
    ) -> None:
        """Assert a subject `S_self` invariant via native `chronos_learn_self_set_invariant`."""
        self._cabi.self_set_invariant(
            entity_key,
            holder_key,
            quantity=quantity,
            confidence=confidence,
        )

    def query_self_invariant(self, entity_key: str) -> dict[str, Any]:
        """Query a subject `S_self` invariant via native `chronos_learn_self_query_invariant`."""
        return self._cabi.self_query_invariant(entity_key)

    def set_intent(
        self,
        *,
        intent_id: str,
        trigger_condition: str,
        action_summary: str,
        now_utc_iso: str | None = None,
        horizon_minutes: float = 60.0,
    ) -> None:
        """Register a prospective long-horizon intent via native `chronos_learn_self_set_intent`."""
        ts = now_utc_iso if now_utc_iso is not None else _utc_now_iso()
        self._cabi.self_set_intent(
            intent_id=intent_id,
            trigger_condition=trigger_condition,
            action_summary=action_summary,
            now_utc_iso=ts,
            horizon_minutes=horizon_minutes,
        )

    def remember(
        self,
        text: str,
        *,
        topic: str = "",
        source: str = "owner",
        source_kind: int = SourceKind.OWNER_EXPLICIT,
        observed_at_utc: str | None = None,
        observation_kind: int = ObservationKind.STATE_HEAD,
        spatial_scope: int = SpatialScope.UNSPECIFIED,
        spatial_locus: str | None = None,
        sensitivity: int = 0,
        valid_ttl_sec: int = 0,
        outcome_status: int = OutcomeStatus.UNSPECIFIED,
        archival_policy: int = ArchivalPolicy.DEFAULT,
        epistemic_precision: float = 1.0,
        ingested_at_utc: str | None = None,
        event_start_utc: str | None = None,
        event_end_utc: str | None = None,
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
        """Ingest an experience into persistent `H/C` memory.

        Use the same `spatial_locus` for corrections to one owner's property.
        A relation_to_prior of 5 means undecided. Unresolved owner proposals
        appear as `pending_confirmation` in `introspect(include_cold=True)`.
        They supply no support to current beliefs or routed history.
        """
        ts = observed_at_utc if observed_at_utc is not None else _utc_now_iso()
        return self._cabi.ingest_experience(
            source=source,
            observed_at_utc=ts,
            topic=topic,
            text=text,
            source_kind=source_kind,
            observation_kind=observation_kind,
            spatial_scope=spatial_scope,
            sensitivity=sensitivity,
            valid_ttl_sec=valid_ttl_sec,
            outcome_status=outcome_status,
            archival_policy=archival_policy,
            epistemic_precision=epistemic_precision,
            ingested_at_utc=ingested_at_utc,
            event_start_utc=event_start_utc,
            event_end_utc=event_end_utc,
            spatial_locus=spatial_locus,
            modality=modality,
            state_fingerprint=state_fingerprint,
            episode_id=episode_id,
            fragment_idx=fragment_idx,
            byte_span_start=byte_span_start,
            byte_span_end=byte_span_end,
            receipt_source=receipt_source,
            d_hidden=d_hidden,
            n_tok=n_tok,
            e0_hidden=e0_hidden,
            hm_hidden=hm_hidden,
        )

    def recall(
        self,
        query: str,
        *,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        prior_tool_call: str | None = None,
        tool_observation: str | None = None,
        d_hidden: int = 0,
        query_n_tok: int = 0,
        query_modality_kind: int = 0,
        query_e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
    ) -> dict[str, Any]:
        """Route a bounded, anti-bleed (`format=3`) memory readout capsule."""
        return self._cabi.route_readout(
            query,
            route_mode=route_mode,
            max_slots=max_slots,
            neighbor_hops=neighbor_hops,
            valid_at_iso=valid_at,
            known_at_iso=known_at,
            prior_tool_call=prior_tool_call,
            tool_observation=tool_observation,
            d_hidden=d_hidden,
            query_n_tok=query_n_tok,
            query_modality_kind=query_modality_kind,
            query_e0_hidden=query_e0_hidden,
            query_hm_hidden=query_hm_hidden,
        )

    def ask(
        self,
        question: str,
        llm: Callable[[str], Any] | None = None,
        *,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        d_hidden: int = 0,
        query_n_tok: int = 0,
        query_modality_kind: int = 0,
        query_e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
    ) -> MemoryAnswer:
        """Query memory and optionally invoke any external LLM callable.

        When `routed_slot_count == 0` (`ZERO_GATE`), zero memory tokens are injected
        and `llm` receives `question` verbatim.
        """
        routed = self.recall(
            question,
            route_mode=route_mode,
            max_slots=max_slots,
            neighbor_hops=neighbor_hops,
            valid_at=valid_at,
            known_at=known_at,
            d_hidden=d_hidden,
            query_n_tok=query_n_tok,
            query_modality_kind=query_modality_kind,
            query_e0_hidden=query_e0_hidden,
            query_hm_hidden=query_hm_hidden,
        )
        routed_n = int(routed["routed_slot_count"])
        capsule = str(routed["capsule"]) if routed_n > 0 else ""
        zero_gate = routed_n == 0
        injected_tokens = 0 if zero_gate else _approx_token_count(capsule)
        prompt_sent = f"{capsule.strip()}\n\nQuestion: {question}" if capsule.strip() else question

        if llm is not None:
            raw_reply = llm(prompt_sent)
            answer_text = str(raw_reply) if raw_reply is not None else ""
        else:
            answer_text = capsule.strip()

        return MemoryAnswer(
            question=question,
            answer=answer_text,
            capsule=capsule,
            routed_slot_count=routed_n,
            capsule_format=int(routed["capsule_format"]),
            zero_gate=zero_gate,
            injected_tokens=injected_tokens,
            slots=list(routed["slots"]),
            capsule_sha256=str(routed["capsule_sha256"]),
            prompt_sent=prompt_sent,
            raw_readout=routed,
        )

    def introspect(
        self,
        *,
        source_filter: str | None = None,
        include_cold: bool = True,
        limit: int = 64,
        offset: int = 0,
    ) -> dict[str, Any]:
        """White-box read-only inspection of persistent `H/C` state and paging stats."""
        return self._cabi.introspect(
            source_filter=source_filter,
            include_cold=include_cold,
            limit=limit,
            offset=offset,
        )

    def purge(
        self,
        *,
        origin_event_id: str | None = None,
        topic: str | None = None,
        source: str | None = None,
        observed_start_utc_ms: int = -1,
        observed_end_utc_ms: int = -1,
        scope: int = PurgeScope.AUTO,
        record_tombstones: bool = True,
        prune_old_generations: bool = True,
        state_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        """Physically erase matching records across `H+C` with `32 B` HMAC tombstones."""
        return self._cabi.purge_records(
            origin_event_id=origin_event_id,
            topic_exact=topic,
            source_exact=source,
            observed_start_utc_ms=observed_start_utc_ms,
            observed_end_utc_ms=observed_end_utc_ms,
            scope=scope,
            record_tombstones=record_tombstones,
            prune_unleased_old_generations=prune_old_generations,
            state_dir=state_dir,
        )

    @staticmethod
    def _is_safe_asr_term(term: str) -> bool:
        s = term.strip()
        if not s or len(s.encode("utf-8")) > 64:
            return False
        for ch in s:
            code = ord(ch)
            if code < 32 or code == 127 or ch in "<>|":
                return False
        return True

    def export_asr_hotwords(
        self,
        *,
        max_terms: int = 16,
        include_cold: bool = False,
    ) -> list[str]:
        """Export safe, non-secret active entity anchors via native `introspect` for ASR context biasing."""
        snap = self.introspect(include_cold=include_cold, limit=64)
        payload = snap.get("snapshot", snap)
        page = payload.get("memories_page", {}) if isinstance(payload, dict) else {}
        items = page.get("items", []) if isinstance(page, dict) else []
        out: list[str] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            if int(item.get("sensitivity", SensitivityLevel.PUBLIC)) >= SensitivityLevel.SECRET:
                continue
            status = str(item.get("status") or "active")
            if status == "pending_confirmation" or (status != "active" and not include_cold):
                continue
            raw_topic = str(item.get("topic") or "").strip()
            candidates: list[str] = []
            if raw_topic:
                candidates.append(raw_topic.replace("_", " ").strip())
                if raw_topic != raw_topic.replace("_", " ").strip():
                    candidates.append(raw_topic)
            for cand in candidates:
                if not self._is_safe_asr_term(cand):
                    continue
                low = cand.lower()
                if low in seen:
                    continue
                seen.add(low)
                out.append(cand)
                if len(out) >= max(1, int(max_terms)):
                    return out
        return out

    def remember_speech_preference(
        self,
        *,
        voice_id: str,
        language: str = "english",
        speed: float = 1.0,
        source: str = "owner",
        observed_at_utc: str | None = None,
        topic: str = "tts_speech_preference",
    ) -> dict[str, Any]:
        """Store subject TTS synthesis preference in `H/C` memory."""
        v = voice_id.strip()
        lang = language.strip()
        spd = max(0.5, min(2.0, float(speed)))
        if not v or not lang:
            raise ValueError("voice_id and language must be non-empty")
        text = f"Subject speech preference: tts_voice={v}; tts_language={lang}; tts_speed={spd:.2f}."
        return self.remember(
            text,
            topic=topic,
            source=source,
            source_kind=SourceKind.OWNER_EXPLICIT,
            observed_at_utc=observed_at_utc,
            modality="preference",
            sensitivity=SensitivityLevel.PUBLIC,
        )

    def recall_speech_preference(
        self,
        *,
        query: str = "subject speech preference tts_voice tts_language tts_speed",
        default_voice: str = "serena",
        default_language: str = "english",
        default_speed: float = 1.0,
        valid_at: str | None = None,
        known_at: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve subject TTS synthesis options (`voice_id`, `language`, `speed`) from `H/C`."""
        routed = self.recall(query, max_slots=1, valid_at=valid_at, known_at=known_at)
        voice = default_voice
        language = default_language
        speed = float(default_speed)
        matched = False
        capsule = str(routed.get("capsule") or "")
        has_secret = bool(routed.get("contains_secret_slot", False))
        if int(routed.get("routed_slot_count", 0)) > 0 and not has_secret:
            for token in capsule.replace(";", " ").replace(",", " ").replace("\n", " ").split():
                clean = token.strip().rstrip(".")
                if clean.startswith("tts_voice="):
                    val = clean.split("=", 1)[1].strip()
                    if val:
                        voice = val
                        matched = True
                elif clean.startswith("tts_language="):
                    val = clean.split("=", 1)[1].strip()
                    if val:
                        language = val
                        matched = True
                elif clean.startswith("tts_speed="):
                    try:
                        speed = max(0.5, min(2.0, float(clean.split("=", 1)[1].strip())))
                        matched = True
                    except ValueError:
                        pass
        return {
            "voice_id": voice,
            "language": language,
            "speed": speed,
            "from_memory": matched,
            "routed_slot_count": int(routed.get("routed_slot_count", 0)),
            "capsule_sha256": str(routed.get("capsule_sha256") or ""),
        }

    def check_tts_speech_policy(
        self,
        *,
        readout: dict[str, Any] | None = None,
        query: str | None = None,
    ) -> tuple[bool, str]:
        """Deterministic native speech guard blocking strictly iff `libchronos_learn` `contains_secret_slot == 1`."""
        eff_readout = readout
        if eff_readout is None and query:
            eff_readout = self.recall(query, max_slots=4)
        if eff_readout is not None and bool(eff_readout.get("contains_secret_slot", False)):
            return False, "native_contains_secret_slot"
        return True, "allowed"

    def save(
        self,
        state_dir: str | Path | None = None,
        generation_id: int | None = None,
    ) -> dict[str, Any]:
        return self._cabi.save_generation(state_dir=state_dir, generation_id=generation_id)

    def load(
        self,
        state_dir: str | Path | None = None,
        *,
        allow_rollback: bool = False,
    ) -> dict[str, Any]:
        return self._cabi.load_generation(state_dir=state_dir, allow_rollback=allow_rollback)

    def load_hot_bundle_readonly(self, hot_bundle_path: str | Path) -> str:
        """Load a V9HX hot bundle (including legacy v1 3.10 MiB bundles) for lossless v2 upgrade."""
        return self._cabi.load_hot_bundle_readonly(hot_bundle_path)

    def export_bundle(
        self,
        path: str | Path,
        *,
        passphrase: str | None = None,
        peer_pubkey: str | None = None,
    ) -> Path:
        """Export encrypted `H/C` cognition + AEAD-wrapped vault key into a single portable bundle."""
        return self._cabi.export_portable_bundle(
            path,
            passphrase=passphrase,
            peer_pubkey=peer_pubkey,
        )

    @classmethod
    def import_bundle(
        cls,
        bundle_path: str | Path,
        state_dir: str | Path,
        *,
        passphrase: str | None = None,
        keystore_dir: str | Path | None = None,
        library: str | Path | None = None,
    ) -> dict[str, Any]:
        """Unwrap and install a portable bundle into `state_dir` + local keystore with zero raw-key exposure."""
        return ChronosLearnCAbi.import_portable_bundle(
            bundle_path,
            state_dir,
            passphrase=passphrase,
            keystore_dir=keystore_dir,
            library=library,
        )

    @classmethod
    def device_public_key(
        cls,
        *,
        keystore_dir: str | Path | None = None,
        library: str | Path | None = None,
    ) -> str:
        """Get or create this device's sovereign `X25519` public key token (`chrpk1_<base64url>`)."""
        return ChronosLearnCAbi.device_public_key(
            keystore_dir=keystore_dir,
            library=library,
        )

    @classmethod
    def upgrade_legacy_v1_bundle(
        cls,
        legacy_hot_bundle_path: str | Path,
        target_v2_state_dir: str | Path,
        *,
        owner_key: str,
        tier: str = "Standard",
        d_raw: int = 1024,
        d_model: int = 256,
        generation_id: int = 2,
        library: str | Path | None = None,
    ) -> dict[str, Any]:
        """Losslessly upgrade a legacy v1 3.10 MiB V9HX bundle to a sparse 64 KiB-aligned v2 store."""
        legacy_path = Path(legacy_hot_bundle_path).expanduser().resolve()
        legacy_bytes = legacy_path.stat().st_size
        extracted_items: list[dict[str, Any]] = []
        with cls(
            tier=tier,
            d_raw=d_raw,
            d_model=d_model,
            owner_key=owner_key,
            library=library,
        ) as legacy_mem:
            legacy_sha = legacy_mem.load_hot_bundle_readonly(legacy_path)
            offset = 0
            while True:
                snap = legacy_mem.introspect(include_cold=False, limit=64, offset=offset)
                page = snap.get("snapshot", {}).get("memories_page", {})
                items = list(page.get("items", []))
                if not items:
                    break
                extracted_items.extend(items)
                if len(items) < 64:
                    break
                offset += len(items)

        source_oids = sorted(str(it["origin_event_id"]) for it in extracted_items)
        # Re-ingest chronologically into a clean assoc_mode=0 sparse v2 session
        extracted_items.sort(key=lambda it: (str(it.get("timestamp") or ""), str(it.get("origin_event_id") or "")))
        with cls(
            state_dir=target_v2_state_dir,
            tier=tier,
            d_raw=d_raw,
            d_model=d_model,
            owner_key=owner_key,
            library=library,
        ) as v2_mem:
            for it in extracted_items:
                v2_mem.remember(
                    str(it["text"]),
                    topic=str(it.get("topic") or ""),
                    source=str(it.get("source") or "owner"),
                    observed_at_utc=str(it.get("timestamp") or ""),
                    observation_kind=int(it.get("observation_kind", 0)),
                    modality=str(it["modality"]) if it.get("modality") else None,
                )
            v2_snap = v2_mem.introspect(include_cold=False, limit=64, offset=0)
            v2_items = list(v2_snap.get("snapshot", {}).get("memories_page", {}).get("items", []))
            v2_oids = sorted(str(it["origin_event_id"]) for it in v2_items)
            if v2_oids != source_oids:
                raise RuntimeError(
                    f"Lossless v1->v2 upgrade origin_event_id mismatch: {v2_oids} != {source_oids}"
                )
            save_rec = v2_mem.save(target_v2_state_dir, generation_id=generation_id)

        return {
            "legacy_hot_bytes": legacy_bytes,
            "legacy_hot_sha256": legacy_sha,
            "upgraded_hot_bytes": int(save_rec["hot_bytes"]),
            "upgraded_hot_schema_version": int(save_rec["hot_schema_version"]),
            "upgraded_hot_sha256": str(save_rec["hot_sha256"]),
            "slots_preserved": len(extracted_items),
            "origin_event_ids": v2_oids,
        }

    def replay(
        self,
        *,
        clue: str | None = None,
        now_utc_iso: str | None = None,
        phase_level: int = 1,
    ) -> dict[str, Any]:
        ts = now_utc_iso if now_utc_iso is not None else _utc_now_iso()
        return self._cabi.replay(clue=clue, now_utc_iso=ts, phase_level=phase_level)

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
        return self._cabi.replay_reembed(
            max_reembed_records=max_reembed_records,
            callback_d_vec=callback_d_vec,
            embed_fn=embed_fn,
            clue=clue,
            now_utc_iso=now_utc_iso,
            idle_phase_level=idle_phase_level,
        )

    def route_federated(
        self,
        self_memory: ChronosMemory | None,
        query: str,
        *,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        d_hidden: int = 0,
        query_n_tok: int = 0,
        query_e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_modality_kind: int = 0,
    ) -> dict[str, Any]:
        other_cabi = self_memory._cabi if self_memory is not None else None
        return self._cabi.route_federated(
            other_cabi,
            query,
            route_mode=route_mode,
            max_slots=max_slots,
            neighbor_hops=neighbor_hops,
            valid_at_iso=valid_at,
            known_at_iso=known_at,
            d_hidden=d_hidden,
            query_n_tok=query_n_tok,
            query_modality_kind=query_modality_kind,
            query_e0_hidden=query_e0_hidden,
            query_hm_hidden=query_hm_hidden,
        )

    def recall_federated(
        self,
        self_memory: ChronosMemory | None,
        query: str,
        *,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        d_hidden: int = 0,
        query_n_tok: int = 0,
        query_e0_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_hm_hidden: Sequence[float] | Sequence[Sequence[float]] | None = None,
        query_modality_kind: int = 0,
    ) -> dict[str, Any]:
        """Federated `WORLD + SELF` memory recall with optional cross-side `256d` manifold projection."""
        return self.route_federated(
            self_memory,
            query,
            route_mode=route_mode,
            max_slots=max_slots,
            neighbor_hops=neighbor_hops,
            valid_at=valid_at,
            known_at=known_at,
            d_hidden=d_hidden,
            query_n_tok=query_n_tok,
            query_e0_hidden=query_e0_hidden,
            query_hm_hidden=query_hm_hidden,
            query_modality_kind=query_modality_kind,
        )

    def merge_branch(
        self,
        head_state_dir: str | Path,
        branch_state_dir: str | Path,
        target_merged_state_dir: str | Path,
    ) -> dict[str, Any]:
        return self._cabi.merge_retained_branch(
            head_state_dir, branch_state_dir, target_merged_state_dir
        )

    def info(self) -> dict[str, Any]:
        return self._cabi.get_info()

    def close(self) -> None:
        self._cabi.close()

    def __enter__(self) -> ChronosMemory:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()
