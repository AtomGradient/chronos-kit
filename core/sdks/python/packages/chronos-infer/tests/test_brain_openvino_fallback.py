# Copyright (c) 2026 AtomGradient
"""Unit and live-OpenVINO tests for `ChronosBrain` static OpenVINO IR Tier-2 fallback."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from chronos_infer import BackendKind, ChronosBrain, ChronosInferError, DualHiddenTap, InferOutput, LLMSession


class _StubMemory:
    def __init__(self, *, has_bridge: bool = True, d_em: int = 1024) -> None:
        self.closed = False
        self.capsule_format = 3
        self._has_bridge = has_bridge
        self._d_em = d_em
        self.arbiter_cb: Any = "UNSET"
        self.purge_cb: Any = None
        self.tau_ambig: float = 0.0
        self.loaded_v9ek: list[str] = []
        self.loaded_v9rk: list[str] = []
        self.remember_calls: list[dict[str, Any]] = []

    def set_capsule_format(self, fmt: int) -> None:
        self.capsule_format = int(fmt)

    def info(self) -> dict[str, Any]:
        return {
            "has_v9rk_bridge": self._has_bridge,
            "v9rk_d_em": self._d_em if self._has_bridge else 0,
            "active_slot_count": 1,
        }

    def load_v9rk_bridge(self, path: str | Path) -> None:
        self.loaded_v9rk.append(str(path))
        self._has_bridge = True

    def load_v9ek_fast_kernel(self, path: str | Path) -> None:
        self.loaded_v9ek.append(str(path))

    def set_latent_arbiter_callback(
        self,
        arbiter_cb: Any,
        purge_evict_cb: Any,
        *,
        tau_ambig: float = 0.42,
    ) -> None:
        self.arbiter_cb = arbiter_cb
        self.purge_cb = purge_evict_cb
        self.tau_ambig = float(tau_ambig)

    def remember(self, text: str, **kwargs: Any) -> dict[str, Any]:
        oid = f"oid_{len(self.remember_calls) + 1}"
        rec = {"origin_event_id": oid, "relation_to_prior": 4 if self.remember_calls else 0, "text": text, **kwargs}
        self.remember_calls.append(rec)
        return dict(rec)

    def recall(self, question: str, **kwargs: Any) -> dict[str, Any]:
        latest = self.remember_calls[-1]["text"] if self.remember_calls else ""
        return {
            "routed_slot_count": 1 if latest else 0,
            "capsule": latest,
            "capsule_format": self.capsule_format,
        }

    def close(self) -> None:
        self.closed = True


class _StubInfer:
    def __init__(
        self,
        *,
        active_backend: int = int(BackendKind.OPENVINO),
        backend_name: str = "openvino",
        tap_err_code: int | None = -95,
        arbiter_err_code: int | None = -95,
    ) -> None:
        self.closed = False
        self.dual_hidden_call_count = 0
        self._active_backend = int(active_backend)
        self._backend_name = backend_name
        self._tap_err_code = tap_err_code
        self._arbiter_err_code = arbiter_err_code
        self.evicted_oids: list[str] = []

    def info(self) -> dict[str, Any]:
        return {
            "active_backend": self._active_backend,
            "backend_name": self._backend_name,
            "device_name": "CPU",
            "hidden_size": 1024,
            "has_v9rk_bridge": True,
        }

    def capture_dual_hidden_sequence(self, text: str, **kwargs: Any) -> DualHiddenTap:
        if self._tap_err_code is not None:
            raise ChronosInferError("chronos_infer_session_capture_dual_hidden_f32", self._tap_err_code, "stub tap error")
        self.dual_hidden_call_count += 1
        return DualHiddenTap(
            e0=[0.0] * 1024,
            hm=[0.0] * 1024,
            hidden_size=1024,
            token_count=1,
            call_count=self.dual_hidden_call_count,
            is_sequence=True,
            learn_packed_ntok=1,
        )

    def eval_soft_prefix_arbiter(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self._arbiter_err_code is not None:
            raise ChronosInferError("chronos_infer_session_eval_soft_prefix_arbiter_f32", self._arbiter_err_code, "stub sp error")
        return {"decision": {"arbiter_class": 2, "src_mask": 1, "dst_mask": 1, "calibrated_confidence": 0.9, "generated_tokens": 0, "arbiter_model_fp64": 1}}

    def eval_latent_arbiter(self, cands: list[dict[str, Any]], *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self._arbiter_err_code is not None:
            raise ChronosInferError("chronos_infer_session_eval_latent_arbiter_f32", self._arbiter_err_code, "stub lat error")
        return {
            "decisions": [
                {"arbiter_class": 2, "src_mask": 1, "dst_mask": 1, "calibrated_confidence": 0.9, "generated_tokens": 0, "arbiter_model_fp64": 1}
                for _ in cands
            ]
        }

    def evict_slot_fast_state(self, *, em_cache_dir: Any, origin_event_id: str) -> None:
        self.evicted_oids.append(origin_event_id)

    def answer_with_capsule(self, capsule: str | None, question: str, **kwargs: Any) -> InferOutput:
        return InferOutput(
            text=capsule or "",
            prompt_tokens=8,
            generated_tokens=4,
            memo_hit=False,
            active_backend=self._active_backend,
            prefill_ms=1.0,
            decode_ms=1.0,
            total_ms=2.0,
            decode_tokens_per_sec=100.0,
            peak_rss_bytes=0,
            finish_reason="stop",
            backend_name=self._backend_name,
            device_name="CPU",
        )

    def close(self) -> None:
        self.closed = True


def test_static_openvino_skips_tier2_arbiter_and_preserves_purge_hook() -> None:
    mem = _StubMemory()
    infer = _StubInfer(active_backend=int(BackendKind.OPENVINO), backend_name="openvino")
    with ChronosBrain(memory=mem, infer=infer, owns_memory=False, owns_infer=False) as brain:  # type: ignore[arg-type]
        assert brain.tier2_arbiter_mounted is False
        assert brain.tier2_arbiter_disabled_reason == "backend_unsupported_rc_-95"
        assert mem.arbiter_cb is None
        assert callable(mem.purge_cb)
        mem.purge_cb("oid_evict_1")
        assert infer.evicted_oids == ["oid_evict_1"]

        rec = brain.remember("Lab-7 freezer setpoint is -20C.", topic="lab7_freezer")
        assert rec["plane_degraded"] is True
        assert rec["plane_degraded_reason"] == "backend_unsupported_rc_-95"
        assert rec["d_hidden"] == 0


def test_dynamic_openvino_mounts_tier2_arbiter_and_enables_plane_a2() -> None:
    mem = _StubMemory()
    infer = _StubInfer(
        active_backend=int(BackendKind.OPENVINO),
        backend_name="openvino",
        tap_err_code=None,
        arbiter_err_code=None,
    )
    with ChronosBrain(memory=mem, infer=infer, owns_memory=False, owns_infer=False) as brain:  # type: ignore[arg-type]
        assert brain.tier2_arbiter_mounted is True
        assert brain.tier2_arbiter_disabled_reason == ""
        assert callable(mem.arbiter_cb)
        assert callable(mem.purge_cb)

        rec = brain.remember("Lab-7 freezer setpoint is -80C.", topic="lab7_freezer")
        assert rec["plane_degraded"] is False
        assert rec["plane_degraded_reason"] == ""
        assert rec["d_hidden"] == 1024
        assert brain.tier2_arbiter_mounted is True

        ans = brain.ask("What is the Lab-7 freezer setpoint?")
        assert ans.plane_degraded is False
        assert ans.routed_slot_count == 1
        assert "-80C" in ans.capsule


@pytest.mark.parametrize(
    ("backend_kind", "backend_name"),
    [
        (int(BackendKind.APPLE_METAL), "metal"),
        (int(BackendKind.CUDA), "cuda"),
        (int(BackendKind.VULKAN), "vulkan"),
        (int(BackendKind.CPU_SIMD), "cpu_simd"),
    ],
)
def test_dynamic_backends_preserve_full_tier2_vsp1_mounting(backend_kind: int, backend_name: str) -> None:
    mem = _StubMemory()
    infer = _StubInfer(
        active_backend=backend_kind,
        backend_name=backend_name,
        tap_err_code=None,
        arbiter_err_code=None,
    )
    with ChronosBrain(memory=mem, infer=infer, owns_memory=False, owns_infer=False) as brain:  # type: ignore[arg-type]
        assert brain.tier2_arbiter_mounted is True
        assert brain.tier2_arbiter_disabled_reason == ""
        assert callable(mem.arbiter_cb)
        rec = brain.remember("Lab-7 freezer setpoint is -80C.")
        assert rec["plane_degraded"] is False
        assert brain.tier2_arbiter_mounted is True


def test_dynamic_rc_minus_95_detaches_arbiter_without_swallowing_other_errors() -> None:
    # 1. Non-OpenVINO backend hitting -95 on hidden tap immediately detaches _arbiter_cb before memory.remember()
    mem = _StubMemory()
    infer_95 = _StubInfer(active_backend=int(BackendKind.CPU_SIMD), backend_name="custom_static", tap_err_code=-95)
    with ChronosBrain(memory=mem, infer=infer_95, owns_memory=False, owns_infer=False) as brain:  # type: ignore[arg-type]
        assert brain.tier2_arbiter_mounted is True
        assert callable(mem.arbiter_cb)
        rec = brain.remember("Setpoint updated to -20C.")
        assert rec["plane_degraded"] is True
        assert rec["plane_degraded_reason"] == "backend_unsupported_rc_-95"
        assert brain.tier2_arbiter_mounted is False
        assert brain.tier2_arbiter_disabled_reason == "backend_unsupported_rc_-95"
        assert mem.arbiter_cb is None
        assert callable(mem.purge_cb)

    # 2. Direct _arbiter_cb invocation hitting -95 detaches _arbiter_cb cleanly
    mem_cb = _StubMemory()
    infer_cb_95 = _StubInfer(
        active_backend=int(BackendKind.CPU_SIMD),
        backend_name="custom_static",
        tap_err_code=None,
        arbiter_err_code=-95,
    )
    with ChronosBrain(memory=mem_cb, infer=infer_cb_95, owns_memory=False, owns_infer=False) as brain_cb:  # type: ignore[arg-type]
        assert brain_cb.tier2_arbiter_mounted is True
        cb_fn = mem_cb.arbiter_cb
        rc, decs = cb_fn([{"origin_event_id": "oid_1", "spans_z128": [0.1] * 256}], 1, 0, 1.0, [{"byte_or_box_start": 0, "byte_or_box_end": 4}], [0.1] * 256)
        assert rc == -95 and decs == []
        assert brain_cb.tier2_arbiter_mounted is False
        assert mem_cb.arbiter_cb is None

    # 3. Unrelated errors (-22, -403) are never swallowed and do not silently detach Tier-2 arbiter
    mem_err = _StubMemory()
    infer_err = _StubInfer(active_backend=int(BackendKind.CPU_SIMD), backend_name="cpu_simd", tap_err_code=-22)
    with ChronosBrain(memory=mem_err, infer=infer_err, owns_memory=False, owns_infer=False) as brain_err:  # type: ignore[arg-type]
        with pytest.raises(ChronosInferError) as exc_info:
            brain_err.remember("Corrupted tap input.")
        assert exc_info.value.code == -22
        assert brain_err.tier2_arbiter_mounted is True
        assert callable(mem_err.arbiter_cb)

    # 4. OpenVINO probe treats -22 as dynamic-capable, and propagates unexpected errors (-403 / -426)
    mem_ov22 = _StubMemory()
    infer_ov22 = _StubInfer(
        active_backend=int(BackendKind.OPENVINO),
        backend_name="openvino",
        tap_err_code=None,
        arbiter_err_code=-22,
    )
    with ChronosBrain(memory=mem_ov22, infer=infer_ov22, owns_memory=False, owns_infer=False) as brain_ov22:  # type: ignore[arg-type]
        assert brain_ov22.tier2_arbiter_mounted is True

    mem_ov403 = _StubMemory()
    infer_ov403 = _StubInfer(
        active_backend=int(BackendKind.OPENVINO),
        backend_name="openvino",
        tap_err_code=None,
        arbiter_err_code=-403,
    )
    with pytest.raises(ChronosInferError) as exc_ov403:
        ChronosBrain(memory=mem_ov403, infer=infer_ov403, owns_memory=False, owns_infer=False)  # type: ignore[arg-type]
    assert exc_ov403.value.code == -403


def test_open_routes_openvino_ir_to_open_openvino_and_defers_v9ek_until_multimodal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ov_dir = tmp_path / "Qwen3.5-Chronos-0.8B-OpenVINO-INT4"
    ov_dir.mkdir(parents=True)
    (ov_dir / "openvino_language_model.xml").write_text("<net/>", encoding="utf-8")
    (ov_dir / "openvino_language_model.bin").write_bytes(b"\x00" * 16)
    ek_file = tmp_path / "chronos_epistemic_fast_kernel.v9ek"
    ek_file.write_bytes(b"V9EK" * 4)

    opened_via_auto: list[tuple[Path, Any]] = []
    opened_via_ov: list[Path] = []
    stub_static_infer = _StubInfer(active_backend=int(BackendKind.OPENVINO), backend_name="openvino")
    stub_dynamic_infer = _StubInfer(
        active_backend=int(BackendKind.OPENVINO),
        backend_name="openvino",
        tap_err_code=None,
        arbiter_err_code=None,
    )

    def _fake_open_auto(cls_or_mpath: Any, *args: Any, **kwargs: Any) -> Any:
        opened_via_auto.append((Path(cls_or_mpath), kwargs.get("backend")))
        return stub_dynamic_infer

    def _fake_open_openvino(cls_or_mdir: Any, *args: Any, **kwargs: Any) -> Any:
        opened_via_ov.append(Path(cls_or_mdir))
        return stub_static_infer

    monkeypatch.setattr(LLMSession, "open", _fake_open_auto)
    monkeypatch.setattr(LLMSession, "open_openvino", _fake_open_openvino)

    # 1. Default backend=AUTO propagates unchanged to LLMSession.open -> V9HardwareRouter,
    #    and dynamic OpenVINO mounts Tier-2 + .v9ek immediately.
    stub_mem_dyn = _StubMemory()
    with ChronosBrain.open(ov_dir, memory=stub_mem_dyn) as dyn_brain:
        assert opened_via_auto == [(ov_dir, BackendKind.AUTO)]
        assert opened_via_ov == []
        assert dyn_brain.tier2_arbiter_mounted is True
        assert dyn_brain.tier2_arbiter_disabled_reason == ""
        assert stub_mem_dyn.loaded_v9ek == [str(ek_file)]

    # 2. Explicit backend="openvino" on static OpenVINO (-95) detaches Tier-2 and defers .v9ek until multimodal.
    stub_mem = _StubMemory()
    with ChronosBrain.open(ov_dir, backend=BackendKind.OPENVINO, memory=stub_mem) as brain:
        assert opened_via_ov == [ov_dir]
        assert brain.tier2_arbiter_mounted is False
        assert brain.tier2_arbiter_disabled_reason == "backend_unsupported_rc_-95"
        assert stub_mem.arbiter_cb is None
        # Static OpenVINO IR (-95) defers .v9ek so Plane-A1 hash vectors never hit neural .v9ek
        assert stub_mem.loaded_v9ek == []

        class _DummyVLM:
            v9rk_path = None

            def close(self) -> None:
                pass

        brain.attach_vlm(_DummyVLM())  # type: ignore[arg-type]
        assert stub_mem.loaded_v9ek == [str(ek_file)]


def test_live_openvino_int4_out_of_the_box_revision(tmp_path: Path) -> None:
    raw_dir = os.environ.get("CHRONOS_OPENVINO_LLM_MODEL_DIR", "").strip()
    if not raw_dir:
        pytest.skip("Set CHRONOS_OPENVINO_LLM_MODEL_DIR to run live OpenVINO INT4 ChronosBrain revision verification")
    model_dir = Path(raw_dir).expanduser()
    assert model_dir.is_dir(), f"Missing OpenVINO model dir: {model_dir}"

    infer_lib = os.environ.get("CHRONOS_INFER_LIBRARY", "").strip() or None
    learn_lib = os.environ.get("CHRONOS_LEARN_LIBRARY", "").strip() or None

    with ChronosBrain.open(
        model_dir,
        state_dir=tmp_path / "ov_brain_state",
        infer_library=infer_lib,
        learn_library=learn_lib,
    ) as brain:
        is_dynamic = brain.tier2_arbiter_mounted
        if not is_dynamic:
            assert brain.tier2_arbiter_disabled_reason == "backend_unsupported_rc_-95"

        r1 = brain.remember(
            "Lab-7 ultra-low freezer setpoint is -80C.",
            observed_at_utc="2026-08-14T10:00:00.000Z",
        )
        r2 = brain.remember(
            "Lab-7 ultra-low freezer setpoint is -20C.",
            observed_at_utc="2026-08-14T10:05:00.000Z",
        )
        assert r1["plane_degraded"] is (not is_dynamic)
        assert r2["plane_degraded"] is (not is_dynamic)
        assert int(r2["relation_to_prior"]) == 4

        tel = brain.get_epistemic_telemetry()
        assert int(tel["tier2_deferred"]) == 0
        assert int(tel["tier2_deferred_count"]) == 0

        reply = brain.ask("What is the current Lab-7 ultra-low freezer setpoint? Answer concisely.", max_new_tokens=256)
        assert reply.routed_slot_count == 1
        assert "-80" not in reply.capsule
        assert "-20" in reply.capsule
        assert "-80" not in reply.answer
        assert "-20" in reply.answer


def test_ask_and_decide_action_degrade_cleanly_on_openvino_and_unattached_v9pp() -> None:
    # 1. Static OpenVINO session: ask() and decide_action() degrade cleanly without raising -95
    mem_ov = _StubMemory()
    infer_ov = _StubInfer(active_backend=int(BackendKind.OPENVINO), backend_name="openvino")
    with ChronosBrain(memory=mem_ov, infer=infer_ov, owns_memory=False, owns_infer=False) as brain_ov:  # type: ignore[arg-type]
        brain_ov.remember("Active routing channel is ROUTE_BETA.")
        ans = brain_ov.ask("Which routing channel is active?", use_polarity_port=True)
        assert ans.polarity_port_used is False
        assert "ROUTE_BETA" in ans.answer

        dec = brain_ov.decide_action(
            "Which routing channel should be selected?",
            ["ROUTE_ALPHA", "ROUTE_BETA"],
        )
        assert dec.polarity_port_used is False
        assert dec.degraded_reason == "openvino_static_ir_no_v9pp"
        assert dec.best_action == "ROUTE_BETA"
        assert dec.polarity_telemetry["last_prefill_port_calls"] == 0

    # 2. Session without attached .v9pp (e.g. Gemma-4-Chronos-E2B-4bit): degrades cleanly with polarity_port_used == False
    mem_g4 = _StubMemory(d_em=1536)
    infer_g4 = _StubInfer(
        active_backend=int(BackendKind.APPLE_METAL),
        backend_name="apple_metal",
        tap_err_code=None,
        arbiter_err_code=None,
    )
    with ChronosBrain(memory=mem_g4, infer=infer_g4, owns_memory=False, owns_infer=False) as brain_g4:  # type: ignore[arg-type]
        brain_g4.remember("Fallback valve is VALVE_SECONDARY.")
        ans_g4 = brain_g4.ask("Which valve is active?")
        assert ans_g4.polarity_port_used is False
        dec_g4 = brain_g4.decide_action("Choose valve:", ["VALVE_PRIMARY", "VALVE_SECONDARY"])
        assert dec_g4.polarity_port_used is False
        assert dec_g4.degraded_reason == "v9pp_not_attached"
        assert dec_g4.best_action == "VALVE_SECONDARY"
