# Copyright (c) 2026 AtomGradient
"""Zero-reset lifelong single-session sovereign daemon backed by `ChronosMemory` + `ChronosBrain`.

Supports both full co-locked `ChronosBrain` mode (when an `LLMSession` / `ChronosBrain`
is attached or opened) and pure-CPU standalone `ChronosMemory` (`--learn-only`) mode.
Enforces fail-closed `persist/` and symlink path guards, emits sanitized per-turn
telemetry to `<state_dir>/telemetry.jsonl` (physically separate from encrypted `H/C`
vault files), and mints Plane A opaque agent handles via `PlaneAMcpBridge`.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable

from chronos_learn import (
    ChronosMemory,
    ObservationKind,
    OutcomeStatus,
    PurgeScope,
    RouteMode,
    SourceKind,
    SpatialScope,
)

from .brain import ChronosBrain

LIFELONG_TELEMETRY_SCHEMA = "chronos.v9.lifelong_telemetry.v1"
DEFAULT_DOGFOOD_STATE_DIR = Path(".local/dogfood/lifelong_session")

_SYSTEM_MACOS_SYMLINKS = {"/var", "/tmp", "/etc", "/private/var", "/private/tmp"}
_HOME_PATH_PATTERN = re.compile(r"(?<![A-Za-z0-9_])/" + r"(Users|home)/")
_FORBIDDEN_TELEMETRY_KEYS = frozenset(
    {
        "text",
        "text_utf8",
        "slot_text",
        "capsule",
        "routed_capsule_utf8",
        "hot_digest",
        "cold_digest",
        "hot_cognitive_digest",
        "cold_records_digest",
        "committed_hot_hash",
        "committed_cold_hash",
        "owner_key",
        "owner_key_utf8",
        "projection_key",
        "sketch_key",
        "dek",
        "dek_b64url",
        "dek_hex",
        "plaintext_dek",
        "raw_readout",
        "slots",
    }
)
_ALLOWED_TELEMETRY_KEYS = frozenset(
    {
        "schema",
        "timestamp_utc",
        "turn_index",
        "event_type",
        "active_slot_count",
        "cold_record_count",
        "pending_confirmation_count",
        "unresolved_conflict_edges",
        "ambiguous_deferred_backlog_rate",
        "tier1_fast_kernel_invocations",
        "tier2_latent_arbiter_invocations",
        "tier2_generated_text_tokens",
        "tier2_wakeup_rate",
        "zero_gate_skip_count",
        "zero_gate_ask_count",
        "zero_gate_skip_rate",
        "explicit_correction_events",
        "purge_events",
        "plane_degraded",
        "plane_degraded_reason",
        "private_cognition_exposed",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def validate_safe_daemon_dir(path: str | Path, *, label: str = "state_dir") -> Path:
    """Reject any path touching `persist/` (case-insensitive) or symlinks."""
    raw = Path(path).expanduser()
    for part in raw.parts:
        if part.lower() == "persist":
            raise ValueError(f"{label} must never reference a persist/ directory: {raw}")

    if raw.is_symlink():
        raise ValueError(f"{label} symlink rejected: {raw}")

    # Check intermediate user-controlled path segments for symlinks while tolerating
    # standard macOS system root symlinks (/var -> /private/var, /tmp -> /private/tmp).
    probe = raw if raw.is_absolute() else (Path.cwd() / raw)
    cur = Path(probe.anchor) if probe.anchor else Path("/")
    for part in probe.parts[1:]:
        cur = cur / part
        if str(cur) in _SYSTEM_MACOS_SYMLINKS:
            continue
        if cur.is_symlink():
            raise ValueError(f"{label} ancestor symlink rejected: {cur}")

    resolved = probe.resolve(strict=False)
    for part in resolved.parts:
        if part.lower() == "persist":
            raise ValueError(f"{label} resolved into forbidden persist/ directory: {resolved}")
    return raw


def _sanitize_degraded_reason(reason: str) -> str:
    cleaned = str(reason or "").strip()
    if not cleaned:
        return ""
    if _HOME_PATH_PATTERN.search(cleaned) or "/" in cleaned or "\\" in cleaned:
        return "plane_degraded"
    return cleaned[:64]


def _verify_telemetry_record(record: dict[str, Any]) -> dict[str, Any]:
    """Fail-closed outbound check ensuring `telemetry.jsonl` never leaks private cognition."""
    if set(record.keys()) != _ALLOWED_TELEMETRY_KEYS:
        extra = sorted(set(record.keys()) - _ALLOWED_TELEMETRY_KEYS)
        missing = sorted(_ALLOWED_TELEMETRY_KEYS - set(record.keys()))
        raise ValueError(f"Telemetry schema mismatch (extra={extra}, missing={missing})")
    if record.get("schema") != LIFELONG_TELEMETRY_SCHEMA:
        raise ValueError("Invalid telemetry schema identifier")
    if record.get("private_cognition_exposed") is not False:
        raise ValueError("Telemetry private_cognition_exposed must be False")
    for k in record:
        if k.lower() in _FORBIDDEN_TELEMETRY_KEYS:
            raise ValueError(f"Forbidden telemetry key: {k}")
    serialized = json.dumps(record, sort_keys=True, ensure_ascii=True)
    if _HOME_PATH_PATTERN.search(serialized):
        raise ValueError("Telemetry payload must not contain user home paths")
    for forbidden in ("hot_digest", "cold_digest", "owner_key", "routed_capsule_utf8"):
        if forbidden in serialized.lower():
            raise ValueError(f"Telemetry payload must not contain '{forbidden}'")
    return record


@dataclass
class LifelongDaemonConfig:
    """Configuration for `LifelongSessionDaemon`."""

    state_dir: str | Path = DEFAULT_DOGFOOD_STATE_DIR
    em_cache_dir: str | Path | None = None
    telemetry_path: str | Path | None = None
    tier: str = "Standard"
    d_raw: int = 1024
    d_model: int = 256
    capsule_format: int = 3
    max_hot_slots: int = 0
    max_cold_records: int = 0
    max_cold_bytes: int = 0
    tau_ambig: float = 0.42
    lineage_id: str = "chronos-v9-lineage-v1"
    generation_id: int = 1
    projection_key: str | None = None
    sketch_key: str | None = None
    owner_key: str | None = None
    v9rk_path: str | Path | None = None
    v9ek_path: str | Path | None = None
    learn_library: str | Path | None = None
    infer_library: str | Path | None = None
    enable_paged_cold: bool = True
    max_lru_pages: int = 32
    auto_save: bool = True

    def validated_state_dir(self) -> Path:
        return validate_safe_daemon_dir(self.state_dir, label="state_dir")

    def validated_em_cache_dir(self) -> Path | None:
        if self.em_cache_dir is None:
            return None
        return validate_safe_daemon_dir(self.em_cache_dir, label="em_cache_dir")

    def resolved_telemetry_path(self) -> Path:
        state_p = self.validated_state_dir()
        if self.telemetry_path is None:
            return state_p / "telemetry.jsonl"
        tel_p = Path(self.telemetry_path).expanduser()
        validate_safe_daemon_dir(tel_p.parent, label="telemetry_dir")
        if tel_p.is_symlink():
            raise ValueError(f"telemetry_path symlink rejected: {tel_p}")
        return tel_p


class LifelongSessionDaemon:
    """Zero-reset lifelong single-session sovereign daemon (`H/C` + optional `E_m`)."""

    def __init__(
        self,
        *,
        config: LifelongDaemonConfig | None = None,
        memory: ChronosMemory | None = None,
        brain: ChronosBrain | None = None,
        owns_memory: bool = True,
        owns_brain: bool = True,
    ) -> None:
        self._config = config or LifelongDaemonConfig()
        self._state_dir = self._config.validated_state_dir()
        self._em_cache_dir = self._config.validated_em_cache_dir()
        self._telemetry_path = self._config.resolved_telemetry_path()

        if brain is None and memory is None:
            raise ValueError("Provide either `brain`, `memory`, or use `open(...)` / `open_cpu_only(...)`")

        self._brain: ChronosBrain | None = brain
        self._memory: Any = brain.memory if brain is not None else memory
        self._owns_brain = bool(owns_brain and brain is not None)
        self._owns_memory = bool(owns_memory and brain is None)
        self._closed = False

        self._turn_index = 0
        self._observe_and_correct_turns = 0
        self._zero_gate_skip_count = 0
        self._zero_gate_ask_count = 0
        self._explicit_correction_events = 0
        self._purge_events = 0
        self._counters_path = self._state_dir / "daemon_counters.json"

        self._state_dir.mkdir(parents=True, exist_ok=True)
        if self._em_cache_dir is not None:
            self._em_cache_dir.mkdir(parents=True, exist_ok=True)
            if hasattr(self._memory, "configure_em_cache"):
                self._memory.configure_em_cache(self._em_cache_dir)

        self._resume_counters_from_telemetry()

    def _save_counters(self) -> None:
        if self._counters_path.is_symlink():
            raise ValueError(f"counters_path symlink rejected: {self._counters_path}")
        payload = {
            "schema": "chronos.v9.daemon_counters.v1",
            "turn_index": int(self._turn_index),
            "observe_and_correct_turns": int(self._observe_and_correct_turns),
            "zero_gate_skip_count": int(self._zero_gate_skip_count),
            "zero_gate_ask_count": int(self._zero_gate_ask_count),
            "explicit_correction_events": int(self._explicit_correction_events),
            "purge_events": int(self._purge_events),
        }
        self._counters_path.parent.mkdir(parents=True, exist_ok=True)
        self._counters_path.write_text(
            json.dumps(payload, sort_keys=True, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )

    def _resume_counters_from_telemetry(self) -> None:
        if self._counters_path.is_file() and not self._counters_path.is_symlink():
            try:
                saved = json.loads(self._counters_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict) and saved.get("schema") == "chronos.v9.daemon_counters.v1":
                    self._turn_index = max(0, int(saved.get("turn_index", 0)))
                    self._observe_and_correct_turns = max(0, int(saved.get("observe_and_correct_turns", 0)))
                    self._zero_gate_skip_count = max(0, int(saved.get("zero_gate_skip_count", 0)))
                    self._zero_gate_ask_count = max(0, int(saved.get("zero_gate_ask_count", 0)))
                    self._explicit_correction_events = max(0, int(saved.get("explicit_correction_events", 0)))
                    self._purge_events = max(0, int(saved.get("purge_events", 0)))
                    return
            except (OSError, ValueError, TypeError):
                pass
        if not self._telemetry_path.is_file():
            return
        last_obj: dict[str, Any] | None = None
        try:
            with self._telemetry_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        obj = json.loads(stripped)
                        if isinstance(obj, dict) and obj.get("schema") == LIFELONG_TELEMETRY_SCHEMA:
                            last_obj = obj
                    except ValueError:
                        continue
        except OSError:
            return
        if last_obj is None:
            return
        self._turn_index = max(0, int(last_obj.get("turn_index", 0)))
        self._zero_gate_skip_count = max(0, int(last_obj.get("zero_gate_skip_count", 0)))
        self._zero_gate_ask_count = max(0, int(last_obj.get("zero_gate_ask_count", 0)))
        self._explicit_correction_events = max(0, int(last_obj.get("explicit_correction_events", 0)))
        self._purge_events = max(0, int(last_obj.get("purge_events", 0)))
        t2_inv = max(0, int(last_obj.get("tier2_latent_arbiter_invocations", 0)))
        t2_rate = float(last_obj.get("tier2_wakeup_rate", 0.0))
        if t2_inv > 0 and t2_rate > 0.0:
            self._observe_and_correct_turns = max(1, int(round(t2_inv / t2_rate)))
        else:
            self._observe_and_correct_turns = max(
                self._explicit_correction_events,
                int(last_obj.get("active_slot_count", 0)) + int(last_obj.get("cold_record_count", 0)),
            )

    @classmethod
    def open_cpu_only(
        cls,
        config: LifelongDaemonConfig | None = None,
        *,
        state_dir: str | Path | None = None,
        em_cache_dir: str | Path | None = None,
        owner_key: str | None = None,
        v9rk_path: str | Path | None = None,
        v9ek_path: str | Path | None = None,
        tier: str | None = None,
        learn_library: str | Path | None = None,
        auto_save: bool | None = None,
    ) -> LifelongSessionDaemon:
        """Open a pure-CPU standalone `ChronosMemory` lifelong daemon (zero GPU/LLM weights)."""
        cfg = config or LifelongDaemonConfig()
        if state_dir is not None:
            cfg.state_dir = state_dir
        if em_cache_dir is not None:
            cfg.em_cache_dir = em_cache_dir
        if owner_key is not None:
            cfg.owner_key = owner_key
        if v9rk_path is not None:
            cfg.v9rk_path = v9rk_path
        if v9ek_path is not None:
            cfg.v9ek_path = v9ek_path
        if tier is not None:
            cfg.tier = tier
        if learn_library is not None:
            cfg.learn_library = learn_library
        if auto_save is not None:
            cfg.auto_save = auto_save

        safe_state = cfg.validated_state_dir()
        safe_em = cfg.validated_em_cache_dir()
        safe_state.mkdir(parents=True, exist_ok=True)
        if safe_em is not None:
            safe_em.mkdir(parents=True, exist_ok=True)

        mem = ChronosMemory(
            state_dir=safe_state,
            tier=cfg.tier,
            d_raw=cfg.d_raw,
            d_model=cfg.d_model,
            max_hot_slots=cfg.max_hot_slots,
            max_cold_records=cfg.max_cold_records,
            max_cold_bytes=cfg.max_cold_bytes,
            capsule_format=cfg.capsule_format,
            v9rk_path=cfg.v9rk_path,
            projection_key=cfg.projection_key,
            sketch_key=cfg.sketch_key,
            owner_key=cfg.owner_key,
            enable_paged_cold=cfg.enable_paged_cold,
            max_lru_pages=cfg.max_lru_pages,
            library=cfg.learn_library,
        )
        try:
            if (safe_state / "generation_manifest.json").is_file():
                mem.load(safe_state)
            if cfg.v9ek_path is not None:
                mem.load_v9ek_fast_kernel(cfg.v9ek_path)
            if safe_em is not None:
                mem.configure_em_cache(safe_em)
        except BaseException:
            mem.close()
            raise
        return cls(config=cfg, memory=mem, owns_memory=True, owns_brain=False)

    @classmethod
    def open(
        cls,
        model_path: str | Path,
        *,
        config: LifelongDaemonConfig | None = None,
        state_dir: str | Path | None = None,
        em_cache_dir: str | Path | None = None,
        v9rk_path: str | Path | None = None,
        v9ek_path: str | Path | None = None,
        owner_key: str | None = None,
        tier: str | None = None,
        backend: int | str = 0,
        max_seq_tokens: int = 2048,
        use_dual_hidden: bool = True,
        enable_split_prefill: bool = True,
    ) -> LifelongSessionDaemon:
        """Open a full `ChronosBrain` (`H/C` + `E_m`) lifelong sovereign daemon."""
        cfg = config or LifelongDaemonConfig()
        if state_dir is not None:
            cfg.state_dir = state_dir
        if em_cache_dir is not None:
            cfg.em_cache_dir = em_cache_dir
        if v9rk_path is not None:
            cfg.v9rk_path = v9rk_path
        if v9ek_path is not None:
            cfg.v9ek_path = v9ek_path
        if owner_key is not None:
            cfg.owner_key = owner_key
        if tier is not None:
            cfg.tier = tier

        safe_state = cfg.validated_state_dir()
        safe_em = cfg.validated_em_cache_dir()
        safe_state.mkdir(parents=True, exist_ok=True)
        if safe_em is not None:
            safe_em.mkdir(parents=True, exist_ok=True)

        brain = ChronosBrain.open(
            model_path,
            v9rk_path=cfg.v9rk_path,
            v9ek_path=cfg.v9ek_path,
            em_cache_dir=safe_em,
            tau_ambig=cfg.tau_ambig,
            state_dir=safe_state,
            tier=cfg.tier,
            backend=backend,
            max_seq_tokens=max_seq_tokens,
            capsule_format=cfg.capsule_format,
            projection_key=cfg.projection_key,
            sketch_key=cfg.sketch_key,
            owner_key=cfg.owner_key,
            infer_library=cfg.infer_library,
            learn_library=cfg.learn_library,
            use_dual_hidden=use_dual_hidden,
            enable_split_prefill=enable_split_prefill,
        )
        try:
            if (safe_state / "generation_manifest.json").is_file():
                brain.load(safe_state)
        except BaseException:
            brain.close()
            raise
        return cls(config=cfg, brain=brain, owns_memory=False, owns_brain=True)

    @property
    def config(self) -> LifelongDaemonConfig:
        return self._config

    @property
    def state_dir(self) -> Path:
        return self._state_dir

    @property
    def telemetry_path(self) -> Path:
        return self._telemetry_path

    @property
    def memory(self) -> Any:
        return self._memory

    @property
    def brain(self) -> ChronosBrain | None:
        return self._brain

    @property
    def closed(self) -> bool:
        return self._closed

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("LifelongSessionDaemon is closed")

    def _count_pending_confirmation(self) -> int:
        if not hasattr(self._memory, "introspect"):
            return 0
        pending = 0
        offset = 0
        limit = 64
        while True:
            snap = self._memory.introspect(include_cold=True, limit=limit, offset=offset)
            payload = snap.get("snapshot", snap) if isinstance(snap, dict) else {}
            if offset == 0:
                raw_pcc = (
                    payload.get("pending_confirmation_count")
                    if isinstance(payload, dict) and "pending_confirmation_count" in payload
                    else (
                        snap.get("pending_confirmation_count")
                        if isinstance(snap, dict) and "pending_confirmation_count" in snap
                        else None
                    )
                )
                if raw_pcc is not None:
                    return max(0, int(raw_pcc))
            page = payload.get("memories_page", payload) if isinstance(payload, dict) else {}
            items = page.get("items")
            if not isinstance(items, list):
                # Fallback if stub memory returns active_slots / cold_records directly
                for key in ("active_slots", "cold_records", "slots", "records"):
                    lst = snap.get(key) if isinstance(snap, dict) else None
                    if isinstance(lst, list):
                        for item in lst:
                            if isinstance(item, dict) and str(item.get("status", "")) == "pending_confirmation":
                                pending += 1
                break
            for item in items:
                if isinstance(item, dict) and str(item.get("status", "")) == "pending_confirmation":
                    pending += 1
            if len(items) < limit:
                break
            offset += len(items)
        return pending

    def _epistemic_stats(self) -> dict[str, Any]:
        if hasattr(self._memory, "get_epistemic_telemetry"):
            try:
                tel = self._memory.get_epistemic_telemetry()
                if isinstance(tel, dict):
                    return tel
            except Exception:
                pass
        return {}

    def _plane_degraded_state(self) -> tuple[bool, str]:
        if self._brain is not None:
            return bool(self._brain.plane_degraded), _sanitize_degraded_reason(self._brain.plane_degraded_reason)
        return True, "cpu_only_no_infer_session"

    def _build_telemetry(self, *, event_type: str, turn_index: int) -> dict[str, Any]:
        info = self._memory.info() if hasattr(self._memory, "info") else {}
        active_slots = int(info.get("active_slot_count", 0))
        cold_records = int(info.get("cold_record_count", 0))
        pending_count = self._count_pending_confirmation()
        epi = self._epistemic_stats()
        unresolved_edges = int(epi.get("unresolved_conflict_edges", 0))
        t1_inv = int(epi.get("tier1_fast_kernel_invocations", 0))
        t2_inv = int(epi.get("tier2_latent_arbiter_invocations", 0))
        t2_tok = int(epi.get("tier2_generated_text_tokens", 0))
        degraded, degraded_reason = self._plane_degraded_state()

        denom_backlog = max(1, active_slots + cold_records + pending_count)
        denom_t2 = max(1, self._observe_and_correct_turns)
        denom_zg = max(1, self._zero_gate_ask_count)

        record = {
            "schema": LIFELONG_TELEMETRY_SCHEMA,
            "timestamp_utc": _utc_now_iso(),
            "turn_index": int(turn_index),
            "event_type": str(event_type),
            "active_slot_count": active_slots,
            "cold_record_count": cold_records,
            "pending_confirmation_count": pending_count,
            "unresolved_conflict_edges": unresolved_edges,
            "ambiguous_deferred_backlog_rate": round(pending_count / float(denom_backlog), 6),
            "tier1_fast_kernel_invocations": t1_inv,
            "tier2_latent_arbiter_invocations": t2_inv,
            "tier2_generated_text_tokens": t2_tok,
            "tier2_wakeup_rate": round(t2_inv / float(denom_t2), 6),
            "zero_gate_skip_count": int(self._zero_gate_skip_count),
            "zero_gate_ask_count": int(self._zero_gate_ask_count),
            "zero_gate_skip_rate": round(self._zero_gate_skip_count / float(denom_zg), 6),
            "explicit_correction_events": int(self._explicit_correction_events),
            "purge_events": int(self._purge_events),
            "plane_degraded": degraded,
            "plane_degraded_reason": degraded_reason,
            "private_cognition_exposed": False,
        }
        return _verify_telemetry_record(record)

    def _emit_telemetry(self, *, event_type: str) -> dict[str, Any]:
        self._turn_index += 1
        rec = self._build_telemetry(event_type=event_type, turn_index=self._turn_index)
        self._telemetry_path.parent.mkdir(parents=True, exist_ok=True)
        if self._telemetry_path.is_symlink():
            raise ValueError(f"telemetry_path symlink rejected: {self._telemetry_path}")
        line = json.dumps(rec, sort_keys=True, ensure_ascii=True)
        with self._telemetry_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        self._save_counters()
        return rec

    def _maybe_save(self) -> None:
        if self._config.auto_save and hasattr(self._memory, "save"):
            self._memory.save(self._state_dir)

    def observe(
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
        archival_policy: int | None = None,
        epistemic_precision: float = 1.0,
        modality: str | None = None,
        **extra_kwargs: Any,
    ) -> dict[str, Any]:
        """Ingest a sovereign or sensor observation into `H/C` and emit per-turn telemetry."""
        self._ensure_open()
        if self._brain is not None:
            receipt = self._brain.remember(
                text,
                topic=topic,
                source=source,
                source_kind=source_kind,
                observed_at_utc=observed_at_utc,
                observation_kind=observation_kind,
                spatial_scope=spatial_scope,
                spatial_locus=spatial_locus,
                sensitivity=sensitivity,
                valid_ttl_sec=valid_ttl_sec,
                outcome_status=outcome_status,
                archival_policy=archival_policy,
                epistemic_precision=epistemic_precision,
                modality=modality,
            )
        else:
            mem_kwargs: dict[str, Any] = {
                "topic": topic,
                "source": source,
                "source_kind": source_kind,
                "observed_at_utc": observed_at_utc,
                "observation_kind": observation_kind,
                "spatial_scope": spatial_scope,
                "spatial_locus": spatial_locus,
                "sensitivity": sensitivity,
                "valid_ttl_sec": valid_ttl_sec,
                "outcome_status": outcome_status,
                "epistemic_precision": epistemic_precision,
                "modality": modality,
            }
            if archival_policy is not None:
                mem_kwargs["archival_policy"] = archival_policy
            mem_kwargs.update(extra_kwargs)
            receipt = self._memory.remember(text, **mem_kwargs)

        self._observe_and_correct_turns += 1
        self._maybe_save()
        telemetry = self._emit_telemetry(event_type="observe")
        return {**dict(receipt), "telemetry": telemetry}

    def correct(
        self,
        text: str,
        *,
        topic: str = "",
        spatial_locus: str | None = None,
        source: str = "owner",
        source_kind: int = SourceKind.OWNER_EXPLICIT,
        observation_kind: int = ObservationKind.STATE_HEAD,
        spatial_scope: int = SpatialScope.UNSPECIFIED,
        observed_at_utc: str | None = None,
        sensitivity: int = 0,
        valid_ttl_sec: int = 0,
        outcome_status: int = OutcomeStatus.UNSPECIFIED,
        archival_policy: int | None = None,
        epistemic_precision: float = 1.0,
        modality: str | None = None,
        **extra_kwargs: Any,
    ) -> dict[str, Any]:
        """Record an explicit correction event with `spatial_locus` / `ObservationKind` / `source_kind`."""
        self._ensure_open()
        if self._brain is not None:
            receipt = self._brain.remember(
                text,
                topic=topic,
                source=source,
                source_kind=source_kind,
                observed_at_utc=observed_at_utc,
                observation_kind=observation_kind,
                spatial_scope=spatial_scope,
                spatial_locus=spatial_locus,
                sensitivity=sensitivity,
                valid_ttl_sec=valid_ttl_sec,
                outcome_status=outcome_status,
                archival_policy=archival_policy,
                epistemic_precision=epistemic_precision,
                modality=modality,
            )
        else:
            mem_kwargs: dict[str, Any] = {
                "topic": topic,
                "source": source,
                "source_kind": source_kind,
                "observed_at_utc": observed_at_utc,
                "observation_kind": observation_kind,
                "spatial_scope": spatial_scope,
                "spatial_locus": spatial_locus,
                "sensitivity": sensitivity,
                "valid_ttl_sec": valid_ttl_sec,
                "outcome_status": outcome_status,
                "epistemic_precision": epistemic_precision,
                "modality": modality,
            }
            if archival_policy is not None:
                mem_kwargs["archival_policy"] = archival_policy
            mem_kwargs.update(extra_kwargs)
            receipt = self._memory.remember(text, **mem_kwargs)

        self._explicit_correction_events += 1
        self._observe_and_correct_turns += 1
        self._maybe_save()
        telemetry = self._emit_telemetry(event_type="correct")
        return {**dict(receipt), "telemetry": telemetry}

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
    ) -> dict[str, Any]:
        """Physically erase matching records across `H+C` + `em_cache/` and record purge telemetry."""
        self._ensure_open()
        manifest_exists = (self._state_dir / "generation_manifest.json").is_file()
        purge_state_dir: Path | None = self._state_dir if manifest_exists else None
        target = self._brain if self._brain is not None else self._memory
        receipt = target.purge(
            origin_event_id=origin_event_id,
            topic=topic,
            source=source,
            observed_start_utc_ms=observed_start_utc_ms,
            observed_end_utc_ms=observed_end_utc_ms,
            scope=scope,
            record_tombstones=record_tombstones,
            prune_old_generations=prune_old_generations,
            state_dir=purge_state_dir,
        )
        self._purge_events += 1
        if not manifest_exists:
            self._maybe_save()
        telemetry = self._emit_telemetry(event_type="purge")
        return {**dict(receipt), "telemetry": telemetry}

    def ask_local(
        self,
        question: str,
        *,
        llm: Callable[[str], Any] | None = None,
        max_new_tokens: int = 512,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        allow_memo_reuse: bool = True,
        on_token: Callable[[int, int, str], Any] | None = None,
    ) -> dict[str, Any]:
        """Execute Plane B local sovereign readout/answer (never forwarded to Plane A)."""
        self._ensure_open()
        if self._brain is not None:
            ans = self._brain.ask(
                question,
                max_new_tokens=max_new_tokens,
                route_mode=route_mode,
                max_slots=max_slots,
                neighbor_hops=neighbor_hops,
                valid_at=valid_at,
                known_at=known_at,
                allow_memo_reuse=allow_memo_reuse,
                on_token=on_token,
            )
            routed_n = int(ans.routed_slot_count)
            zero_gate = routed_n == 0
            capsule = str(ans.capsule)
            answer_text = str(ans.answer)
            cap_fmt = int(ans.capsule_format)
            degraded = bool(ans.plane_degraded)
            degraded_reason = _sanitize_degraded_reason(ans.plane_degraded_reason)
            split_used = bool(ans.split_prefill_used)
            raw_readout = dict(ans.raw_readout)
            is_model_generated = True
        else:
            ans = self._memory.ask(
                question,
                llm=llm,
                route_mode=route_mode,
                max_slots=max_slots,
                neighbor_hops=neighbor_hops,
                valid_at=valid_at,
                known_at=known_at,
            )
            routed_n = int(ans.routed_slot_count)
            zero_gate = bool(ans.zero_gate)
            capsule = str(ans.capsule)
            answer_text = str(ans.answer)
            cap_fmt = int(ans.capsule_format)
            degraded = True
            degraded_reason = "cpu_only_no_infer_session"
            split_used = False
            raw_readout = dict(ans.raw_readout)
            is_model_generated = llm is not None

        self._zero_gate_ask_count += 1
        if zero_gate:
            self._zero_gate_skip_count += 1

        telemetry = self._emit_telemetry(event_type="ask_local")
        return {
            "plane": "private_sovereign_local",
            "question": question,
            "answer": answer_text,
            "capsule": capsule,
            "routed_slot_count": routed_n,
            "zero_gate": zero_gate,
            "capsule_format": cap_fmt,
            "is_model_generated": is_model_generated,
            "plane_degraded": degraded,
            "plane_degraded_reason": degraded_reason,
            "split_prefill_used": split_used,
            "raw_readout": raw_readout,
            "telemetry": telemetry,
        }

    def clear_chat_window(self) -> None:
        """Clear the bounded conversational sliding window `W` on the attached `ChronosBrain`."""
        self._ensure_open()
        if self._brain is not None:
            self._brain.clear_chat_window()

    def chat_turn(
        self,
        text: str,
        *,
        ingest_turn: bool = True,
        use_window: bool = True,
        record_in_window: bool | None = None,
        window_prefix: str | None = None,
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
        archival_policy: int | None = None,
        epistemic_precision: float = 1.0,
        modality: str | None = None,
        llm: Callable[[str], Any] | None = None,
        max_new_tokens: int = 512,
        route_mode: int = RouteMode.AUTO,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        allow_memo_reuse: bool = True,
        on_token: Callable[[int, int, str], Any] | None = None,
        **extra_kwargs: Any,
    ) -> dict[str, Any]:
        """Execute a single-forward sliding-window conversational turn (readout + answer + optional zero-extra-prefill ingest)."""
        self._ensure_open()
        ingest_receipt: dict[str, Any] | None = None
        if self._brain is not None:
            ans = self._brain.chat_turn(
                text,
                ingest_turn=ingest_turn,
                use_window=use_window,
                record_in_window=record_in_window,
                window_prefix=window_prefix,
                topic=topic,
                source=source,
                source_kind=source_kind,
                observed_at_utc=observed_at_utc,
                observation_kind=observation_kind,
                spatial_scope=spatial_scope,
                spatial_locus=spatial_locus,
                sensitivity=sensitivity,
                valid_ttl_sec=valid_ttl_sec,
                outcome_status=outcome_status,
                archival_policy=archival_policy,
                epistemic_precision=epistemic_precision,
                modality=modality,
                max_new_tokens=max_new_tokens,
                route_mode=route_mode,
                max_slots=max_slots,
                neighbor_hops=neighbor_hops,
                valid_at=valid_at,
                known_at=known_at,
                allow_memo_reuse=allow_memo_reuse,
                on_token=on_token,
            )
            routed_n = int(ans.routed_slot_count)
            zero_gate = routed_n == 0
            capsule = str(ans.capsule)
            answer_text = str(ans.answer)
            cap_fmt = int(ans.capsule_format)
            degraded = bool(ans.plane_degraded)
            degraded_reason = _sanitize_degraded_reason(ans.plane_degraded_reason)
            split_used = bool(ans.split_prefill_used)
            raw_readout = dict(ans.raw_readout)
            is_model_generated = True
            dual_calls = int(ans.dual_hidden_call_count)
            win_toks = int(ans.window_token_count)
            slice_off = int(ans.slice_token_offset)
            tap_toks = int(ans.tap_token_count)
            if ans.ingest_receipt is not None:
                ingest_receipt = dict(ans.ingest_receipt)
        else:
            ans = self._memory.ask(
                text,
                llm=llm,
                route_mode=route_mode,
                max_slots=max_slots,
                neighbor_hops=neighbor_hops,
                valid_at=valid_at,
                known_at=known_at,
            )
            routed_n = int(ans.routed_slot_count)
            zero_gate = bool(ans.zero_gate)
            capsule = str(ans.capsule)
            answer_text = str(ans.answer)
            cap_fmt = int(ans.capsule_format)
            degraded = True
            degraded_reason = "cpu_only_no_infer_session"
            split_used = False
            raw_readout = dict(ans.raw_readout)
            is_model_generated = llm is not None
            dual_calls = 0
            win_toks = 0
            slice_off = 0
            tap_toks = 0
            if ingest_turn:
                mem_kwargs: dict[str, Any] = {
                    "topic": topic,
                    "source": source,
                    "source_kind": source_kind,
                    "observed_at_utc": observed_at_utc,
                    "observation_kind": observation_kind,
                    "spatial_scope": spatial_scope,
                    "spatial_locus": spatial_locus,
                    "sensitivity": sensitivity,
                    "valid_ttl_sec": valid_ttl_sec,
                    "outcome_status": outcome_status,
                    "epistemic_precision": epistemic_precision,
                    "modality": modality,
                }
                if archival_policy is not None:
                    mem_kwargs["archival_policy"] = archival_policy
                mem_kwargs.update(extra_kwargs)
                ingest_receipt = dict(self._memory.remember(text, **mem_kwargs))

        self._zero_gate_ask_count += 1
        if zero_gate:
            self._zero_gate_skip_count += 1
        if ingest_turn:
            self._observe_and_correct_turns += 1
            self._maybe_save()

        telemetry = self._emit_telemetry(event_type="chat_turn")
        return {
            "plane": "private_sovereign_local",
            "question": text,
            "answer": answer_text,
            "capsule": capsule,
            "routed_slot_count": routed_n,
            "zero_gate": zero_gate,
            "capsule_format": cap_fmt,
            "is_model_generated": is_model_generated,
            "plane_degraded": degraded,
            "plane_degraded_reason": degraded_reason,
            "split_prefill_used": split_used,
            "dual_hidden_call_count": dual_calls,
            "ingested": bool(ingest_turn),
            "ingest_receipt": ingest_receipt,
            "window_token_count": win_toks,
            "slice_token_offset": slice_off,
            "tap_token_count": tap_toks,
            "raw_readout": raw_readout,
            "telemetry": telemetry,
        }

    def replay(
        self,
        *,
        clue: str | None = None,
        now_utc_iso: str | None = None,
        phase_level: int = 1,
    ) -> dict[str, Any]:
        """Run offline consolidation / cross-hop reinterpretation and emit telemetry."""
        self._ensure_open()
        receipt = self._memory.replay(
            clue=clue,
            now_utc_iso=now_utc_iso,
            phase_level=phase_level,
        )
        self._maybe_save()
        telemetry = self._emit_telemetry(event_type="replay")
        return {**dict(receipt), "telemetry": telemetry}

    def mint_public_handle(
        self,
        *,
        lineage_id: str | None = None,
        generation_id: int | None = None,
        task_nonce: str,
    ) -> dict[str, Any]:
        """Mint the strict 9-field Plane A opaque handle (`chronos.v9.agent_public_handle.v1`)."""
        from .mcp_plane_a import mint_public_agent_handle

        self._ensure_open()
        info = self._memory.info() if hasattr(self._memory, "info") else {}
        eff_lineage = lineage_id if lineage_id is not None else self._config.lineage_id
        eff_gen = int(generation_id) if generation_id is not None else max(
            int(self._config.generation_id),
            int(info.get("current_generation_id", 0)),
        )
        handle = mint_public_agent_handle(
            lineage_id=eff_lineage,
            generation_id=eff_gen,
            task_nonce=task_nonce,
            active_slot_count=int(info.get("active_slot_count", 0)),
            cold_record_count=int(info.get("cold_record_count", 0)),
        )
        self._emit_telemetry(event_type="mint_handle")
        return handle

    def health_snapshot(self) -> dict[str, Any]:
        """Return current sanitized telemetry snapshot without advancing `turn_index`."""
        self._ensure_open()
        return self._build_telemetry(event_type="health_snapshot", turn_index=self._turn_index)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._config.auto_save and hasattr(self._memory, "save") and not getattr(self._memory, "closed", False):
                self._memory.save(self._state_dir)
        finally:
            if self._owns_brain and self._brain is not None:
                self._brain.close()
            elif self._owns_memory and self._memory is not None:
                self._memory.close()

    def __enter__(self) -> LifelongSessionDaemon:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m chronos_infer.daemon",
        description="Zero-reset lifelong single-session sovereign Chronos daemon (CPU-safe default).",
    )
    p.add_argument(
        "--state-dir",
        default=str(DEFAULT_DOGFOOD_STATE_DIR),
        help="Sovereign state directory (default: .local/dogfood/lifelong_session; persist/ forbidden).",
    )
    p.add_argument("--em-cache-dir", default=None, help="Optional disposable em_cache/ directory.")
    p.add_argument("--owner-key", default=None, help="Optional owner key override (prefer env var).")
    p.add_argument("--once", action="store_true", help="Emit single health snapshot (or execute one stdin JSON command) and exit.")
    p.add_argument("--observe", default=None, help="Optional single observation text to ingest when --once is set.")
    p.add_argument("--topic", default="", help="Topic for --observe.")
    p.add_argument("--ask-local", default=None, help="Optional Plane B local question when --once is set.")
    return p.parse_args(argv)


def _dispatch_line_cmd(daemon: LifelongSessionDaemon, raw_line: str) -> dict[str, Any]:
    req = json.loads(raw_line)
    op = str(req.get("op") or req.get("cmd") or "").strip().lower()
    if op == "observe":
        return daemon.observe(
            str(req["text"]),
            topic=str(req.get("topic", "")),
            spatial_locus=req.get("spatial_locus"),
            source=str(req.get("source", "owner")),
        )
    if op == "correct":
        return daemon.correct(
            str(req["text"]),
            topic=str(req.get("topic", "")),
            spatial_locus=req.get("spatial_locus"),
            source=str(req.get("source", "owner")),
        )
    if op == "purge":
        return daemon.purge(
            origin_event_id=req.get("origin_event_id"),
            topic=req.get("topic"),
            source=req.get("source"),
        )
    if op == "ask_local":
        return daemon.ask_local(str(req["question"]))
    if op == "chat_turn":
        return daemon.chat_turn(
            str(req.get("text", req.get("question", ""))),
            ingest_turn=bool(req.get("ingest_turn", True)),
            use_window=bool(req.get("use_window", True)),
            topic=str(req.get("topic", "")),
            spatial_locus=req.get("spatial_locus"),
            source=str(req.get("source", "owner")),
        )
    if op == "replay":
        return daemon.replay(clue=req.get("clue"), now_utc_iso=req.get("now_utc_iso"))
    if op == "mint_handle":
        return daemon.mint_public_handle(
            lineage_id=req.get("lineage_id"),
            generation_id=req.get("generation_id"),
            task_nonce=str(req["task_nonce"]),
        )
    if op in ("health", "health_snapshot"):
        return daemon.health_snapshot()
    raise ValueError(f"Unsupported daemon op: {op!r}")


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli_args(argv)
    eff_owner_key = args.owner_key or os.environ.get("CHRONOS_OWNER_KEY") or None
    cfg = LifelongDaemonConfig(
        state_dir=args.state_dir,
        em_cache_dir=args.em_cache_dir,
        owner_key=eff_owner_key,
    )
    with LifelongSessionDaemon.open_cpu_only(config=cfg) as daemon:
        if args.once:
            out: dict[str, Any]
            if args.observe is not None:
                out = daemon.observe(args.observe, topic=args.topic)
            elif args.ask_local is not None:
                out = daemon.ask_local(args.ask_local)
            else:
                out = daemon.health_snapshot()
            sys.stdout.write(json.dumps(out, sort_keys=True, ensure_ascii=True) + "\n")
            sys.stdout.flush()
            return 0

        for raw in sys.stdin:
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                res = _dispatch_line_cmd(daemon, stripped)
            except Exception as exc:
                res = {"error": str(exc)}
            sys.stdout.write(json.dumps(res, sort_keys=True, ensure_ascii=True) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
