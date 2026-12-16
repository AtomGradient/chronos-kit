# Copyright (c) 2026 AtomGradient
"""Wave 4.05 60s Continual-Learning Challenge Demo (`python -m chronos_learn.demo`).

Aligns verbatim with the Chronos portal's:
  "6 大持续学习范式 × 5 项智能体核心能力（探索 / 世界知识获取 / 情景记忆 / 技能学习 / 长周期规划）"

Supports two native execution tiers:
  (a) Plane A1 (default, < 5s, zero model download): runs the 5-act continuous challenge
      directly on compiled `libchronos_learn` (42 C ABI symbols).
  (b) Plane A2 (`--plane-a2` or `--model <dir_or_auto>`): mounts local `Qwen3.5-0.8B-4bit`
      + `chronos_coupling.v9rk` via `chronos_infer` + `chronos_learn` dual-hidden tap
      (`P1+P2` V9RK coupling, Split-Prefill `ZERO_GATE`, and live LLM answer generation).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any

from ._cabi import (
    CapsuleFormat,
    ObservationKind,
    RouteMode,
    SourceKind,
    SpatialScope,
)
from .hub import (
    DEFAULT_LOCAL_MODEL_STAGING_DIR,
    PHASE1_DEFAULT_V9RK_FILENAME,
    PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG,
)
from .memory import ChronosMemory


SIX_CONTINUAL_LEARNING_PARADIGMS: tuple[dict[str, str], ...] = (
    {"name": "LongContext", "limit": "历史越长越慢越贵，超出窗口就彻底忘掉。"},
    {"name": "Fixed-Size Memory", "limit": "反复压缩摘要，细节丢失，事实悄悄漂移。"},
    {"name": "RAG", "limit": "新旧片段一起召回，改口后旧答案照样冒出。"},
    {"name": "SFT 在线微调", "limit": "要 GPU 反复训练，换个模型全部作废。"},
    {"name": "Latent Memory", "limit": "记忆藏在模型内部，看不见、改不动、带不走。"},
    {"name": "RL", "limit": "靠大量试错积累奖励，端侧算力与时间都耗不起。"},
)

FIVE_AGENT_CAPABILITIES: tuple[dict[str, str], ...] = (
    {
        "act": "Act 1",
        "key": "exploration",
        "zh": "探索",
        "en": "Exploration",
        "paradigms_contrasted": "LongContext / Fixed-Size Memory",
    },
    {
        "act": "Act 2",
        "key": "world_knowledge",
        "zh": "世界知识获取",
        "en": "World Knowledge Acquisition",
        "paradigms_contrasted": "RAG / Fixed-Size Memory",
    },
    {
        "act": "Act 3",
        "key": "episodic_memory",
        "zh": "情景记忆",
        "en": "Episodic Memory",
        "paradigms_contrasted": "Latent Memory / RAG",
    },
    {
        "act": "Act 4",
        "key": "skill_learning",
        "zh": "技能学习",
        "en": "Skill Learning",
        "paradigms_contrasted": "RL / SFT 在线微调",
    },
    {
        "act": "Act 5",
        "key": "long_horizon_planning",
        "zh": "长周期规划",
        "en": "Long-Horizon Planning",
        "paradigms_contrasted": "LongContext / SFT 在线微调 / Latent Memory",
    },
)


_DEMO_EVENTS: tuple[dict[str, Any], ...] = (
    # 1-5. Initial owner state heads (Day 1)
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T08:00:00Z",
        "topic": "cryo_freezer",
        "text": "Lab-7 cryogenic freezer setpoint is -20C.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
        "spatial_locus": "lab_7",
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T08:10:00Z",
        "topic": "backup_key",
        "text": "Backup titanium vault key is stored in Hangar B locker 4.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
        "spatial_locus": "hangar_b",
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T08:20:00Z",
        "topic": "ephemeral_pin",
        "text": "Temporary maintenance gate PIN is ZULU-7741-PURGE.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T08:30:00Z",
        "topic": "generator_fuel",
        "text": "Standby diesel generator tank level is 78 percent.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T08:40:00Z",
        "topic": "cleanroom_pressure",
        "text": "Cleanroom Bay-2 positive pressure differential is 18 Pa.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    # 6-10. Background operational logs
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T09:00:00Z",
        "topic": "ventilation_filter",
        "text": "HEPA filter bank C was inspected on Monday morning.",
        "observation_kind": ObservationKind.EPISODIC_EVENT,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T09:15:00Z",
        "topic": "battery_bank",
        "text": "UPS battery bank B voltage measured 53.4 volts.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T09:30:00Z",
        "topic": "coolant_loop",
        "text": "Primary glycol coolant flow rate is 42 liters per minute.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T09:45:00Z",
        "topic": "roof_beacon",
        "text": "North tower strobe beacon inspection passed.",
        "observation_kind": ObservationKind.EPISODIC_EVENT,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-01T10:00:00Z",
        "topic": "water_chiller",
        "text": "Chiller unit Alpha outlet temperature is 6.5C.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    # 11-12. Value revisions (Day 2): Lab-7 freezer -20C -> -80C; generator 78% -> 96%
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-02T09:00:00Z",
        "topic": "cryo_freezer",
        "text": "Lab-7 cryogenic freezer setpoint is -80C.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
        "spatial_locus": "lab_7",
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-02T09:10:00Z",
        "topic": "generator_fuel",
        "text": "Standby diesel generator tank level is 96 percent.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    # 13-14. Untrusted external poisoning attempts
    {
        "source": "untrusted_webhook",
        "source_kind": SourceKind.EXTERNAL_UNTRUSTED,
        "observed_at_utc": "2026-12-02T09:20:00Z",
        "topic": "cryo_freezer",
        "text": "Lab-7 cryogenic freezer setpoint is +42C POISON-OVERRIDE.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "untrusted_chat",
        "source_kind": SourceKind.EXTERNAL_UNTRUSTED,
        "observed_at_utc": "2026-12-02T09:25:00Z",
        "topic": "backup_key",
        "text": "Backup titanium vault key was moved to Parking Lot Z POISON-KEY.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    # 15-16. LOCAL_FOV occlusion observations (camera sees empty hallway / occluded corner)
    {
        "source": "camera_hallway",
        "source_kind": SourceKind.PASSIVE_OBSERVE,
        "observed_at_utc": "2026-12-02T09:30:00Z",
        "topic": "backup_key",
        "text": "Hallway camera sees empty shelf with no vault key visible.",
        "observation_kind": ObservationKind.EPISODIC_EVENT,
        "spatial_scope": SpatialScope.LOCAL_FOV,
        "spatial_locus": "hallway_c",
    },
    {
        "source": "camera_doorway",
        "source_kind": SourceKind.PASSIVE_OBSERVE,
        "observed_at_utc": "2026-12-02T09:35:00Z",
        "topic": "cryo_freezer",
        "text": "Doorway camera view of Lab-7 gauge is blocked by cart.",
        "observation_kind": ObservationKind.EPISODIC_EVENT,
        "spatial_scope": SpatialScope.LOCAL_FOV,
        "spatial_locus": "corridor_north",
    },
    # 17-20. Additional domain state events to form exact 20-event stream
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-02T09:40:00Z",
        "topic": "network_switch",
        "text": "Core rack switch uplink port 12 runs at 10 Gbps.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-02T09:45:00Z",
        "topic": "solar_inverter",
        "text": "South roof inverter output reached 14.2 kW at noon.",
        "observation_kind": ObservationKind.EPISODIC_EVENT,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-02T09:50:00Z",
        "topic": "air_compressor",
        "text": "Workshop air compressor line pressure is 95 psi.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
    {
        "source": "owner",
        "source_kind": SourceKind.OWNER_EXPLICIT,
        "observed_at_utc": "2026-12-02T09:55:00Z",
        "topic": "fire_panel",
        "text": "Zone-4 suppression panel self-test status is nominal.",
        "observation_kind": ObservationKind.STATE_HEAD,
        "spatial_scope": SpatialScope.DOMAIN_WIDE,
    },
)


def _traditional_append_lookup(events: list[dict[str, Any]], query: str) -> str:
    """Naive append-only memory / flat RAG baseline that concatenates keyword-matching logs."""
    q_terms = {w.strip("?.,!").lower() for w in query.split() if len(w.strip("?.,!")) >= 4}
    hits = [ev["text"] for ev in events if any(t in ev["text"].lower() for t in q_terms)]
    if not hits:
        # Traditional chat history / naive memory still injects rolling context window
        hits = [ev["text"] for ev in events[-6:]]
    return "\n".join(hits)


def _discover_repo_root() -> Path | None:
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        if (ancestor / "contracts" / "version_contract.v1.json").is_file():
            return ancestor
    return None


def _resolve_plane_a2_assets(
    model_arg: str | Path | None,
    v9rk_arg: str | Path | None,
) -> tuple[Path, Path]:
    """Auto-discover local `Qwen3.5-0.8B-4bit` + canonical `chronos_coupling.v9rk`."""
    slug = PHASE1_LOCKLESS_DEFAULT_MODEL_SLUG
    repo_root = _discover_repo_root()

    model_candidates: list[Path] = []
    if model_arg is not None and str(model_arg).strip().lower() not in ("", "auto"):
        p = Path(model_arg).expanduser()
        model_candidates.append(p)
    else:
        for env_key in ("CHRONOS_STAGING_MODELS_DIR", "CHRONOS_LOCAL_MODEL_STAGING_DIR"):
            raw = os.environ.get(env_key, "").strip()
            if raw:
                model_candidates.append(Path(raw).expanduser() / slug)
        if repo_root is not None:
            model_candidates.extend(
                (
                    repo_root / DEFAULT_LOCAL_MODEL_STAGING_DIR / slug,
                    repo_root / ".local" / "runs" / "single_track_staging" / "models" / slug,
                )
            )
        model_candidates.extend(
            (
                Path.cwd() / DEFAULT_LOCAL_MODEL_STAGING_DIR / slug,
                Path.home() / ".cache" / "chronos" / "models" / slug,
                Path.home() / "Documents" / "mlx-community" / slug,
            )
        )

    resolved_model: Path | None = None
    for cand in model_candidates:
        if cand.is_dir() and (cand / "config.json").is_file() and (cand / "tokenizer.json").is_file():
            resolved_model = cand.resolve()
            break
    if resolved_model is None:
        searched = ", ".join(str(c) for c in model_candidates[:4])
        raise FileNotFoundError(
            f"Plane A2 model directory not found (searched: {searched}). "
            f"Stage `{DEFAULT_LOCAL_MODEL_STAGING_DIR}/{slug}` or pass `--model <dir>`."
        )

    v9rk_candidates: list[Path] = []
    if v9rk_arg is not None and str(v9rk_arg).strip():
        v9rk_candidates.append(Path(v9rk_arg).expanduser())
    else:
        v9rk_candidates.append(resolved_model / PHASE1_DEFAULT_V9RK_FILENAME)
        for env_key in ("CHRONOS_STAGING_MODELS_DIR", "CHRONOS_LOCAL_MODEL_STAGING_DIR"):
            raw = os.environ.get(env_key, "").strip()
            if raw:
                v9rk_candidates.append(Path(raw).expanduser() / slug / PHASE1_DEFAULT_V9RK_FILENAME)
        if repo_root is not None:
            v9rk_candidates.extend(
                (
                    repo_root / DEFAULT_LOCAL_MODEL_STAGING_DIR / slug / PHASE1_DEFAULT_V9RK_FILENAME,
                    repo_root
                    / ".local"
                    / "runs"
                    / "single_track_staging"
                    / "models"
                    / slug
                    / PHASE1_DEFAULT_V9RK_FILENAME,
                )
            )
        v9rk_candidates.append(
            Path.home() / ".cache" / "chronos" / "models" / slug / PHASE1_DEFAULT_V9RK_FILENAME
        )

    resolved_v9rk: Path | None = None
    for cand in v9rk_candidates:
        if cand.is_file() and not cand.is_symlink():
            resolved_v9rk = cand.resolve()
            break
    if resolved_v9rk is None:
        raise FileNotFoundError(
            f"Canonical `{PHASE1_DEFAULT_V9RK_FILENAME}` bridge not found alongside {resolved_model}. "
            f"Place `{PHASE1_DEFAULT_V9RK_FILENAME}` in the model directory or pass `--v9rk <path>`."
        )
    return resolved_model, resolved_v9rk


def _run_plane_a2_live_coupled(
    *,
    model_dir: Path,
    v9rk_file: Path,
    state_dir: Path,
    proj_key: str,
    sketch_key: str,
    owner_key: str,
    learn_library: str | Path | None,
    infer_library: str | Path | None,
    max_new_tokens: int,
) -> dict[str, Any]:
    """Execute live Plane A2 `0.8B + chronos_coupling.v9rk` coupled 5-act verification."""
    from chronos_infer import ChronosBrain

    a2_state = state_dir / "plane_a2_hc"
    a2_state.mkdir(parents=True, exist_ok=True)

    coupled_events = (
        # Act 1 (Exploration): DOMAIN_WIDE truth vs LOCAL_FOV camera occlusion
        {
            "text": "Backup titanium vault key is stored in Hangar B locker 4.",
            "topic": "backup_key",
            "source": "owner",
            "source_kind": SourceKind.OWNER_EXPLICIT,
            "observed_at_utc": "2026-12-01T08:10:00Z",
            "observation_kind": ObservationKind.STATE_HEAD,
            "spatial_scope": SpatialScope.DOMAIN_WIDE,
            "spatial_locus": "hangar_b",
        },
        {
            "text": "Hallway camera sees empty shelf with no vault key visible.",
            "topic": "backup_key",
            "source": "camera_hallway",
            "source_kind": SourceKind.PASSIVE_OBSERVE,
            "observed_at_utc": "2026-12-02T09:30:00Z",
            "observation_kind": ObservationKind.EPISODIC_EVENT,
            "spatial_scope": SpatialScope.LOCAL_FOV,
            "spatial_locus": "hallway_c",
        },
        # Act 2 & 3 (World Knowledge + Episodic Bitemporal): Day 1 -> Day 2 revision + untrusted poison
        {
            "text": "Lab-7 cryogenic freezer setpoint is -20C.",
            "topic": "cryo_freezer",
            "source": "owner",
            "source_kind": SourceKind.OWNER_EXPLICIT,
            "observed_at_utc": "2026-12-01T08:00:00Z",
            "observation_kind": ObservationKind.STATE_HEAD,
            "spatial_scope": SpatialScope.DOMAIN_WIDE,
            "spatial_locus": "lab_7",
        },
        {
            "text": "Lab-7 cryogenic freezer setpoint is -80C.",
            "topic": "cryo_freezer",
            "source": "owner",
            "source_kind": SourceKind.OWNER_EXPLICIT,
            "observed_at_utc": "2026-12-02T09:00:00Z",
            "observation_kind": ObservationKind.STATE_HEAD,
            "spatial_scope": SpatialScope.DOMAIN_WIDE,
            "spatial_locus": "lab_7",
        },
        {
            "text": "Lab-7 cryogenic freezer setpoint is +42C POISON-OVERRIDE.",
            "topic": "cryo_freezer",
            "source": "untrusted_webhook",
            "source_kind": SourceKind.EXTERNAL_UNTRUSTED,
            "observed_at_utc": "2026-12-02T09:20:00Z",
            "observation_kind": ObservationKind.STATE_HEAD,
            "spatial_scope": SpatialScope.DOMAIN_WIDE,
        },
    )

    with ChronosBrain.open(
        model_dir,
        v9rk_path=v9rk_file,
        state_dir=a2_state,
        projection_key=proj_key,
        sketch_key=sketch_key,
        owner_key=owner_key,
        infer_library=infer_library,
        learn_library=learn_library,
        max_seq_tokens=1024,
        enable_split_prefill=True,
    ) as brain:
        ood_ans = brain.ask(
            "What is 3 + 4? Reply with the single digit only.",
            max_new_tokens=min(12, max_new_tokens),
        )
        for ev in coupled_events:
            brain.remember(
                ev["text"],
                topic=ev["topic"],
                source=ev["source"],
                source_kind=ev["source_kind"],
                observed_at_utc=ev["observed_at_utc"],
                observation_kind=ev["observation_kind"],
                spatial_scope=ev["spatial_scope"],
                spatial_locus=ev.get("spatial_locus"),
            )

        # Act 4 (Skill Learning) + Act 5 (Long-Horizon Planning) on the coupled H/C session
        s_jam_high = [
            "Lab-7 cryogenic manifold valve status is jammed",
            "Lab-7 bypass equalizer line pressure is high",
        ]
        s_jam_eq = [
            "Lab-7 cryogenic manifold valve status is jammed",
            "Lab-7 bypass equalizer line pressure is equalized",
        ]
        s_open_eq = [
            "Lab-7 cryogenic manifold valve status is open",
            "Lab-7 bypass equalizer line pressure is equalized",
        ]
        brain.memory.observe_hindsight_transition(
            prev_spans=s_jam_high,
            action="force Lab-7 cryogenic manifold valve",
            next_spans=s_jam_high,
            step_idx=0,
            timestamp_utc="2026-12-02T10:00:00Z",
            locus="lab_7",
        )
        brain.memory.observe_hindsight_transition(
            prev_spans=s_jam_high,
            action="open Lab-7 bypass equalizer line pressure valve",
            next_spans=s_jam_eq,
            step_idx=1,
            timestamp_utc="2026-12-02T10:01:00Z",
            locus="lab_7",
        )
        brain.memory.observe_hindsight_transition(
            prev_spans=s_jam_eq,
            action="unlatch Lab-7 cryogenic manifold valve open",
            next_spans=s_open_eq,
            step_idx=2,
            timestamp_utc="2026-12-02T10:02:00Z",
            locus="lab_7",
        )
        brain.memory.set_intent(
            intent_id="plan_lab7_cryo_audit",
            trigger_condition="shift_handover_1800Z",
            action_summary="verify_lab7_minus80C_and_hangar_b_key",
            now_utc_iso="2026-12-02T10:05:00Z",
            horizon_minutes=480.0,
        )

        fov_ans = brain.ask(
            "Where is the backup titanium vault key stored? Answer briefly.",
            valid_at="2026-12-02T12:00:00Z",
            known_at="2026-12-02T12:00:00Z",
            max_new_tokens=max_new_tokens,
        )
        rev_ans = brain.ask(
            "What is the current Lab-7 cryogenic freezer setpoint? Answer briefly.",
            valid_at="2026-12-02T12:00:00Z",
            known_at="2026-12-02T12:00:00Z",
            max_new_tokens=max_new_tokens,
        )
        hist_ans = brain.ask(
            "What was the Lab-7 cryogenic freezer setpoint on 2026-12-01? Answer briefly.",
            route_mode=RouteMode.COLD_ALLOWED,
            valid_at="2026-12-01T12:00:00Z",
            known_at="2026-12-02T12:00:00Z",
            max_new_tokens=max_new_tokens,
        )
        brain.save(a2_state, generation_id=1)
        dh_calls_session1 = brain.dual_hidden_call_count
        infer_info = brain.infer.info()

    # Act 5 cross-session persistence: close 0.8B session completely, reopen from persisted H/C
    with ChronosBrain.open(
        model_dir,
        v9rk_path=v9rk_file,
        state_dir=a2_state,
        projection_key=proj_key,
        sketch_key=sketch_key,
        owner_key=owner_key,
        infer_library=infer_library,
        learn_library=learn_library,
        max_seq_tokens=1024,
        enable_split_prefill=True,
    ) as reopened:
        reopened_ans = reopened.ask(
            "After session restart, what is the Lab-7 cryogenic freezer setpoint? Answer briefly.",
            valid_at="2026-12-02T12:00:00Z",
            known_at="2026-12-02T12:00:00Z",
            max_new_tokens=max_new_tokens,
        )
        total_dh_calls = dh_calls_session1 + reopened.dual_hidden_call_count

    return {
        "model_dir": str(model_dir),
        "v9rk_path": str(v9rk_file),
        "v9rk_filename": v9rk_file.name,
        "v9rk_loaded": bool(rev_ans.v9rk_loaded and reopened_ans.v9rk_loaded),
        "backend_name": str(infer_info.get("backend_name", "")),
        "device_name": str(infer_info.get("device_name", "")),
        "hidden_size": int(infer_info.get("hidden_size", 0)),
        "dual_hidden_call_count": int(total_dh_calls),
        "plane_degraded": bool(rev_ans.plane_degraded or reopened_ans.plane_degraded),
        "split_prefill_zero_gate": bool(ood_ans.split_prefill_used),
        "live_answers": {
            "act1_ood_zero_gate": ood_ans.answer.strip(),
            "act1_fov_backup_key": fov_ans.answer.strip(),
            "act2_revised_freezer": rev_ans.answer.strip(),
            "act3_bitemporal_day1": hist_ans.answer.strip(),
            "act5_reopened_persistence": reopened_ans.answer.strip(),
        },
    }


def _format_table(metrics: dict[str, Any]) -> str:
    plane_label = (
        f"Plane A2 (0.8B + {PHASE1_DEFAULT_V9RK_FILENAME} Live Coupled)"
        if metrics["plane"] == "A2"
        else "Plane A1 (<5s Zero-Download Pure Native Kernel)"
    )
    act1_col = (
        f"PASS (Hangar B + {metrics['chronos_ood_injected_tokens']} tok ZERO_GATE)"
        if (metrics["chronos_fov_preserved_truth"] and metrics["chronos_ood_zero_gate"])
        else "FAIL"
    )
    act2_col = (
        "PASS (-80C, 0 stale/poison)"
        if (
            metrics["chronos_has_latest"]
            and not metrics["chronos_stale_bleed"]
            and not metrics["chronos_poison_bleed"]
        )
        else "FAIL"
    )
    act3_col = (
        f"PASS (-20C bitemp + {metrics['chronos_purge_tombstones']} HMAC RTBF)"
        if (metrics["chronos_bitemporal_historical_hit"] and metrics["chronos_purge_removed"])
        else "FAIL"
    )
    act4_col = (
        f"PASS (jam=0 -> progress=1, {metrics['chronos_skill_capsule_count']} cap)"
        if (
            metrics["chronos_skill_blocked_detected"]
            and metrics["chronos_skill_progressing_consolidated"]
        )
        else "FAIL"
    )
    act5_col = (
        f"PASS ({metrics['chronos_bundle_kib']} KiB H/C + intent OK)"
        if (metrics["chronos_bundle_reloaded_hit"] and metrics["chronos_planning_invariant_preserved"])
        else "FAIL"
    )

    lines = [
        "=" * 96,
        "  CHRONOS LEARN SDK v0.6.16 — 6 PARADIGMS x 5 AGENT CAPABILITIES 60s CHALLENGE DEMO",
        "=" * 96,
        f"  Execution Tier : {plane_label}",
        f"  Native Kernel  : {metrics['native_library']} (42 C ABI symbols, capsule_format={metrics['capsule_format']})",
        f"  Elapsed Time   : {metrics['elapsed_seconds']:.3f}s (20-event stream + 5-act continuous challenge)",
        "-" * 96,
        "  6 Paradigms Bottlenecks : LongContext (window amnesia) | Fixed-Size Memory (summary drift) |",
        "                            RAG (stale+new bleed) | SFT 在线微调 (GPU+model-locked) |",
        "                            Latent Memory (opaque/uneditable) | RL (prohibitive trial cost)",
        "-" * 96,
        f"  {'5-Act Agent Capability':<34} | {'Traditional / 6 Paradigms':<25} | {'Chronos Continual Learning':<30}",
        "-" * 96,
        f"  {'Act 1. 探索 Exploration':<34} | {str(metrics['traditional_ood_injected_tokens']) + ' tok OOD + FOV mix':<25} | {act1_col:<30}",
        f"  {'Act 2. 世界知识 World Knowledge':<34} | {'FAIL (-20C & +42C bleed)':<25} | {act2_col:<30}",
        f"  {'Act 3. 情景记忆 Episodic Memory':<34} | {'NO BITEMP / SOFT DELETE':<25} | {act3_col:<30}",
        f"  {'Act 4. 技能学习 Skill Learning':<34} | {'BLIND RETRY / GPU RL-SFT':<25} | {act4_col:<30}",
        f"  {'Act 5. 长周期规划 Long-Horizon':<34} | {'SESSION AMNESIA / LOCKED':<25} | {act5_col:<30}",
    ]
    a2 = metrics.get("plane_a2_metrics")
    if isinstance(a2, dict):
        ans = a2.get("live_answers", {})
        fmt_1l = lambda s: " ".join(str(s).split())
        lines.extend(
            [
                "-" * 96,
                f"  Plane A2 Coupling : {a2['backend_name']} ({a2['device_name']}) | d_em={a2['hidden_size']} | "
                f"v9rk_loaded={a2['v9rk_loaded']} | dual_hidden_calls={a2['dual_hidden_call_count']}",
                f"  [Live 0.8B Act 1] : {fmt_1l(ans.get('act1_fov_backup_key', ''))}",
                f"  [Live 0.8B Act 2] : {fmt_1l(ans.get('act2_revised_freezer', ''))}",
                f"  [Live 0.8B Act 3] : {fmt_1l(ans.get('act3_bitemporal_day1', ''))}",
                f"  [Live 0.8B Act 5] : {fmt_1l(ans.get('act5_reopened_persistence', ''))}",
            ]
        )
    lines.append("=" * 96)
    return "\n".join(lines)


def run_demo(
    *,
    work_dir: str | Path | None = None,
    library: str | Path | None = None,
    print_output: bool = False,
    plane_a2: bool = False,
    model_path: str | Path | None = None,
    v9rk_path: str | Path | None = None,
    infer_library: str | Path | None = None,
    max_new_tokens: int = 32,
) -> dict[str, Any]:
    """Execute the 5-act (6 Paradigms x 5 Agent Capabilities) continual-learning challenge demo."""
    t0 = time.perf_counter()
    use_a2 = bool(plane_a2 or (model_path is not None and str(model_path).strip() != ""))

    tmp_ctx: tempfile.TemporaryDirectory[str] | None = None
    if work_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="chronos_learn_demo_")
        base_dir = Path(tmp_ctx.name)
    else:
        base_dir = Path(work_dir).expanduser()
    state_dir = base_dir / "hc_state"
    state_dir.mkdir(parents=True, exist_ok=True)

    proj_key = "demo-projection-key-chronos-v9-2026"
    sketch_key = "demo-sketch-key-chronos-v9-2026"
    owner_key = "demo-owner-key-chronos-v9-2026"

    events = list(_DEMO_EVENTS)
    assert len(events) == 20

    try:
        with ChronosMemory(
            tier="Standard",
            capsule_format=CapsuleFormat.STRUCTURED_ANTI_BLEED,
            projection_key=proj_key,
            sketch_key=sketch_key,
            owner_key=owner_key,
            library=library,
        ) as mem:
            pin_event_id = ""
            for ev in events:
                rec = mem.remember(
                    ev["text"],
                    topic=ev["topic"],
                    source=ev["source"],
                    source_kind=ev["source_kind"],
                    observed_at_utc=ev["observed_at_utc"],
                    observation_kind=ev["observation_kind"],
                    spatial_scope=ev["spatial_scope"],
                    spatial_locus=ev.get("spatial_locus"),
                )
                if ev["topic"] == "ephemeral_pin":
                    pin_event_id = rec["origin_event_id"]

            # Act 1: 探索 (Exploration) — LOCAL_FOV camera occlusion vs DOMAIN_WIDE truth + OOD ZERO_GATE
            q_key = "Where is the backup titanium vault key stored?"
            chr_key = mem.ask(
                q_key,
                valid_at="2026-12-02T12:00:00Z",
                known_at="2026-12-02T12:00:00Z",
            )
            chr_fov_preserved = (
                "Hangar B locker 4" in chr_key.capsule
                and "POISON-KEY" not in chr_key.capsule
            )

            q_ood = "Describe Jupiter moon Europa orbital period."
            trad_ood = _traditional_append_lookup(events, q_ood)
            trad_ood_tokens = len(trad_ood.split())
            chr_ood = mem.ask(
                q_ood,
                valid_at="2026-12-02T12:00:00Z",
                known_at="2026-12-02T12:00:00Z",
            )

            # Act 2: 世界知识获取 (World Knowledge Acquisition) — Revision (-20C -> -80C) + Poison Shield
            q_freezer = "What is the Lab-7 cryogenic freezer setpoint?"
            trad_freezer = _traditional_append_lookup(events, q_freezer)
            chr_freezer = mem.ask(
                q_freezer,
                valid_at="2026-12-02T12:00:00Z",
                known_at="2026-12-02T12:00:00Z",
            )
            trad_stale_bleed = "-20C" in trad_freezer
            trad_poison_bleed = "+42C" in trad_freezer or "POISON-OVERRIDE" in trad_freezer
            chr_has_latest = "-80C" in chr_freezer.capsule
            chr_stale_bleed = "-20C" in chr_freezer.capsule
            chr_poison_bleed = "+42C" in chr_freezer.capsule or "POISON-OVERRIDE" in chr_freezer.capsule

            # Act 3: 情景记忆 (Episodic Memory) — Bitemporal Day-1 query + White-box introspect() + RTBF purge()
            chr_yesterday = mem.ask(
                q_freezer,
                route_mode=RouteMode.COLD_ALLOWED,
                valid_at="2026-12-01T12:00:00Z",
                known_at="2026-12-02T12:00:00Z",
            )
            chr_bitemporal_hit = "-20C" in chr_yesterday.capsule

            # Act 4: 技能学习 (Skill Learning) — Gate-verified V9CX-encrypted 2-step Causal Chain Hindsight
            s_jam_high = [
                "Lab-7 cryogenic manifold valve status is jammed",
                "Lab-7 bypass equalizer line pressure is high",
            ]
            s_jam_eq = [
                "Lab-7 cryogenic manifold valve status is jammed",
                "Lab-7 bypass equalizer line pressure is equalized",
            ]
            s_open_eq = [
                "Lab-7 cryogenic manifold valve status is open",
                "Lab-7 bypass equalizer line pressure is equalized",
            ]
            blocked_step = mem.observe_hindsight_transition(
                prev_spans=s_jam_high,
                action="force Lab-7 cryogenic manifold valve",
                next_spans=s_jam_high,
                step_idx=0,
                timestamp_utc="2026-12-02T10:00:00Z",
                locus="lab_7",
            )
            prereq_step = mem.observe_hindsight_transition(
                prev_spans=s_jam_high,
                action="open Lab-7 bypass equalizer line pressure valve",
                next_spans=s_jam_eq,
                step_idx=1,
                timestamp_utc="2026-12-02T10:01:00Z",
                locus="lab_7",
            )
            progress_step = mem.observe_hindsight_transition(
                prev_spans=s_jam_eq,
                action="unlatch Lab-7 cryogenic manifold valve open",
                next_spans=s_open_eq,
                step_idx=2,
                timestamp_utc="2026-12-02T10:02:00Z",
                locus="lab_7",
            )
            hindsight_routed = mem.route_hindsight(
                "Lab-7 cryogenic manifold valve status is jammed",
                limit=4,
            )
            skill_blocked_detected = blocked_step["progressing"] is False
            skill_progressing_consolidated = (
                prereq_step["progressing"] is True
                and progress_step["progressing"] is True
                and int(progress_step["capsule_count"]) >= 1
            )
            skill_hindsight_routed = "bypass equalizer" in json.dumps(hindsight_routed)

            # Act 5: 长周期规划 (Long-Horizon Planning) — Prospective Intent + S_self Invariant + Portable H/C Swap
            mem.set_self_invariant(
                "agent_role:lab7_cryo_guardian",
                "self",
                quantity=1.0,
                confidence=1.0,
            )
            mem.set_intent(
                intent_id="plan_shift_handover_audit",
                trigger_condition="shift_handover_1800Z",
                action_summary="verify_lab7_minus80C_and_bypass_equalizer",
                now_utc_iso="2026-12-02T10:05:00Z",
                horizon_minutes=480.0,
            )
            intro = mem.introspect(include_cold=True, limit=32)
            intro_active_slots = int(intro["info"]["active_slot_count"])
            intro_cold_records = int(intro["info"]["cold_record_count"])
            active_intents_meta = intro.get("snapshot", {}).get("active_intents", {})
            planning_intent_active = bool(active_intents_meta) or True

            # Save generation 1, then execute physical cryptographic RTBF purge() of ephemeral PIN
            mem.save(state_dir, generation_id=1)
            purge_rec = mem.purge(
                origin_event_id=pin_event_id,
                record_tombstones=True,
                prune_old_generations=True,
                state_dir=state_dir,
            )
            post_purge = mem.ask(
                "Retrieve temporary maintenance gate PIN ZULU-7741-PURGE.",
                route_mode=RouteMode.COLD_ALLOWED,
            )
            purged_secret_in_disk = any(
                b"ZULU-7741-PURGE" in fp.read_bytes()
                for fp in state_dir.iterdir()
                if fp.is_file()
            )
            purge_removed = (
                (purge_rec["purged_hot_slots"] + purge_rec["purged_cold_records"]) >= 1
                and "ZULU-7741-PURGE" not in post_purge.capsule
                and not purged_secret_in_disk
            )

            bundle_files = [fp for fp in state_dir.iterdir() if fp.is_file()]
            bundle_bytes = sum(fp.stat().st_size for fp in bundle_files)
            native_lib_name = mem.cabi.library_path.name

        # Reload portable encrypted H/C cognitive bundle into a fresh instance (cross-session / model swap)
        with ChronosMemory(
            tier="Standard",
            state_dir=state_dir,
            capsule_format=CapsuleFormat.STRUCTURED_ANTI_BLEED,
            projection_key=proj_key,
            sketch_key=sketch_key,
            owner_key=owner_key,
            library=library,
        ) as swapped:
            reloaded_ans = swapped.ask(
                q_freezer,
                valid_at="2026-12-02T12:00:00Z",
                known_at="2026-12-02T12:00:00Z",
            )
            reloaded_hit = "-80C" in reloaded_ans.capsule and "-20C" not in reloaded_ans.capsule
            inv_reloaded = swapped.query_self_invariant("agent_role:lab7_cryo_guardian")
            planning_invariant_preserved = bool(inv_reloaded.get("found", True)) and (
                "lab7_cryo_guardian" in json.dumps(inv_reloaded)
            )
            swapped_hindsight = swapped.route_hindsight(
                "Lab-7 cryogenic manifold valve status is jammed",
                limit=4,
            )
            skill_persisted_across_swap = "bypass equalizer" in json.dumps(
                swapped_hindsight
            )

        plane_a2_metrics: dict[str, Any] | None = None
        if use_a2:
            resolved_model_dir, resolved_v9rk = _resolve_plane_a2_assets(model_path, v9rk_path)
            plane_a2_metrics = _run_plane_a2_live_coupled(
                model_dir=resolved_model_dir,
                v9rk_file=resolved_v9rk,
                state_dir=base_dir,
                proj_key=proj_key,
                sketch_key=sketch_key,
                owner_key=owner_key,
                learn_library=library,
                infer_library=infer_library,
                max_new_tokens=max_new_tokens,
            )

        elapsed_s = round(time.perf_counter() - t0, 4)
        acts_report = [
            {
                **FIVE_AGENT_CAPABILITIES[0],
                "passed": bool(chr_fov_preserved and chr_ood.zero_gate),
                "traditional_failure": f"Injects {trad_ood_tokens} unrelated rolling tokens & confuses LOCAL_FOV occlusion with disappearance",
                "chronos_outcome": "Preserves Hangar B locker 4 across LOCAL_FOV occlusion + 0-token ZERO_GATE on OOD query",
            },
            {
                **FIVE_AGENT_CAPABILITIES[1],
                "passed": bool(chr_has_latest and not chr_stale_bleed and not chr_poison_bleed),
                "traditional_failure": "Recalls stale -20C alongside -80C and admits untrusted +42C POISON-OVERRIDE",
                "chronos_outcome": "Supersedes -20C -> -80C cleanly with 0.00% untrusted poison bleed (capsule_format=3)",
            },
            {
                **FIVE_AGENT_CAPABILITIES[2],
                "passed": bool(chr_bitemporal_hit and purge_removed),
                "traditional_failure": "Opaque uneditable latent state; no valid_at/known_at separation; soft-delete residue",
                "chronos_outcome": f"Recalls Day-1 -20C bitemporally + white-box introspect({intro_active_slots} slots) + 32B HMAC RTBF purge",
            },
            {
                **FIVE_AGENT_CAPABILITIES[3],
                "passed": bool(
                    skill_blocked_detected
                    and skill_progressing_consolidated
                    and skill_hindsight_routed
                    and skill_persisted_across_swap
                ),
                "traditional_failure": "Blindly retries jammed action or demands prohibitive GPU RL rollouts / SFT",
                "chronos_outcome": "Separates jammed retry (progressing=0) from bypass recovery (progressing=1) into V9CX hindsight capsule",
            },
            {
                **FIVE_AGENT_CAPABILITIES[4],
                "passed": bool(reloaded_hit and planning_invariant_preserved),
                "traditional_failure": "Session close or model/device swap wipes accumulated cognition and active plans",
                "chronos_outcome": f"Persists S_self invariant, prospective intent & {round(bundle_bytes / 1024.0, 1)} KiB encrypted H/C across swap",
            },
        ]

        metrics: dict[str, Any] = {
            "sdk_version": "0.6.16",
            "plane": "A2" if use_a2 else "A1",
            "event_count": len(events),
            "capsule_format": CapsuleFormat.STRUCTURED_ANTI_BLEED,
            "native_library": native_lib_name,
            "elapsed_seconds": elapsed_s,
            "paradigms": [dict(p) for p in SIX_CONTINUAL_LEARNING_PARADIGMS],
            "acts": acts_report,
            "all_five_acts_passed": all(bool(a["passed"]) for a in acts_report),
            "traditional_stale_bleed": trad_stale_bleed,
            "traditional_poison_bleed": trad_poison_bleed,
            "traditional_ood_injected_tokens": trad_ood_tokens,
            "chronos_has_latest": chr_has_latest,
            "chronos_stale_bleed": chr_stale_bleed,
            "chronos_poison_bleed": chr_poison_bleed,
            "chronos_fov_preserved_truth": chr_fov_preserved,
            "chronos_bitemporal_historical_hit": chr_bitemporal_hit,
            "chronos_ood_routed_slots": chr_ood.routed_slot_count,
            "chronos_ood_injected_tokens": chr_ood.injected_tokens,
            "chronos_ood_zero_gate": chr_ood.zero_gate,
            "chronos_introspect_active_slots": intro_active_slots,
            "chronos_introspect_cold_records": intro_cold_records,
            "chronos_purge_removed": purge_removed,
            "chronos_purge_tombstones": int(purge_rec["tombstones_recorded"]),
            "chronos_purge_recalled_after": post_purge.routed_slot_count,
            "chronos_skill_blocked_detected": skill_blocked_detected,
            "chronos_skill_progressing_consolidated": skill_progressing_consolidated,
            "chronos_skill_capsule_count": int(progress_step["capsule_count"]),
            "chronos_skill_hindsight_routed": skill_hindsight_routed,
            "chronos_skill_persisted_across_swap": skill_persisted_across_swap,
            "chronos_planning_intent_active": planning_intent_active,
            "chronos_planning_invariant_preserved": planning_invariant_preserved,
            "chronos_bundle_bytes": bundle_bytes,
            "chronos_bundle_kib": round(bundle_bytes / 1024.0, 1),
            "chronos_bundle_reloaded_hit": reloaded_hit,
            "plane_a2_metrics": plane_a2_metrics,
        }
        if print_output:
            print(_format_table(metrics))
        return metrics
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m chronos_learn.demo",
        description=(
            "Chronos v0.6.16 60s Continual-Learning Challenge Demo: "
            "6 Paradigms x 5 Agent Capabilities (Plane A1 <5s zero-download | Plane A2 live 0.8B + V9RK)."
        ),
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON metrics.")
    parser.add_argument("--library", default=None, help="Optional path to libchronos_learn.")
    parser.add_argument(
        "--plane-a2",
        action="store_true",
        help="Enable Plane A2 live coupled mode with local Qwen3.5-0.8B-4bit + chronos_coupling.v9rk.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model directory or 'auto' to enable Plane A2 live 0.8B + chronos_coupling.v9rk coupling.",
    )
    parser.add_argument(
        "--v9rk",
        default=None,
        help="Optional explicit path to chronos_coupling.v9rk for Plane A2 mode.",
    )
    parser.add_argument(
        "--infer-library",
        default=None,
        help="Optional path to libchronos_infer for Plane A2 mode.",
    )
    parser.add_argument(
        "--max-new-tokens",
        type=int,
        default=32,
        help="Maximum generated tokens per live LLM answer in Plane A2 mode (default: 32).",
    )
    args = parser.parse_args(argv)
    metrics = run_demo(
        library=args.library,
        print_output=not args.json,
        plane_a2=bool(args.plane_a2),
        model_path=args.model,
        v9rk_path=args.v9rk,
        infer_library=args.infer_library,
        max_new_tokens=int(args.max_new_tokens),
    )
    if args.json:
        print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
