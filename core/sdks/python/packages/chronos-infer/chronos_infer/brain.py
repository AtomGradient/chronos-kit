# Copyright (c) 2026 AtomGradient
"""5-line unified `ChronosBrain` facade coupling `chronos-learn` (`H/C`) + `chronos-infer` (`E_m`).

Defaults to `capsule_format = 3` (`CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED`),
invokes `[T x H]` sequence dual-hidden tap (`P1` 4-role span pooler + `P2` calibrated
relation kernel + `P4` causal value-span NLL surprisal) on `remember()`, executes
lossless Split-Prefill `ZERO_GATE` (`P3`) + `format=3` anti-bleed capsule routing on
`ask()`, and emits explicit `plane_degraded` telemetry whenever a backend cannot
provide `Plane A2` continuous hidden states.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
from typing import Any, Callable, Sequence

from ._cabi import BackendKind, ChronosInferError, ColockMode
from .coupling import encode_v9ms_soft_summary_bytes, v9ms_modal_filename
from .sessions import ASRSession, DualHiddenTap, InferOutput, LLMSession, VLMSession


def _is_openvino_backend(infer: Any) -> bool:
    """Return True when `infer` is bound to the OpenVINO backend."""
    if not hasattr(infer, "info"):
        return False
    try:
        info = infer.info()
    except Exception:
        return False
    if not isinstance(info, dict):
        return False
    active_b = info.get("active_backend")
    try:
        if active_b is not None and int(active_b) == int(BackendKind.OPENVINO):
            return True
    except (TypeError, ValueError):
        pass
    return str(info.get("backend_name", "")).strip().lower() == "openvino"


def _infer_is_static_openvino(infer: Any) -> bool:
    """Probe whether an OpenVINO session lacks dynamic hidden-tap / soft-prefix support (`-95`)."""
    if not _is_openvino_backend(infer):
        return False
    if not hasattr(infer, "eval_soft_prefix_arbiter"):
        return False
    try:
        infer.eval_soft_prefix_arbiter("", "")
        return False
    except ChronosInferError as exc:
        if exc.code == -95 and "VSP1" not in str(exc.detail):
            return True
        if exc.code == -22 or (exc.code == -95 and "VSP1" in str(exc.detail)):
            return False
        raise


@dataclass(frozen=True)
class BrainAnswer:
    """Structured end-to-end continual-learning + inference answer from `ChronosBrain`."""

    question: str
    answer: str
    capsule: str
    routed_slot_count: int
    capsule_format: int
    dual_hidden_call_count: int
    v9rk_loaded: bool
    infer_output: InferOutput
    raw_readout: dict[str, Any]
    plane_degraded: bool = False
    plane_degraded_reason: str = ""
    split_prefill_used: bool = False


class ChronosBrain:
    """Unified 5-line continual-learning + native-inference facade.

    Example::

        with ChronosBrain.open(model_path="./Qwen3.5-Chronos-0.8B-4bit", v9rk_path="./chronos_coupling.v9rk") as brain:
            brain.remember("Lab-7 freezer setpoint is -80C.", topic="lab7_freezer")
            reply = brain.ask("What is the Lab-7 freezer setpoint?")
            print(reply.answer)
    """

    def __init__(
        self,
        *,
        memory: Any,
        infer: LLMSession,
        owns_memory: bool = True,
        owns_infer: bool = True,
        vlm_session: VLMSession | None = None,
        asr_session: ASRSession | None = None,
        owns_vlm: bool = False,
        owns_asr: bool = False,
        use_dual_hidden: bool = True,
        target_layer: int = -1,
        enable_split_prefill: bool = True,
        em_cache_dir: str | Path | None = None,
        tau_ambig: float = 0.42,
        model_dir: str | Path | None = None,
        infer_library: str | Path | None = None,
        deferred_v9ek_path: str | Path | None = None,
    ) -> None:
        self._memory = memory
        self._infer = infer
        self._owns_memory = owns_memory
        self._owns_infer = owns_infer
        self._vlm: VLMSession | None = vlm_session
        self._asr: ASRSession | None = asr_session
        self._owns_vlm = bool(owns_vlm)
        self._owns_asr = bool(owns_asr)
        self._model_dir: Path | None = Path(model_dir).expanduser() if model_dir is not None else None
        self._infer_library: str | Path | None = infer_library
        self._deferred_v9ek_path: Path | None = (
            Path(deferred_v9ek_path).expanduser() if deferred_v9ek_path is not None else None
        )
        self._use_dual_hidden = bool(use_dual_hidden)
        self._target_layer = int(target_layer)
        self._enable_split_prefill = bool(enable_split_prefill)
        self._em_cache_dir: Path | None = Path(em_cache_dir).expanduser() if em_cache_dir is not None else None
        self._tau_ambig = float(tau_ambig)
        self._plane_degraded = not self._use_dual_hidden
        self._plane_degraded_reason = "" if self._use_dual_hidden else "dual_hidden_disabled"
        self._plane_degraded_count = 0
        self._tier2_arbiter_mounted = False
        self._tier2_arbiter_disabled_reason = ""
        self._purge_evict_cb_fn: Callable[[str], None] | None = None
        self._closed = False
        self._ephemeral_em_tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self._pending_arbiter_new_text: str | None = None
        self._pending_strip_plaintext: bool = False
        self._oid_text_cache: dict[str, str] = {}
        self._span_sig_text_cache: dict[tuple[int, int, int, int], str] = {}
        # Enforce anti-bleed capsule_format = 3 by default unless caller requested textless manifold (4)
        if hasattr(self._memory, "set_capsule_format") and int(getattr(self._memory, "capsule_format", 0)) not in (3, 4):
            self._memory.set_capsule_format(3)
        self._wire_tier2_arbiter_and_purge_hooks()

    def _effective_em_cache_dir(self, *, create_ephemeral: bool = False) -> Path | None:
        if self._em_cache_dir is not None:
            return self._em_cache_dir
        if self._ephemeral_em_tmpdir is not None:
            return Path(self._ephemeral_em_tmpdir.name)
        if create_ephemeral:
            self._ephemeral_em_tmpdir = tempfile.TemporaryDirectory(prefix="chronos_em_v9ms_")
            return Path(self._ephemeral_em_tmpdir.name)
        return None

    def _resolve_oid_v9ms_spec(self, oid: str) -> str:
        if not oid:
            return ""
        eff_dir = self._effective_em_cache_dir(create_ephemeral=False)
        if eff_dir is None or "persist" in eff_dir.parts:
            return ""
        cand_file = eff_dir / v9ms_modal_filename(oid)
        if cand_file.is_file() and not cand_file.is_symlink():
            return f"v9ms:{cand_file}"
        return ""

    def _stage_zero_text_v9ms(
        self,
        tap: DualHiddenTap,
        *,
        modality_kind: int,
        is_gemma4: bool = False,
    ) -> bytes | None:
        eff_dir = self._effective_em_cache_dir(create_ephemeral=True)
        if eff_dir is None or "persist" in eff_dir.parts:
            return None
        eff_dir.mkdir(parents=True, exist_ok=True)
        if eff_dir.is_symlink():
            raise ChronosInferError("_stage_zero_text_v9ms", -401, "em_cache_dir symlink rejected")
        v9ms_bytes = encode_v9ms_soft_summary_bytes(
            tap,
            modality_kind=modality_kind,
            is_gemma4=is_gemma4,
        )
        pending_file = eff_dir / "_pending_new_modal.v9ms"
        pending_file.write_bytes(v9ms_bytes)
        self._pending_arbiter_new_text = f"v9ms:{pending_file}"
        return v9ms_bytes

    def _commit_zero_text_v9ms(self, receipt: dict[str, Any] | None, v9ms_bytes: bytes | None) -> None:
        self._pending_arbiter_new_text = None
        eff_dir = self._effective_em_cache_dir(create_ephemeral=False)
        if eff_dir is None or "persist" in eff_dir.parts:
            return
        pending_file = eff_dir / "_pending_new_modal.v9ms"
        oid_rec = str((receipt or {}).get("origin_event_id") or "")
        if oid_rec and v9ms_bytes is not None:
            final_file = eff_dir / v9ms_modal_filename(oid_rec)
            if pending_file.exists():
                pending_file.replace(final_file)
            else:
                final_file.write_bytes(v9ms_bytes)
            spec = f"v9ms:{final_file}"
            self._oid_text_cache[oid_rec] = spec
            if isinstance(receipt, dict):
                receipt["v9ms_cached_bytes"] = len(v9ms_bytes)
        elif pending_file.exists():
            try:
                pending_file.unlink()
            except OSError:
                pass

    @classmethod
    def open(
        cls,
        model_path: str | Path,
        *,
        v9rk_path: str | Path | None = None,
        v9ek_path: str | Path | None = None,
        em_cache_dir: str | Path | None = None,
        tau_ambig: float = 0.42,
        state_dir: str | Path | None = None,
        tier: str = "Standard",
        backend: int | str = BackendKind.AUTO,
        max_seq_tokens: int = 2048,
        capsule_format: int = 3,
        projection_key: str | None = None,
        sketch_key: str | None = None,
        owner_key: str | None = None,
        infer_library: str | Path | None = None,
        learn_library: str | Path | None = None,
        memory: Any | None = None,
        vlm_session: VLMSession | None = None,
        asr_session: ASRSession | None = None,
        vision_v9rk_path: str | Path | None = None,
        audio_v9rk_path: str | Path | None = None,
        use_dual_hidden: bool = True,
        target_layer: int = -1,
        enable_split_prefill: bool = True,
    ) -> ChronosBrain:
        from chronos_learn import ChronosMemory

        eff_v9rk: str | Path | None = v9rk_path
        mp = Path(model_path).expanduser()
        mdir = mp if mp.is_dir() else mp.parent
        if eff_v9rk is None:
            cand = mdir / "chronos_coupling.v9rk"
            if cand.is_file():
                eff_v9rk = cand
        eff_v9ek: str | Path | None = v9ek_path
        if eff_v9ek is None:
            for cand_ek in (
                mdir / "chronos_epistemic_fast_kernel.v9ek",
                mdir.parent / "chronos_epistemic_fast_kernel.v9ek",
            ):
                if cand_ek.is_file() and not cand_ek.is_symlink():
                    eff_v9ek = cand_ek
                    break

        has_ov_ir = (
            mdir.is_dir()
            and (mdir / "openvino_language_model.xml").is_file()
            and (mdir / "openvino_language_model.bin").is_file()
        )
        b_norm: int | str = backend.strip().lower() if isinstance(backend, str) else int(backend)
        if b_norm in (int(BackendKind.OPENVINO), "openvino") and has_ov_ir:
            ov_dev = os.environ.get("CHRONOS_OPENVINO_DEVICE", "").strip() or "CPU"
            ov_cache = os.environ.get("CHRONOS_OPENVINO_CACHE_DIR", "").strip() or None
            infer = LLMSession.open_openvino(
                mdir,
                device=ov_dev,
                compiled_cache_dir=ov_cache,
                v9rk_path=eff_v9rk,
                max_context_tokens=max_seq_tokens,
                colock_mode=ColockMode.COMPAT,
                library=infer_library,
            )
        else:
            infer = LLMSession.open(
                model_path,
                v9rk_path=eff_v9rk,
                max_seq_tokens=max_seq_tokens,
                backend=backend,
                colock_mode=ColockMode.COMPAT,
                library=infer_library,
            )
        is_static_ov = _infer_is_static_openvino(infer)
        deferred_v9ek: str | Path | None = None
        owns_mem = memory is None
        try:
            if memory is None:
                info = infer.info()
                # Axiom (H/C ⊥ E_m): d_raw is strictly the Plane-A1 hash width in {1024, 2048, 2560, 4096};
                # model hidden_size (d_em, e.g. 1536 for Gemma-4) binds exclusively via .v9rk.
                d_raw = int(info.get("hidden_size", 1024))
                if d_raw not in (1024, 2048, 2560, 4096):
                    d_raw = 1024
                mem = ChronosMemory(
                    state_dir=state_dir,
                    tier=tier,
                    d_raw=d_raw,
                    capsule_format=capsule_format,
                    v9rk_path=eff_v9rk,
                    projection_key=projection_key,
                    sketch_key=sketch_key,
                    owner_key=owner_key,
                    library=learn_library,
                )
            else:
                mem = memory
                if v9rk_path is not None and hasattr(mem, "load_v9rk_bridge"):
                    mem.load_v9rk_bridge(v9rk_path)
                elif eff_v9rk is not None and hasattr(mem, "load_v9rk_bridge"):
                    m_dem = int(mem.info().get("v9rk_d_em", 0)) if hasattr(mem, "info") else 0
                    if m_dem <= 0:
                        mem.load_v9rk_bridge(eff_v9rk)
            eff_vis_v9rk = vision_v9rk_path or (getattr(vlm_session, "v9rk_path", None) if vlm_session is not None else None)
            if eff_vis_v9rk is not None:
                if vision_v9rk_path is not None and vlm_session is not None:
                    vlm_session.attach_v9rk(vision_v9rk_path)
                if hasattr(mem, "load_v9rk_bridge"):
                    mem.load_v9rk_bridge(eff_vis_v9rk)
            eff_aud_v9rk = audio_v9rk_path or (getattr(asr_session, "v9rk_path", None) if asr_session is not None else None)
            if eff_aud_v9rk is not None:
                if audio_v9rk_path is not None and asr_session is not None:
                    asr_session.attach_v9rk(audio_v9rk_path)
                if hasattr(mem, "load_v9rk_bridge"):
                    mem.load_v9rk_bridge(eff_aud_v9rk)
            has_multimodal_tap = bool(
                vlm_session is not None
                or asr_session is not None
                or eff_vis_v9rk is not None
                or eff_aud_v9rk is not None
            )
            if eff_v9ek is not None and hasattr(mem, "load_v9ek_fast_kernel"):
                if is_static_ov and not has_multimodal_tap:
                    # Static OpenVINO IR LLM degrades text ingest to Plane-A1 hash vectors (-95);
                    # defer .v9ek loading until a continuous multimodal tap (attach_vlm/attach_asr) is bound.
                    deferred_v9ek = eff_v9ek
                else:
                    mem.load_v9ek_fast_kernel(eff_v9ek)
        except BaseException:
            infer.close()
            raise
        return cls(
            memory=mem,
            infer=infer,
            owns_memory=owns_mem,
            owns_infer=True,
            vlm_session=vlm_session,
            asr_session=asr_session,
            use_dual_hidden=use_dual_hidden,
            target_layer=target_layer,
            enable_split_prefill=enable_split_prefill,
            em_cache_dir=em_cache_dir,
            tau_ambig=tau_ambig,
            model_dir=mdir,
            infer_library=infer_library,
            deferred_v9ek_path=deferred_v9ek,
        )

    @classmethod
    def from_pretrained(
        cls,
        model_id_or_slug: str = "Qwen3.5-Chronos-0.8B-4bit",
        *,
        staging_dir: str | Path | None = None,
        cache_dir: str | Path | None = None,
        state_dir: str | Path | None = None,
        allow_network: bool = False,
        verify_sha256: bool = True,
        prefer_format: str = "auto",
        **kwargs: Any,
    ) -> ChronosBrain:
        from chronos_learn import from_pretrained as _from_pretrained

        ref = _from_pretrained(
            model_id_or_slug,
            staging_dir=staging_dir,
            cache_dir=cache_dir,
            allow_network=allow_network,
            verify_sha256=verify_sha256,
            prefer_format=prefer_format,
        )
        vis_rk = kwargs.pop("vision_v9rk_path", getattr(ref, "vision_v9rk_path", None))
        return cls.open(
            ref.model_dir,
            v9rk_path=ref.v9rk_path,
            vision_v9rk_path=vis_rk,
            v9ek_path=getattr(ref, "v9ek_path", None),
            state_dir=state_dir,
            **kwargs,
        )

    @property
    def memory(self) -> Any:
        return self._memory

    @property
    def infer(self) -> LLMSession:
        return self._infer

    @property
    def dual_hidden_call_count(self) -> int:
        return self._infer.dual_hidden_call_count

    @property
    def visual_hidden_call_count(self) -> int:
        return self._vlm.visual_hidden_call_count if self._vlm is not None else 0

    @property
    def capsule_format(self) -> int:
        return int(self._memory.capsule_format)

    @property
    def plane_degraded(self) -> bool:
        return self._plane_degraded

    @property
    def plane_degraded_reason(self) -> str:
        return self._plane_degraded_reason

    @property
    def plane_degraded_count(self) -> int:
        return self._plane_degraded_count

    @property
    def tier2_arbiter_mounted(self) -> bool:
        return self._tier2_arbiter_mounted

    @property
    def tier2_arbiter_disabled_reason(self) -> str:
        return self._tier2_arbiter_disabled_reason

    def _detach_tier2_arbiter(self, reason: str) -> None:
        if not self._tier2_arbiter_disabled_reason:
            self._tier2_arbiter_disabled_reason = reason
        if not self._tier2_arbiter_mounted:
            return
        self._tier2_arbiter_mounted = False
        if not getattr(self._memory, "closed", False) and hasattr(self._memory, "set_latent_arbiter_callback"):
            self._memory.set_latent_arbiter_callback(
                None,
                self._purge_evict_cb_fn,
                tau_ambig=self._tau_ambig,
            )

    def _check_plane_a2_ready(self) -> tuple[bool, str]:
        if hasattr(self._memory, "info"):
            m_info = self._memory.info()
            if isinstance(m_info, dict):
                if not bool(m_info.get("has_v9rk_bridge", False)):
                    return False, "v9rk_bridge_not_loaded"
                v9rk_dem = int(m_info.get("v9rk_d_em", 0))
                if v9rk_dem <= 0:
                    return False, "v9rk_bridge_not_loaded"
                i_info = self._infer.info()
                infer_dim = int(i_info.get("hidden_size", 0)) if isinstance(i_info, dict) else 0
                if infer_dim <= 0 or v9rk_dem != infer_dim:
                    return False, "v9rk_dem_mismatch"
        return True, ""

    def _memory_has_bridge(self) -> bool:
        ready, _ = self._check_plane_a2_ready()
        return ready

    def _wire_tier2_arbiter_and_purge_hooks(self) -> None:
        if (
            self._em_cache_dir is not None
            and "persist" not in self._em_cache_dir.parts
            and hasattr(self._memory, "configure_em_cache")
        ):
            self._memory.configure_em_cache(self._em_cache_dir)
        if not hasattr(self._memory, "set_latent_arbiter_callback") or not hasattr(self._infer, "eval_latent_arbiter"):
            return

        def _refresh_text_cache(*, populate_span_sigs: bool = False) -> None:
            if not hasattr(self._memory, "introspect"):
                return
            offset = 0
            while True:
                try:
                    snap = self._memory.introspect(include_cold=True, offset=offset, limit=64)
                except Exception:
                    break
                items: list[Any] = []
                for key in ("active_slots", "cold_records", "slots", "records"):
                    val = snap.get(key)
                    if isinstance(val, list):
                        items.extend(val)
                page_items = snap.get("snapshot", {}).get("memories_page", {}).get("items")
                if isinstance(page_items, list):
                    items.extend(page_items)
                if not items:
                    break
                for rec in items:
                    if not isinstance(rec, dict):
                        continue
                    oid = str(rec.get("origin_event_id") or "")
                    txt = str(rec.get("text") or "")
                    if oid and txt:
                        self._oid_text_cache[oid] = txt
                        if populate_span_sigs and hasattr(self._memory, "get_epistemic_telemetry"):
                            try:
                                tel = self._memory.get_epistemic_telemetry(origin_event_id=oid)
                                metas = tel.get("span_meta") or []
                                spans = tel.get("spans_z128") or []
                                if metas and len(spans) >= 2:
                                    sig = (
                                        len(metas),
                                        int(metas[0].get("byte_or_box_start", 0)),
                                        int(metas[-1].get("byte_or_box_end", 0)),
                                        int(round(float(spans[0]) * 1000.0)),
                                    )
                                    self._span_sig_text_cache[sig] = txt
                            except Exception:
                                pass
                if not isinstance(page_items, list) or len(page_items) < 64:
                    break
                offset += len(page_items)

        def _arbiter_cb(
            cands: list[dict[str, Any]],
            _new_k: int,
            _new_src_kind: int,
            _new_prec: float,
            new_meta: list[dict[str, int]],
            new_spans: list[float],
        ) -> tuple[int, list[dict[str, Any]]]:
            if self._closed or self._infer.closed:
                return 1, []
            try:
                new_txt = self._pending_arbiter_new_text
                if not new_txt and new_meta and len(new_spans) >= 2:
                    sig = (
                        len(new_meta),
                        int(new_meta[0].get("byte_or_box_start", 0)),
                        int(new_meta[-1].get("byte_or_box_end", 0)),
                        int(round(float(new_spans[0]) * 1000.0)),
                    )
                    new_txt = self._span_sig_text_cache.get(sig)
                    if not new_txt:
                        _refresh_text_cache(populate_span_sigs=True)
                        new_txt = self._span_sig_text_cache.get(sig)
                if hasattr(self._infer, "eval_soft_prefix_arbiter") and (
                    new_txt or (new_meta and len(new_spans) >= 256)
                ):
                    eff_new_txt = new_txt or ""
                    missing_oids = [
                        str(c.get("origin_event_id") or "")
                        for c in cands
                        if str(c.get("origin_event_id") or "") not in self._oid_text_cache
                    ]
                    if missing_oids:
                        _refresh_text_cache()
                    decs_sp: list[dict[str, Any]] = []
                    soft_prefix_ok = True
                    for c in cands:
                        c_oid = str(c.get("origin_event_id") or "")
                        old_txt = self._oid_text_cache.get(c_oid, "")
                        if not old_txt:
                            old_txt = self._resolve_oid_v9ms_spec(c_oid)
                            if old_txt:
                                self._oid_text_cache[c_oid] = old_txt
                        if not old_txt and not list(c.get("spans_z128") or []):
                            fb = self._infer.eval_latent_arbiter([c], new_meta, new_spans)
                            decs_sp.append(fb["decisions"][0])
                            continue
                        try:
                            sp_new_txt = (
                                ""
                                if (not old_txt and new_meta and len(new_spans) >= 256 and not eff_new_txt.startswith("v9ms:"))
                                else eff_new_txt
                            )
                            sp_out = self._infer.eval_soft_prefix_arbiter(
                                old_txt,
                                sp_new_txt,
                                candidate=c,
                                new_span_meta=new_meta,
                                new_spans_z128=new_spans,
                            )
                            decs_sp.append(sp_out["decision"])
                        except ChronosInferError as sp_exc:
                            if sp_exc.code in (-95, -409):
                                soft_prefix_ok = False
                                break
                            raise
                    if soft_prefix_ok:
                        if not self._pending_strip_plaintext and eff_new_txt and new_meta and len(new_spans) >= 2:
                            sig = (
                                len(new_meta),
                                int(new_meta[0].get("byte_or_box_start", 0)),
                                int(new_meta[-1].get("byte_or_box_end", 0)),
                                int(round(float(new_spans[0]) * 1000.0)),
                            )
                            self._span_sig_text_cache[sig] = eff_new_txt
                        return 0, decs_sp
                out = self._infer.eval_latent_arbiter(cands, new_meta, new_spans)
                return 0, list(out["decisions"])
            except ChronosInferError as exc:
                if exc.code == -95:
                    self._detach_tier2_arbiter("backend_unsupported_rc_-95")
                    return -95, []
                return int(exc.code), []

        def _purge_evict_cb(oid: str) -> None:
            if self._closed or self._infer.closed:
                return
            self._oid_text_cache.pop(oid, None)
            eff_dir = self._effective_em_cache_dir(create_ephemeral=False)
            self._infer.evict_slot_fast_state(em_cache_dir=eff_dir, origin_event_id=oid)

        self._purge_evict_cb_fn = _purge_evict_cb
        if _infer_is_static_openvino(self._infer):
            # Static OpenVINO IR returned -95 on soft-prefix/dynamic tap probe:
            # detach Tier-2 VSP1/P_inv callback upfront so revision routes cleanly
            # through deterministic Tier-1 / Plane-A1 with tier2_deferred == 0.
            self._tier2_arbiter_mounted = False
            self._tier2_arbiter_disabled_reason = "backend_unsupported_rc_-95"
            self._memory.set_latent_arbiter_callback(
                None,
                _purge_evict_cb,
                tau_ambig=self._tau_ambig,
            )
            return

        self._memory.set_latent_arbiter_callback(
            _arbiter_cb,
            _purge_evict_cb,
            tau_ambig=self._tau_ambig,
        )
        self._tier2_arbiter_mounted = True
        self._tier2_arbiter_disabled_reason = ""

    def _try_capture_dual_hidden_sequence(
        self,
        text: str,
        *,
        include_nll: bool,
        include_hashes: bool,
        include_byte_spans: bool = False,
        retain_state: bool,
        split_question: bool,
    ) -> tuple[DualHiddenTap | None, bool, str]:
        if not self._use_dual_hidden:
            self._plane_degraded = True
            self._plane_degraded_reason = "dual_hidden_disabled"
            self._plane_degraded_count += 1
            return None, True, "dual_hidden_disabled"
        ready, not_ready_reason = self._check_plane_a2_ready()
        if not ready:
            self._plane_degraded = True
            self._plane_degraded_reason = not_ready_reason
            self._plane_degraded_count += 1
            return None, True, not_ready_reason
        eff_retain = bool(retain_state)
        try:
            if hasattr(self._infer, "capture_dual_hidden_sequence"):
                tap = self._infer.capture_dual_hidden_sequence(
                    text,
                    target_layer=self._target_layer,
                    include_nll=include_nll,
                    include_hashes=include_hashes,
                    include_byte_spans=include_byte_spans,
                    retain_state=eff_retain,
                    split_question=split_question,
                )
            else:
                tap = self._infer.capture_dual_hidden(text, target_layer=self._target_layer)
        except ChronosInferError as exc:
            # Backends without dynamic hidden tap (e.g. static OpenVINO IR) return -95:
            # immediately detach Tier-2 _arbiter_cb and degrade explicitly to Plane A1
            # with verifiable telemetry (zero silent swallow of unrelated errors).
            if exc.code == -95:
                reason = "backend_unsupported_rc_-95"
                self._detach_tier2_arbiter(reason)
                self._plane_degraded = True
                self._plane_degraded_reason = reason
                self._plane_degraded_count += 1
                return None, True, reason
            raise
        self._plane_degraded = False
        self._plane_degraded_reason = ""
        return tap, False, ""

    def remember(
        self,
        text: str,
        *,
        topic: str = "",
        source: str = "owner",
        source_kind: int = 0,
        observed_at_utc: str | None = None,
        observation_kind: int = 0,
        spatial_scope: int = 0,
        spatial_locus: str | None = None,
        sensitivity: int = 0,
        valid_ttl_sec: int = 0,
        outcome_status: int = 0,
        archival_policy: int | None = None,
        epistemic_precision: float = 1.0,
        modality: str | None = None,
    ) -> dict[str, Any]:
        """Tap `[T x H]` sequence `(e0, hm)` + causal NLL + hashes and write to `H/C`."""
        eff_archival = (
            int(archival_policy)
            if archival_policy is not None
            else (4 if int(getattr(self._memory, "capsule_format", 0)) == 4 else 0)
        )
        strip_pt = eff_archival == 4
        tap, degraded, reason = self._try_capture_dual_hidden_sequence(
            text,
            include_nll=True,
            include_hashes=True,
            include_byte_spans=True,
            retain_state=False,
            split_question=False,
        )
        if tap is not None:
            e0_in = tap.e0_learn_buf if tap.e0_learn_buf is not None else tap.e0
            hm_in = tap.hm_learn_buf if tap.hm_learn_buf is not None else tap.hm
            d_h = tap.hidden_size
            n_tok = tap.learn_packed_ntok if tap.is_sequence else 1
        else:
            e0_in, hm_in, d_h, n_tok = None, None, 0, 0

        self._pending_arbiter_new_text = None if strip_pt else text
        self._pending_strip_plaintext = strip_pt
        try:
            receipt = self._memory.remember(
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
                archival_policy=eff_archival,
                epistemic_precision=epistemic_precision,
                modality=modality,
                d_hidden=d_h,
                n_tok=n_tok,
                e0_hidden=e0_in,
                hm_hidden=hm_in,
            )
        finally:
            self._pending_arbiter_new_text = None
            self._pending_strip_plaintext = False
        oid_rec = str(receipt.get("origin_event_id") or "")
        if oid_rec and text and not strip_pt:
            self._oid_text_cache[oid_rec] = text
        receipt["dual_hidden_call_count"] = self._infer.dual_hidden_call_count
        receipt["plane_degraded"] = degraded
        receipt["plane_degraded_reason"] = reason
        receipt["tap_token_count"] = int(tap.token_count) if tap is not None else 0
        return receipt

    def _activate_deferred_v9ek_if_needed(self) -> None:
        if self._deferred_v9ek_path is not None and hasattr(self._memory, "load_v9ek_fast_kernel"):
            ek_p = self._deferred_v9ek_path
            self._deferred_v9ek_path = None
            self._memory.load_v9ek_fast_kernel(ek_p)

    def attach_vlm(
        self,
        vlm_session: VLMSession,
        *,
        v9rk_path: str | Path | None = None,
        owns_vlm: bool = False,
    ) -> None:
        if v9rk_path is not None:
            vlm_session.attach_v9rk(v9rk_path)
        eff_v9rk = v9rk_path or getattr(vlm_session, "v9rk_path", None)
        if eff_v9rk is not None and hasattr(self._memory, "load_v9rk_bridge"):
            self._memory.load_v9rk_bridge(eff_v9rk)
        self._activate_deferred_v9ek_if_needed()
        self._vlm = vlm_session
        self._owns_vlm = bool(owns_vlm)

    def attach_asr(
        self,
        asr_session: ASRSession,
        *,
        v9rk_path: str | Path | None = None,
        owns_asr: bool = False,
    ) -> None:
        if v9rk_path is not None:
            asr_session.attach_v9rk(v9rk_path)
        eff_v9rk = v9rk_path or getattr(asr_session, "v9rk_path", None)
        if eff_v9rk is not None and hasattr(self._memory, "load_v9rk_bridge"):
            self._memory.load_v9rk_bridge(eff_v9rk)
        self._activate_deferred_v9ek_if_needed()
        self._asr = asr_session
        self._owns_asr = bool(owns_asr)

    def _ensure_vlm_session(self, vlm_session: VLMSession | None = None) -> VLMSession:
        if vlm_session is not None:
            return vlm_session
        if self._vlm is not None:
            return self._vlm
        if self._model_dir is not None and self._model_dir.is_dir():
            has_ov_vlm = (self._model_dir / "openvino_vision_embeddings_merger_model.xml").is_file()
            has_vis_rk = (self._model_dir / "chronos_coupling_vision.v9rk").is_file()
            if has_ov_vlm or has_vis_rk:
                auto_vlm = VLMSession.open(self._model_dir, library=self._infer_library)
                self.attach_vlm(auto_vlm, owns_vlm=True)
                return auto_vlm
        raise ChronosInferError("remember_visual", -22, "No VLMSession bound to ChronosBrain")

    def remember_visual(
        self,
        *,
        image_path: str | Path | None = None,
        rgb8_pixels: bytes | bytearray | None = None,
        width: int = 0,
        height: int = 0,
        row_stride_bytes: int = 0,
        topic: str = "",
        source: str = "sensor:vlm_fov",
        source_kind: int = 1,
        observed_at_utc: str | None = None,
        observation_kind: int = 0,
        spatial_scope: int = 1,
        spatial_locus: str | None = None,
        sensitivity: int = 0,
        valid_ttl_sec: int = 0,
        outcome_status: int = 0,
        epistemic_precision: float = 0.90,
        decode_text: bool = False,
        prompt: str = "Describe the scene concisely.",
        max_new_tokens: int = 64,
        min_pixels: int = 65536,
        max_pixels: int = 262144,
        vlm_session: VLMSession | None = None,
    ) -> dict[str, Any]:
        """Tap VLM vision encoder sequence `(e0_spatial, hm_visual)` directly into `Z_256` (`0` tokens when `decode_text=False`)."""
        sess = self._ensure_vlm_session(vlm_session)
        tap, meta = sess.capture_visual_hidden(
            image_path=image_path,
            rgb8_pixels=rgb8_pixels,
            width=width,
            height=height,
            row_stride_bytes=row_stride_bytes,
            min_pixels=min_pixels,
            max_pixels=max_pixels,
        )
        obs_text = ""
        gen_tokens = 0
        if decode_text:
            vlm_out = sess.describe(
                prompt,
                image_path=image_path,
                rgb8_pixels=rgb8_pixels,
                width=width,
                height=height,
                row_stride_bytes=row_stride_bytes,
                max_new_tokens=max_new_tokens,
                min_pixels=min_pixels,
                max_pixels=max_pixels,
            )
            obs_text = vlm_out.text.strip()
            gen_tokens = int(vlm_out.generated_tokens)
        staged_v9ms: bytes | None = None
        if obs_text:
            self._pending_arbiter_new_text = obs_text
        else:
            caps = sess.capabilities()
            fam = str(caps.get("model_family", "")).lower()
            ident = str(caps.get("model_identity", "")).lower()
            is_g4 = ("gemma4" in fam) or ("gemma-4" in ident)
            staged_v9ms = self._stage_zero_text_v9ms(tap, modality_kind=1, is_gemma4=is_g4)
        receipt: dict[str, Any] = {}
        try:
            receipt = self._memory.remember(
                obs_text,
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
                epistemic_precision=epistemic_precision,
                modality="vlm",
                d_hidden=tap.hidden_size,
                n_tok=tap.learn_packed_ntok,
                e0_hidden=tap.e0_learn_buf,
                hm_hidden=tap.hm_learn_buf,
            )
        finally:
            if obs_text:
                self._pending_arbiter_new_text = None
            else:
                self._commit_zero_text_v9ms(receipt, staged_v9ms)
        oid_rec = str(receipt.get("origin_event_id") or "")
        if oid_rec and obs_text:
            self._oid_text_cache[oid_rec] = obs_text
        self._plane_degraded = False
        self._plane_degraded_reason = ""
        receipt["plane_degraded"] = False
        receipt["plane_degraded_reason"] = ""
        receipt["generated_tokens"] = gen_tokens
        receipt["visual_tokens"] = int(meta["visual_tokens"])
        receipt["visual_hidden_call_count"] = sess.visual_hidden_call_count
        return receipt

    def vlm_observe_and_remember(
        self,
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
        source_kind: int = 1,
        spatial_scope: int = 1,
        epistemic_precision: float = 0.85,
        observed_at_utc: str | None = None,
        max_new_tokens: int = 64,
        min_pixels: int = 65536,
        max_pixels: int = 262144,
        system_prompt: str | None = None,
        decode_text: bool = False,
        vlm_session: VLMSession | None = None,
    ) -> Any:
        """Observe a local FOV or scene via `VLMSession` (`0` decoded tokens when `decode_text=False`) and ingest into `H/C`."""
        from .coupling import vlm_observe_and_remember as _vlm_observe

        sess = self._ensure_vlm_session(vlm_session)
        out = _vlm_observe(
            self._memory,
            sess,
            prompt=prompt,
            topic=topic,
            spatial_locus=spatial_locus,
            image_path=image_path,
            rgb8_pixels=rgb8_pixels,
            width=width,
            height=height,
            row_stride_bytes=row_stride_bytes,
            source=source,
            source_kind=source_kind,
            spatial_scope=spatial_scope,
            epistemic_precision=epistemic_precision,
            observed_at_utc=observed_at_utc,
            max_new_tokens=max_new_tokens,
            min_pixels=min_pixels,
            max_pixels=max_pixels,
            system_prompt=system_prompt,
            decode_text=decode_text,
            stage_v9ms_fn=(lambda t, g4: self._stage_zero_text_v9ms(t, modality_kind=1, is_gemma4=g4)),
            commit_v9ms_fn=self._commit_zero_text_v9ms,
        )
        self._plane_degraded = False
        self._plane_degraded_reason = ""
        return out

    def remember_audio(
        self,
        pcm_samples: Sequence[float],
        *,
        sample_rate_hz: int = 16000,
        language: str | None = None,
        topic: str = "",
        source: str = "sensor:asr_mic",
        source_kind: int = 1,
        observed_at_utc: str | None = None,
        observation_kind: int = 0,
        spatial_scope: int = 0,
        spatial_locus: str | None = None,
        sensitivity: int = 0,
        valid_ttl_sec: int = 0,
        outcome_status: int = 0,
        epistemic_precision: float = 0.90,
        decode_text: bool = False,
        max_new_tokens: int = 128,
        asr_session: ASRSession | None = None,
    ) -> dict[str, Any]:
        """Tap ASR audio encoder sequence `(e0_spectral, hm_audio)` directly into `Z_256` (`0` tokens when `decode_text=False`)."""
        sess = asr_session or self._asr
        if sess is None:
            raise ChronosInferError("remember_audio", -22, "No ASRSession bound to ChronosBrain")
        tap, meta = sess.capture_audio_hidden(
            pcm_samples,
            sample_rate_hz=sample_rate_hz,
            language=language,
        )
        obs_text = ""
        gen_tokens = 0
        if decode_text:
            asr_out = sess.transcribe(
                pcm_samples,
                sample_rate_hz=sample_rate_hz,
                max_new_tokens=max_new_tokens,
                language=language,
            )
            obs_text = asr_out.text.strip()
            gen_tokens = int(asr_out.generated_tokens)
        staged_v9ms: bytes | None = None
        if obs_text:
            self._pending_arbiter_new_text = obs_text
        else:
            staged_v9ms = self._stage_zero_text_v9ms(tap, modality_kind=2, is_gemma4=False)
        receipt: dict[str, Any] = {}
        try:
            receipt = self._memory.remember(
                obs_text,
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
                epistemic_precision=epistemic_precision,
                modality="asr",
                d_hidden=tap.hidden_size,
                n_tok=tap.learn_packed_ntok,
                e0_hidden=tap.e0_learn_buf,
                hm_hidden=tap.hm_learn_buf,
            )
        finally:
            if obs_text:
                self._pending_arbiter_new_text = None
            else:
                self._commit_zero_text_v9ms(receipt, staged_v9ms)
        oid_rec = str(receipt.get("origin_event_id") or "")
        if oid_rec and obs_text:
            self._oid_text_cache[oid_rec] = obs_text
        self._plane_degraded = False
        self._plane_degraded_reason = ""
        receipt["plane_degraded"] = False
        receipt["plane_degraded_reason"] = ""
        receipt["generated_tokens"] = gen_tokens
        receipt["encoded_frames"] = int(meta["encoded_frames"])
        return receipt

    def ask(
        self,
        question: str,
        *,
        max_new_tokens: int = 512,
        route_mode: int = 1,
        max_slots: int = 4,
        neighbor_hops: int = 1,
        valid_at: str | None = None,
        known_at: str | None = None,
        allow_memo_reuse: bool = True,
        on_token: Callable[[int, int, str], Any] | None = None,
    ) -> BrainAnswer:
        """Tap query sequence `(e0, hm)`, route `format=3` capsule, and resume Split-Prefill on `ZERO_GATE`."""
        want_split = bool(self._enable_split_prefill and allow_memo_reuse)
        tap, degraded, reason = self._try_capture_dual_hidden_sequence(
            question,
            include_nll=False,
            include_hashes=True,
            retain_state=want_split,
            split_question=want_split,
        )
        if tap is not None:
            qe0 = tap.e0_learn_buf if tap.e0_learn_buf is not None else tap.e0
            qhm = tap.hm_learn_buf if tap.hm_learn_buf is not None else tap.hm
            d_h = tap.hidden_size
            q_ntok = tap.learn_packed_ntok if tap.is_sequence else 1
        else:
            qe0, qhm, d_h, q_ntok = None, None, 0, 0

        try:
            routed = self._memory.recall(
                question,
                route_mode=route_mode,
                max_slots=max_slots,
                neighbor_hops=neighbor_hops,
                valid_at=valid_at,
                known_at=known_at,
                d_hidden=d_h,
                query_n_tok=q_ntok,
                query_e0_hidden=qe0,
                query_hm_hidden=qhm,
            )
        except BaseException:
            if tap is not None and tap.retained_split_state and hasattr(self._infer, "reset"):
                self._infer.reset(clear_memo=False)
            raise
        routed_n = int(routed["routed_slot_count"])
        capsule_text = str(routed["capsule"]) if routed_n > 0 else ""
        infer_out = self._infer.answer_with_capsule(
            capsule_text if capsule_text.strip() else None,
            question,
            max_new_tokens=max_new_tokens,
            allow_memo_reuse=allow_memo_reuse,
            on_token=on_token,
        )
        split_used = bool(
            routed_n == 0
            and tap is not None
            and tap.retained_split_state
            and infer_out.memo_hit
        )
        info = self._infer.info()
        v9rk_ok = bool(info.get("has_v9rk_bridge", False)) and self._memory_has_bridge()
        return BrainAnswer(
            question=question,
            answer=infer_out.text,
            capsule=capsule_text,
            routed_slot_count=routed_n,
            capsule_format=int(routed["capsule_format"]),
            dual_hidden_call_count=self._infer.dual_hidden_call_count,
            v9rk_loaded=v9rk_ok,
            infer_output=infer_out,
            raw_readout=routed,
            plane_degraded=degraded,
            plane_degraded_reason=reason,
            split_prefill_used=split_used,
        )

    def introspect(self, **kwargs: Any) -> dict[str, Any]:
        return self._memory.introspect(**kwargs)

    def query_unresolved_conflicts(self, **kwargs: Any) -> dict[str, Any]:
        return self._memory.query_unresolved_conflicts(**kwargs)

    def get_epistemic_telemetry(self, origin_event_id: str | None = None) -> dict[str, Any]:
        return self._memory.get_epistemic_telemetry(origin_event_id=origin_event_id)

    def consolidate_fast_state(
        self,
        *,
        em_cache_dir: str | Path | None = None,
        min_independent_support: int = 3,
        min_m_slow: float = 0.85,
    ) -> list[dict[str, Any]]:
        """Compile high-confidence stable belief slots (`support >= 3, m_slow >= 0.85, 0 unresolved conflicts`) into `em_cache/`."""
        eff_dir = Path(em_cache_dir).expanduser() if em_cache_dir is not None else self._em_cache_dir
        if eff_dir is None:
            raise ValueError("em_cache_dir must be provided to consolidate_fast_state")
        self._em_cache_dir = eff_dir
        if "persist" not in eff_dir.parts and hasattr(self._memory, "configure_em_cache"):
            self._memory.configure_em_cache(eff_dir)
        unresolved = self.query_unresolved_conflicts(limit=64)
        conflict_oids: set[str] = set()
        for c in unresolved.get("conflicts", []):
            conflict_oids.add(str(c.get("src_origin_event_id", "")))
            conflict_oids.add(str(c.get("dst_origin_event_id", "")))
        snap = self._memory.introspect(include_cold=False, limit=64)
        items = snap.get("active_slots")
        if items is None:
            items = snap.get("snapshot", {}).get("memories_page", {}).get("items", [])
        receipts: list[dict[str, Any]] = []
        for sl in items:
            if str(sl.get("status", "active")) != "active":
                continue
            oid = str(sl.get("origin_event_id", ""))
            supp = max(
                int(sl.get("independent_support_count", 0)),
                int(sl.get("confirm_count", 0)),
                len(sl.get("supported_origin_ids", []) or []),
            )
            mslow = float(sl.get("m_slow", 0.0))
            if not oid or oid in conflict_oids or supp < max(3, int(min_independent_support)) or mslow < max(0.85, float(min_m_slow)):
                continue
            tel = self._memory.get_epistemic_telemetry(origin_event_id=oid)
            k_cnt = int(tel.get("span_count", 0))
            act_m = int(tel.get("active_subspan_mask", 0))
            if k_cnt <= 0 or act_m == 0:
                continue
            metas = list(tel.get("span_meta", []))
            spans = list(tel.get("spans_z128", []))
            act_metas: list[dict[str, int]] = []
            act_spans: list[float] = []
            for j in range(k_cnt):
                if (act_m >> j) & 1:
                    act_metas.append(metas[j])
                    act_spans.extend(spans[j * 256 : (j + 1) * 256])
            if not act_metas:
                continue
            rcpt = self._infer.compile_slot_fast_state(
                em_cache_dir=eff_dir,
                origin_event_id=oid,
                active_span_count=len(act_metas),
                active_subspan_mask=act_m,
                spans_z128=act_spans,
                span_meta=act_metas,
                slot_text=str(sl.get("text", "")),
                epistemic_precision=float(sl.get("epistemic_precision", 1.0)),
                temporal_confidence=1.0,
                independent_support_count=supp,
                m_slow=mslow,
            )
            rcpt["origin_event_id"] = oid
            receipts.append(rcpt)
        receipts.sort(key=lambda r: (-float(r.get("precision_gate_gain", 0.0)), str(r.get("origin_event_id", ""))))
        return receipts

    def purge(self, **kwargs: Any) -> dict[str, Any]:
        return self._memory.purge(**kwargs)

    def save(self, state_dir: str | Path | None = None, generation_id: int | None = None) -> dict[str, Any]:
        return self._memory.save(state_dir=state_dir, generation_id=generation_id)

    def load(self, state_dir: str | Path | None = None, *, allow_rollback: bool = False) -> dict[str, Any]:
        return self._memory.load(state_dir=state_dir, allow_rollback=allow_rollback)

    def export_bundle(
        self,
        path: str | Path,
        *,
        passphrase: str | None = None,
        peer_pubkey: str | None = None,
    ) -> Path:
        """Export encrypted `H/C` cognition + AEAD-wrapped vault key into a single portable bundle."""
        return self._memory.export_bundle(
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
        from chronos_learn import ChronosMemory

        return ChronosMemory.import_bundle(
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
        from chronos_learn import ChronosMemory

        return ChronosMemory.device_public_key(
            keystore_dir=keystore_dir,
            library=library,
        )

    def reembed_plane_a1_to_a2(
        self,
        *,
        max_reembed_records: int = 32,
        clue: str | None = None,
        now_utc_iso: str | None = None,
        idle_phase_level: int = 1,
    ) -> dict[str, Any]:
        """Lazily upgrade `Plane A1` text-hash records to `Plane A2` via sequence-level P1 dual-hidden taps."""
        import ctypes as _ct
        import struct as _st

        info = self._infer.info()
        d_em = int(info.get("hidden_size", 0))
        if d_em <= 0:
            raise ChronosInferError("reembed_plane_a1_to_a2", -22, f"Invalid hidden_size={d_em}")
        if not self._memory_has_bridge():
            raise ChronosInferError("reembed_plane_a1_to_a2", -2, "Authenticated .v9rk bridge must be loaded before Plane A1->A2 re-embedding")

        use_seq_cb = hasattr(self._infer, "capture_dual_hidden_sequence")
        t_cap = 128
        cb_d_vec = (1 + t_cap * (d_em + 2)) if use_seq_cb else d_em

        def _embed_batch(
            _oids: list[str],
            _srcs: list[str],
            _tops: list[str],
            txts: list[str],
            d_vec: int,
        ) -> tuple[list[Any], list[Any]]:
            e0_rows: list[Any] = []
            hm_rows: list[Any] = []
            for txt in txts:
                clean_txt = str(txt or "").strip()
                if not clean_txt:
                    raise ChronosInferError(
                        "reembed_plane_a1_to_a2",
                        -22,
                        "Empty-text sensor/multimodal slot must never be re-embedded via whitespace text LLM",
                    )
                if use_seq_cb:
                    tap = self._infer.capture_dual_hidden_sequence(
                        clean_txt,
                        target_layer=self._target_layer,
                        max_seq_tokens=t_cap,
                        include_nll=False,
                        include_hashes=True,
                        retain_state=False,
                        split_question=False,
                    )
                    if tap.hidden_size != d_em:
                        raise ChronosInferError(
                            "reembed_plane_a1_to_a2",
                            -22,
                            f"Dual-hidden dim mismatch: got {tap.hidden_size}, expected {d_em}",
                        )
                    t_i = max(1, min(int(tap.token_count), t_cap))
                    row_bytes = d_vec * _ct.sizeof(_ct.c_float)
                    b_e0 = bytearray(row_bytes)
                    b_hm = bytearray(row_bytes)
                    _st.pack_into("<f", b_e0, 0, float(t_i))
                    _st.pack_into("<f", b_hm, 0, float(t_i))
                    seq_f = t_i * d_em
                    if tap.e0_learn_buf is not None and tap.hm_learn_buf is not None:
                        raw_e0 = memoryview(tap.e0_learn_buf).cast("B")
                        raw_hm = memoryview(tap.hm_learn_buf).cast("B")
                        b_e0[4 : 4 + seq_f * 4] = raw_e0[: seq_f * 4]
                        b_hm[4 : 4 + seq_f * 4] = raw_hm[: seq_f * 4]
                        hash_off_src = int(tap.token_count) * d_em * 4
                        hash_off_dst = (1 + t_cap * d_em) * 4
                        if len(raw_e0) >= hash_off_src + t_i * 8:
                            b_e0[hash_off_dst : hash_off_dst + t_i * 8] = raw_e0[hash_off_src : hash_off_src + t_i * 8]
                    else:
                        for j in range(seq_f):
                            _st.pack_into("<f", b_e0, 4 + j * 4, float(tap.e0[j]))
                            _st.pack_into("<f", b_hm, 4 + j * 4, float(tap.hm[j]))
                    e0_rows.append(bytes(b_e0))
                    hm_rows.append(bytes(b_hm))
                else:
                    tap = self._infer.capture_dual_hidden(clean_txt, target_layer=self._target_layer)
                    if tap.hidden_size != d_vec:
                        raise ChronosInferError(
                            "reembed_plane_a1_to_a2",
                            -22,
                            f"Dual-hidden dim mismatch: got {tap.hidden_size}, expected {d_vec}",
                        )
                    e0_rows.append(tap.e0)
                    hm_rows.append(tap.hm)
            return e0_rows, hm_rows

        try:
            res = self._memory.replay_reembed(
                max_reembed_records=int(max_reembed_records),
                callback_d_vec=cb_d_vec,
                embed_fn=_embed_batch,
                clue=clue,
                now_utc_iso=now_utc_iso,
                idle_phase_level=int(idle_phase_level),
            )
            self._plane_degraded = False
            self._plane_degraded_reason = ""
            res["plane_degraded"] = False
            res["plane_degraded_reason"] = ""
            return res
        except ChronosInferError as exc:
            if exc.code == -95:
                self._plane_degraded = True
                self._plane_degraded_reason = "backend_unsupported_rc_-95"
                self._plane_degraded_count += 1
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if not getattr(self._memory, "closed", True) and hasattr(self._memory, "set_latent_arbiter_callback"):
                self._memory.set_latent_arbiter_callback(None, None, tau_ambig=self._tau_ambig)
        except BaseException:
            pass
        try:
            if self._owns_vlm and self._vlm is not None:
                self._vlm.close()
        finally:
            try:
                if self._owns_asr and self._asr is not None:
                    self._asr.close()
            finally:
                try:
                    if self._owns_memory:
                        self._memory.close()
                finally:
                    try:
                        if self._owns_infer:
                            self._infer.close()
                    finally:
                        if self._ephemeral_em_tmpdir is not None:
                            self._ephemeral_em_tmpdir.cleanup()
                            self._ephemeral_em_tmpdir = None

    def __enter__(self) -> ChronosBrain:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()
