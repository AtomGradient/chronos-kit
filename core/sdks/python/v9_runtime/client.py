# Copyright (c) 2026 AtomGradient
"""ctypes ownership and streaming only; no Python learning or model execution."""
import ctypes as c
from contextlib import contextmanager
import json
from pathlib import Path
import queue
import threading

from .protocol import options, validate_messages
from .tool_schema import schemas


class NativeError(RuntimeError):
    def __init__(self, operation, code, diagnostic):
        super().__init__(f"V9 {operation} failed ({code}): {diagnostic}")
        self.code = code


class Runtime:
    def __init__(self, config, *, library, version_contract=None, max_pending_streams=2):
        if type(max_pending_streams) is not int or not 1 <= max_pending_streams <= 32:
            raise ValueError("max_pending_streams must be 1..32")
        self.lib = c.CDLL(str(library))
        self.token_cb = c.CFUNCTYPE(c.c_int32, c.c_int32, c.c_int32, c.c_char_p, c.c_void_p)
        signatures = {
            "create": ([c.c_char_p], c.c_void_p),
            "last_error": ([], c.c_char_p), "last_error_code": ([], c.c_int32),
            "call": ([c.c_void_p, c.c_char_p, c.c_char_p, self.token_cb, c.c_void_p,
                      c.c_void_p, c.c_size_t], c.c_int32),
            "cancel": ([c.c_void_p], None), "destroy": ([c.c_void_p], None),
        }
        for name, (arguments, result) in signatures.items():
            fn = getattr(self.lib, "v9_python_" + name)
            fn.argtypes, fn.restype = arguments, result
        contract_path = Path(version_contract) if version_contract else Path(__file__).resolve().parents[4] / "contracts" / "version_contract.v1.json"
        request = dict(config, version_contract=json.loads(contract_path.read_text()))
        self._operation = threading.Lock()
        self._lifetime = threading.RLock()
        self._callback_thread = None
        self._active = None
        self._closing = False
        self._streams = set()
        self._max_pending_streams = max_pending_streams
        self.handle = self.lib.v9_python_create(self._encode(request))
        if not self.handle:
            raise NativeError("create", self.lib.v9_python_last_error_code(), self._diagnostic())

    @staticmethod
    def _encode(value):
        return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")

    def _diagnostic(self):
        return (self.lib.v9_python_last_error() or b"").decode("utf-8", errors="replace")

    def _check_callback(self, operation):
        if self._callback_thread == threading.get_ident():
            raise NativeError(operation, -16, "Reentrant callback operation must be deferred")

    def _request_cancel(self, identity):
        # A queued/finished request cannot cancel another request's native session.
        with self._lifetime:
            if self.handle and self._active is identity:
                self.lib.v9_python_cancel(self.handle)

    @contextmanager
    def _operation_lease(self, cancel):
        while not self._operation.acquire(timeout=.02):
            if cancel is not None and cancel.is_set():
                yield False
                return
            with self._lifetime:
                if self._closing:
                    raise NativeError("call", -2, "Runtime is closed")
        try:
            yield True
        finally:
            self._operation.release()

    def _call(self, operation, request, *, cancel=None, on_token=None, identity=None):
        self._check_callback(operation)
        encoded = self._encode(request)
        identity = identity if identity is not None else object()
        with self._operation_lease(cancel) as acquired:
            if not acquired:
                return {"answer": "", "generated_tokens": 0, "finish_reason": "cancelled",
                        "cancelled_before_native": True}
            with self._lifetime:
                if not self.handle or self._closing:
                    raise NativeError(operation, -2, "Runtime is closed")
                if cancel is not None and cancel.is_set():
                    return {"answer": "", "generated_tokens": 0, "finish_reason": "cancelled",
                            "cancelled_before_native": True}
                self._active = identity
                handle = self.handle
            stopped = threading.Event()
            errors = []

            def emit(step, token, piece, _):
                if cancel is not None and cancel.is_set():
                    return 1
                try:
                    self._callback_thread = threading.get_ident()
                    return int(bool(on_token(step, token, (piece or b"").decode("utf-8")))) if on_token else 0
                except BaseException as exc:
                    errors.append(exc)
                    return 1
                finally:
                    self._callback_thread = None

            def observe_cancel():
                while not stopped.wait(.02):
                    if cancel.is_set():
                        self._request_cancel(identity)

            callback = self.token_cb(emit) if (on_token is not None or cancel is not None) else c.cast(None, self.token_cb)
            observer = None
            if cancel is not None:
                observer = threading.Thread(target=observe_cancel, name="v9-cancel")
                observer.start()
            try:
                if operation in (
                    "export_associative_matrices",
                    "export_active_synaptic_bindings",
                    "project_gdn_synaptic_delta",
                    "project_fa_synaptic_state",
                    "capture_k_span_hidden",
                    "copy_step0_logits",
                ):
                    out_cap = 16777216
                elif operation in (
                    "read_plan", "read_plan_dedup", "read_plan_semantic", "em_semantic_list_unindexed",
                    "query_window", "answer_window", "answer_direct",
                    "answer", "chat", "answer_auto_tool", "compile_tool_signature",
                    "build_auto_tool_planner_prompt", "align_heterogeneous_effectors",
                    "solve_heterogeneous_target_deq", "compile_world_logit_energy",
                    "compile_world_dnc_logit_energy", "compile_em_belief_logit_energy",
                    "generate_direct_tokens", "project_em_anchor_vec", "inject_ws_query_into_hybrid_model",
                    "inject_top_k_traces_into_hybrid_model", "rehydrate_top_k_neural_traces", "pool_em_salience_cue",
                ):
                    out_cap = 1048576
                else:
                    out_cap = 65536
                output = c.create_string_buffer(out_cap)
                rc = self.lib.v9_python_call(handle, operation.encode("ascii"), encoded,
                                              callback, None, output, len(output))
                if errors:
                    raise errors[0]
                if rc:
                    raise NativeError(operation, rc, self._diagnostic())
                return json.loads(output.value)
            finally:
                stopped.set()
                if observer is not None:
                    observer.join()
                with self._lifetime:
                    self._active = None

    def status(self):
        return self._call("status", {})

    def learn_event(self, *, source, timestamp, topic, text, feature_rows=4, source_kind=None):
        payload = dict(source=source, timestamp=timestamp, topic=topic,
                       text=text, feature_rows=feature_rows)
        if source_kind is not None:
            payload["source_kind"] = source_kind
        return self._call("learn", payload)

    def sync_tools(self, events, *, timestamp=None, prune_missing=True, feature_rows=4):
        payload = dict(events=list(events), prune_missing=prune_missing, feature_rows=feature_rows)
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return self._call("sync_tools", payload)

    def save(self, directory, *, generation):
        return self._call("save", {"state_dir": str(directory), "generation": generation})

    def reinterpret(self, *, source, timestamp, topic, text, feature_rows=4):
        return self._call("reinterpret", dict(source=source, timestamp=timestamp, topic=topic,
                                              text=text, feature_rows=feature_rows))

    def load(self, directory):
        return self._call("load", {"state_dir": str(directory)})

    def lifecycle_status(self):
        return self._call("lifecycle_status", {})

    def inspect_state_dir(self, directory):
        return self._call("inspect_state_dir", {"state_dir": str(directory)})

    def open_or_recover_state_dir(self, directory, *, allow_rollback=False):
        return self._call("open_or_recover_state_dir", dict(state_dir=str(directory),
                                                          allow_rollback=allow_rollback))

    def adopt_external_tool_receipt(self, *, expected_generation_id, catalog_sha256,
                                   material_sha256, tool_count):
        return self._call("adopt_external_tool_receipt", dict(
            expected_generation_id=expected_generation_id, catalog_sha256=catalog_sha256,
            material_sha256=material_sha256, tool_count=tool_count))

    def compute_tool_catalog_digests(self, events):
        return self._call("compute_tool_catalog_digests", {"events": list(events)})

    def reconcile_tool_catalog(self, events, *, directory=None, timestamp=None,
                               catalog_sha256="", material_sha256="", prune_missing=True,
                               allow_material_migration=False, feature_rows=4, fault_mode=0):
        return self._call("reconcile_tool_catalog", dict(
            events=list(events), state_dir=None if directory is None else str(directory),
            timestamp=timestamp, catalog_sha256=catalog_sha256, material_sha256=material_sha256,
            prune_missing=prune_missing, allow_material_migration=allow_material_migration,
            feature_rows=feature_rows, fault_mode=fault_mode))

    def transact_learn_event(self, directory, *, source, timestamp, topic, text,
                             feature_rows=4, fault_mode=0, source_kind=None):
        payload = dict(
            state_dir=str(directory), source=source, timestamp=timestamp, topic=topic,
            text=text, feature_rows=feature_rows, fault_mode=fault_mode)
        if source_kind is not None:
            payload["source_kind"] = source_kind
        return self._call("transact_learn_event", payload)

    def transact_reinterpret_clue(self, directory, *, source, timestamp, topic, text,
                                 feature_rows=4, fault_mode=0):
        return self._call("transact_reinterpret_clue", dict(
            state_dir=str(directory), source=source, timestamp=timestamp, topic=topic,
            text=text, feature_rows=feature_rows, fault_mode=fault_mode))

    def mark_lifecycle_needs_reload(self):
        return self._call("mark_lifecycle_needs_reload", {})

    def read_plan(self, question, *, route_mode=0, valid_at="NOW", known_at="NOW",
                  prior_tool_call="", tool_observation="", max_slots=0, neighbor_hops=0,
                  spatial_locus=""):
        payload = dict(question=question, route_mode=route_mode, valid_at=valid_at, known_at=known_at)
        if prior_tool_call:
            payload["prior_tool_call"] = prior_tool_call
        if tool_observation:
            payload["tool_observation"] = tool_observation
        if type(max_slots) is bool or max_slots:
            payload["max_slots"] = max_slots
        if type(neighbor_hops) is bool or neighbor_hops:
            payload["neighbor_hops"] = neighbor_hops
        if spatial_locus:
            payload["spatial_locus"] = str(spatial_locus)
        return self._call("read_plan", payload)

    def read_plan_with_hidden(self, question, *, query_e0_raw=None, query_hm_raw=None,
                              route_mode=0, valid_at="NOW", known_at="NOW",
                              prior_tool_call="", tool_observation="", max_slots=0, neighbor_hops=0,
                              spatial_locus=""):
        payload = dict(question=question, route_mode=route_mode, valid_at=valid_at, known_at=known_at)
        if query_e0_raw is not None:
            payload["query_e0_raw"] = [list(r) for r in query_e0_raw]
        if query_hm_raw is not None:
            payload["query_hm_raw"] = [list(r) for r in query_hm_raw]
        if prior_tool_call:
            payload["prior_tool_call"] = prior_tool_call
        if tool_observation:
            payload["tool_observation"] = tool_observation
        if type(max_slots) is bool or max_slots:
            payload["max_slots"] = max_slots
        if type(neighbor_hops) is bool or neighbor_hops:
            payload["neighbor_hops"] = neighbor_hops
        if spatial_locus:
            payload["spatial_locus"] = str(spatial_locus)
        return self._call("read_plan", payload)

    def ingest_observation(
        self,
        *,
        source,
        observed_at_utc,
        text,
        topic="",
        observation_kind="episodic_event",
        source_kind=None,
        spatial_scope=0,
        sensitivity=0,
        valid_ttl_sec=0,
        epistemic_precision=1.0,
        spatial_locus="",
        modality="",
        event_start_utc="",
        ingested_at_utc="",
        feature_rows=4,
        e0_raw=None,
        hm_raw=None,
    ):
        payload = dict(
            source=source,
            observed_at_utc=observed_at_utc,
            topic=topic,
            text=text,
            observation_kind=observation_kind,
            spatial_scope=spatial_scope,
            sensitivity=sensitivity,
            valid_ttl_sec=valid_ttl_sec,
            epistemic_precision=epistemic_precision,
            feature_rows=feature_rows,
        )
        if e0_raw is not None:
            payload["e0_raw"] = [list(r) for r in e0_raw]
        if hm_raw is not None:
            payload["hm_raw"] = [list(r) for r in hm_raw]
        if source_kind is not None:
            payload["source_kind"] = source_kind
        if spatial_locus:
            payload["spatial_locus"] = spatial_locus
        if modality:
            payload["modality"] = modality
        if event_start_utc:
            payload["event_start_utc"] = event_start_utc
        if ingested_at_utc:
            payload["ingested_at_utc"] = ingested_at_utc
        return self._call("ingest_observation", payload)

    def set_cold_budget(self, *, max_cold_records, max_cold_bytes):
        return self._call(
            "set_cold_budget",
            dict(max_cold_records=max_cold_records, max_cold_bytes=max_cold_bytes),
        )

    def get_cold_budget(self):
        return self._call("get_cold_budget", {})

    def set_hot_capacity(self, *, max_hot_slots, max_passive_hot_slots=-1):
        return self._call(
            "set_hot_capacity",
            dict(
                max_hot_slots=max_hot_slots,
                max_passive_hot_slots=max_passive_hot_slots,
            ),
        )

    def get_hot_capacity(self):
        return self._call("get_hot_capacity", {})

    def idle_consolidate(self, *, now_utc_iso, phase_level=1):
        return self._call("idle_consolidate", dict(now_utc_iso=now_utc_iso, phase_level=phase_level))

    def set_active_intent(self, *, now_utc_iso, goal="", topic="", ttl_sec=900, clear=False):
        payload = dict(now_utc_iso=now_utc_iso, ttl_sec=ttl_sec, clear=clear)
        if topic:
            payload["topic"] = topic
        if goal:
            payload["goal"] = goal
        return self._call("set_active_intent", payload)

    def get_active_intent_origins(self, *, now_utc_iso=""):
        payload = {}
        if now_utc_iso:
            payload["now_utc_iso"] = now_utc_iso
        return self._call("get_active_intent_origins", payload)

    def record_action_outcome(self, *, source, action_signature, outcome_status=0,
                              state_fingerprint="", now_utc_iso=""):
        payload = dict(source=source, action_signature=action_signature, outcome_status=outcome_status)
        if state_fingerprint:
            payload["state_fingerprint"] = state_fingerprint
        if now_utc_iso:
            payload["now_utc_iso"] = now_utc_iso
        return self._call("record_action_outcome", payload)

    def get_stagnation_status(self, *, source):
        return self._call("get_stagnation_status", dict(source=source))

    def set_awake_micro_swr(self, *, enabled, cooldown_steps=4, max_cold_scan=32):
        return self._call("set_awake_micro_swr", dict(
            enabled=enabled, cooldown_steps=cooldown_steps, max_cold_scan=max_cold_scan))

    def read_plan_dedup(self, queries, *, route_mode=0, valid_at="NOW", known_at="NOW",
                        max_slots_per_query=0, max_total_slots=0, neighbor_hops=0,
                        exclude_origin_ids=None, max_capsule_bytes=None):
        payload = dict(queries=list(queries), route_mode=route_mode, valid_at=valid_at, known_at=known_at)
        if type(max_slots_per_query) is bool or max_slots_per_query:
            payload["max_slots_per_query"] = max_slots_per_query
        if type(max_total_slots) is bool or max_total_slots:
            payload["max_total_slots"] = max_total_slots
        if type(neighbor_hops) is bool or neighbor_hops:
            payload["neighbor_hops"] = neighbor_hops
        if exclude_origin_ids is not None:
            payload["exclude_origin_ids"] = list(exclude_origin_ids)
        if max_capsule_bytes is not None:
            payload["max_capsule_bytes"] = max_capsule_bytes
        return self._call("read_plan_dedup", payload)

    def em_semantic_configure(self, *, embedder_id, dim, max_entries=4096):
        return self._call("em_semantic_configure", dict(
            embedder_id=embedder_id, dim=dim, max_entries=max_entries))

    def em_semantic_upsert(self, *, origin_event_id=None, vector=None, items=None):
        if items is not None:
            return self._call("em_semantic_upsert", dict(items=list(items)))
        return self._call("em_semantic_upsert", dict(
            origin_event_id=origin_event_id, vector=list(vector)))

    def em_semantic_clear(self):
        return self._call("em_semantic_clear", {})

    def em_semantic_status(self):
        return self._call("em_semantic_status", {})

    def em_semantic_list_unindexed(self, *, include_cold=True, max_items=64):
        return self._call("em_semantic_list_unindexed", dict(
            include_cold=include_cold, max_items=max_items))

    def read_plan_semantic(self, question, *, query_vector=None, route_mode=1,
                           valid_at="NOW", known_at="NOW", max_slots=0, neighbor_hops=0,
                           semantic_weight=2.4, min_cosine=0.35, exclude_origin_ids=None,
                           extra_priors=None, spatial_locus=""):
        payload = dict(
            question=question, route_mode=route_mode, valid_at=valid_at, known_at=known_at,
            semantic_weight=semantic_weight, min_cosine=min_cosine)
        if query_vector is not None:
            payload["query_vector"] = list(query_vector)
        if type(max_slots) is bool or max_slots:
            payload["max_slots"] = max_slots
        if type(neighbor_hops) is bool or neighbor_hops:
            payload["neighbor_hops"] = neighbor_hops
        if exclude_origin_ids is not None:
            payload["exclude_origin_ids"] = list(exclude_origin_ids)
        if extra_priors is not None:
            payload["extra_priors"] = list(extra_priors)
        if spatial_locus:
            payload["spatial_locus"] = str(spatial_locus)
        return self._call("read_plan_semantic", payload)

    def align_episodic_sequence_chain(self, query="", *, query_spans=None, span_vectors=None,
                                      neighbor_radius=1, min_z_snr=2.5, min_diag_coverage=0.45):
        payload = dict(
            neighbor_radius=neighbor_radius, min_z_snr=min_z_snr, min_diag_coverage=min_diag_coverage)
        if query:
            payload["query"] = query
        if query_spans is not None:
            payload["query_spans"] = list(query_spans)
        if span_vectors is not None:
            payload["span_vectors"] = [list(v) for v in span_vectors]
        return self._call("align_episodic_sequence_chain", payload)

    def hsmm_sr_status(self, *, sr_gamma=0.90, include_matrix=False):
        return self._call("hsmm_sr_status", dict(sr_gamma=sr_gamma, include_matrix=include_matrix))

    def set_capsule_format_mode(self, format_mode=0, *, max_slot_text_bytes=0):
        return self._call("set_capsule_format_mode", dict(
            format_mode=format_mode, max_slot_text_bytes=max_slot_text_bytes))

    def get_capsule_format_mode(self):
        return self._call("get_capsule_format_mode", {})

    def set_lexical_evidence_scale(self, scale):
        return self._call("set_lexical_evidence_scale", dict(scale=scale))

    def get_lexical_evidence_scale(self):
        return self._call("get_lexical_evidence_scale", {})

    def set_causal_domain_profile(self, profile):
        return self._call("set_causal_domain_profile", dict(profile=profile))

    def get_causal_domain_profile(self):
        return self._call("get_causal_domain_profile", {})

    def set_auto_hidden_state_coupling(self, enabled):
        return self._call("set_auto_hidden_state_coupling", dict(enabled=bool(enabled)))

    def get_auto_hidden_state_coupling(self):
        return self._call("get_auto_hidden_state_coupling", {})

    def tag_slot_outcome(self, origin_event_id, outcome_status, *, fold_redundant_failure=True, state_fingerprint=None):
        payload = {
            "origin_event_id": str(origin_event_id),
            "outcome_status": int(outcome_status),
            "fold_redundant_failure": bool(fold_redundant_failure),
        }
        if state_fingerprint is not None:
            payload["state_fingerprint"] = str(state_fingerprint)
        return self._call("tag_slot_outcome", payload)

    def record_causal_transition(
        self,
        src_state,
        action,
        dst_state,
        *,
        outcome_status=1,
        active_features=None,
        reward_delta=0.0,
    ):
        payload = {
            "src_state": str(src_state),
            "action": str(action),
            "dst_state": str(dst_state),
            "outcome_status": outcome_status,
            "reward_delta": float(reward_delta),
        }
        if active_features is not None:
            payload["active_features"] = [str(f) for f in active_features]
        return self._call("record_causal_transition", payload)

    def solve_world_deq(
        self,
        current_state,
        *,
        active_features=None,
        goal_states=None,
        goal_potentials=None,
        goals=None,
        gamma=0.90,
        max_iters=32,
    ):
        payload = {
            "current_state": str(current_state),
            "gamma": float(gamma),
            "max_iters": int(max_iters),
        }
        if active_features is not None:
            payload["active_features"] = [str(f) for f in active_features]
        if goals is not None:
            payload["goals"] = {str(k): float(v) for k, v in dict(goals).items()}
        elif goal_states is not None:
            payload["goal_states"] = [str(s) for s in goal_states]
            payload["goal_potentials"] = [float(p) for p in (goal_potentials or [])]
        return self._call("solve_world_deq", payload)

    def reset_causal_world(self):
        return self._call("reset_causal_world", {})

    def set_sampling_config(self, *, temperature=0.0, top_p=1.0, top_k=0, min_p=0.0,
                            repetition_penalty=1.0, presence_penalty=0.0, frequency_penalty=0.0, seed=0):
        return self._call("set_sampling_config", dict(
            temperature=temperature, top_p=top_p, top_k=top_k, min_p=min_p,
            repetition_penalty=repetition_penalty, presence_penalty=presence_penalty,
            frequency_penalty=frequency_penalty, seed=seed))

    def get_sampling_config(self):
        return self._call("get_sampling_config", {})

    def set_logit_energy_rules(self, rules):
        return self._call("set_logit_energy_rules", {"rules": list(rules or [])})

    def clear_logit_energy_rules(self):
        return self._call("clear_logit_energy_rules", {})

    def attach_tokenizer_json(self, tokenizer_json_path):
        return self._call("attach_tokenizer_json", {
            "tokenizer_json_path": "" if tokenizer_json_path is None else str(tokenizer_json_path),
        })

    def set_subword_closure_enabled(self, enabled):
        return self._call("set_subword_closure_enabled", {"enabled": enabled})

    def omega_transfer(
        self,
        entity_key,
        dst_holder,
        *,
        src_holder="",
        quantity=1.0,
        confidence=1.0,
        is_self_invariant=False,
    ):
        payload = {
            "entity_key": str(entity_key),
            "dst_holder": str(dst_holder),
            "quantity": float(quantity),
            "confidence": float(confidence),
            "is_self_invariant": bool(is_self_invariant),
        }
        if src_holder:
            payload["src_holder"] = str(src_holder)
        return self._call("omega_transfer", payload)

    def omega_query(self, entity_key):
        res = self._call("omega_query", {"entity_key": str(entity_key)})
        return res["entry"] if res.get("found") else None

    def omega_list_holder(self, holder_key, *, max_entries=256):
        return self._call(
            "omega_list_holder",
            {"holder_key": str(holder_key), "max_entries": int(max_entries)},
        )

    def omega_reset(self):
        return self._call("omega_reset", {})

    def omega_observe_role_filler_step(
        self,
        observations,
        *,
        d_vec=None,
        occlude_unseen_visible=False,
        match_cosine_threshold=0.82,
        origin_event_id=None,
        allow_anchored_eviction=False,
    ):
        payload = {
            "observations": list(observations or []),
            "occlude_unseen_visible": occlude_unseen_visible,
            "match_cosine_threshold": match_cosine_threshold,
            "allow_anchored_eviction": allow_anchored_eviction,
        }
        if d_vec is not None:
            payload["d_vec"] = d_vec
        if origin_event_id is not None:
            payload["origin_event_id"] = origin_event_id
        return self._call("omega_observe_role_filler_step", payload)

    def omega_query_role_filler(self, query_filler_vec, *, d_vec=None, match_cosine_threshold=0.82):
        payload = {
            "query_filler_vec": [float(x) for x in query_filler_vec],
            "match_cosine_threshold": match_cosine_threshold,
        }
        if d_vec is not None:
            payload["d_vec"] = d_vec
        return self._call("omega_query_role_filler", payload)

    def omega_query_role_filler_anchors(
        self,
        query_spans,
        *,
        d_vec=None,
        exclude_origin_ids=None,
        top_k=4,
        min_coupling_score=0.55,
    ):
        payload = {
            "query_spans": [list(row) for row in query_spans],
            "top_k": top_k,
            "min_coupling_score": min_coupling_score,
        }
        if d_vec is not None:
            payload["d_vec"] = d_vec
        if exclude_origin_ids is not None:
            payload["exclude_origin_ids"] = list(exclude_origin_ids)
        return self._call("omega_query_role_filler_anchors", payload)

    def omega_get_telemetry(self):
        return self._call("omega_get_telemetry", {})

    def omega_get_role_filler_summary(self):
        return self._call("omega_get_role_filler_summary", {})

    def configure_ltc_gate(
        self,
        *,
        enabled=True,
        self_tau_multiplier=4.0,
        transient_tau_multiplier=0.25,
        omega_anchor_boost=1.0,
    ):
        return self._call(
            "configure_ltc_gate",
            {
                "enabled": bool(enabled),
                "self_tau_multiplier": float(self_tau_multiplier),
                "transient_tau_multiplier": float(transient_tau_multiplier),
                "omega_anchor_boost": float(omega_anchor_boost),
            },
        )

    def get_ltc_gate(self):
        return self._call("get_ltc_gate", {})

    def compile_world_logit_energy(
        self,
        current_state,
        candidates,
        *,
        active_features=None,
        goal_states=None,
        goal_potentials=None,
        goals=None,
        turn_prefix_token_ids=None,
        gamma=0.90,
        rollout_horizon=32,
    ):
        payload = {
            "current_state": str(current_state),
            "candidates": [
                {
                    "action_key": str(c["action_key"]),
                    "action_token_ids": [int(t) for t in c["action_token_ids"]],
                }
                for c in (candidates or [])
            ],
            "gamma": float(gamma),
            "rollout_horizon": int(rollout_horizon),
        }
        if active_features is not None:
            payload["active_features"] = [str(f) for f in active_features]
        if goals is not None:
            payload["goals"] = {str(k): float(v) for k, v in dict(goals).items()}
        elif goal_states is not None:
            payload["goal_states"] = [str(s) for s in goal_states]
            payload["goal_potentials"] = [float(p) for p in (goal_potentials or [])]
        if turn_prefix_token_ids is not None:
            payload["turn_prefix_token_ids"] = [int(t) for t in turn_prefix_token_ids]
        return self._call("compile_world_logit_energy", payload)

    def export_associative_matrices(self, *, beta_slow=1.0, include_matrix=True):
        return self._call(
            "export_associative_matrices",
            {"beta_slow": float(beta_slow), "include_matrix": bool(include_matrix)},
        )

    def export_active_synaptic_bindings(self, *, beta_slow=1.0, part_weights=(1.0, 1.0, 1.0, 1.0)):
        return self._call(
            "export_active_synaptic_bindings",
            {
                "beta_slow": float(beta_slow),
                "part_weights": [float(w) for w in part_weights],
            },
        )

    def create_gdn_adapter(
        self,
        model_arch_tag,
        *,
        num_layers=24,
        num_v_heads=16,
        head_v_dim=128,
        head_k_dim=128,
    ):
        return self._call(
            "create_gdn_adapter",
            {
                "model_arch_tag": str(model_arch_tag),
                "num_layers": int(num_layers),
                "num_v_heads": int(num_v_heads),
                "head_v_dim": int(head_v_dim),
                "head_k_dim": int(head_k_dim),
            },
        )

    def fit_gdn_adapter_head_ridge(
        self,
        *,
        layer_idx,
        v_head_idx,
        gdn_queries,
        gdn_targets,
        part_weights=(1.0, 1.0, 1.0, 1.0),
        gamma=1.0,
        v9_keys=None,
        v9_vals=None,
        beta_slow=1.0,
        ridge_lambda=1.0e-5,
        sample_count=None,
    ):
        payload = {
            "layer_idx": int(layer_idx),
            "v_head_idx": int(v_head_idx),
            "part_weights": [float(w) for w in part_weights],
            "gamma": float(gamma),
            "beta_slow": float(beta_slow),
            "ridge_lambda": float(ridge_lambda),
            "gdn_queries": gdn_queries,
            "gdn_targets": gdn_targets,
        }
        if sample_count is not None:
            payload["sample_count"] = int(sample_count)
        if v9_keys is not None:
            payload["v9_keys"] = v9_keys
        if v9_vals is not None:
            payload["v9_vals"] = v9_vals
        return self._call("fit_gdn_adapter_head_ridge", payload)

    def fit_and_save_gdn_adapter(
        self,
        model_arch_tag,
        *,
        num_layers=24,
        num_v_heads=16,
        head_v_dim=128,
        head_k_dim=128,
        layer_idx=0,
        v_head_idx=0,
        gdn_queries,
        gdn_targets,
        part_weights=(1.0, 1.0, 1.0, 1.0),
        gamma=1.0,
        v9_keys=None,
        v9_vals=None,
        beta_slow=1.0,
        ridge_lambda=1.0e-5,
        save_path="",
        sample_count=None,
    ):
        payload = {
            "model_arch_tag": str(model_arch_tag),
            "num_layers": int(num_layers),
            "num_v_heads": int(num_v_heads),
            "head_v_dim": int(head_v_dim),
            "head_k_dim": int(head_k_dim),
            "layer_idx": int(layer_idx),
            "v_head_idx": int(v_head_idx),
            "part_weights": [float(w) for w in part_weights],
            "gamma": float(gamma),
            "beta_slow": float(beta_slow),
            "ridge_lambda": float(ridge_lambda),
            "gdn_queries": gdn_queries,
            "gdn_targets": gdn_targets,
        }
        if save_path:
            payload["save_path"] = str(save_path)
        if sample_count is not None:
            payload["sample_count"] = int(sample_count)
        if v9_keys is not None:
            payload["v9_keys"] = v9_keys
        if v9_vals is not None:
            payload["v9_vals"] = v9_vals
        return self._call("fit_and_save_gdn_adapter", payload)

    def save_gdn_adapter(self, path):
        return self._call("save_gdn_adapter", {"path": str(path)})

    def load_gdn_adapter(self, path):
        return self._call("load_gdn_adapter", {"path": str(path)})

    def get_gdn_adapter_info(self):
        return self._call("get_gdn_adapter_info", {})

    def project_gdn_synaptic_delta(
        self,
        layer_idx,
        *,
        beta_slow=1.0,
        global_scale=1.0,
        include_delta=True,
    ):
        return self._call(
            "project_gdn_synaptic_delta",
            {
                "layer_idx": int(layer_idx),
                "beta_slow": float(beta_slow),
                "global_scale": float(global_scale),
                "include_delta": bool(include_delta),
            },
        )

    def inject_h_into_gdn_state(self, *, beta_slow=1.0, global_scale=1.0):
        return self._call(
            "inject_h_into_gdn_state",
            {"beta_slow": float(beta_slow), "global_scale": float(global_scale)},
        )

    def clear_gdn_synaptic_state(self):
        return self._call("clear_gdn_synaptic_state", {})

    def sae_encode_vector_set(
        self,
        set_vectors,
        *,
        set_count=None,
        d_vec=None,
        top_k=6,
        online_adapt=False,
        adapt_lr=0.05,
    ):
        payload = {
            "set_vectors": set_vectors,
            "top_k": int(top_k),
            "online_adapt": bool(online_adapt),
            "adapt_lr": float(adapt_lr),
        }
        if set_count is not None:
            payload["set_count"] = int(set_count)
        if d_vec is not None:
            payload["d_vec"] = int(d_vec)
        return self._call("sae_encode_vector_set", payload)

    def record_tensor_causal_transition(
        self,
        src_set,
        action_vec,
        dst_set,
        *,
        d_vec=None,
        outcome_status="success",
        reward_delta=0.0,
    ):
        payload = {
            "src_set": src_set,
            "action_vec": action_vec,
            "dst_set": dst_set,
            "outcome_status": outcome_status,
            "reward_delta": float(reward_delta),
        }
        if d_vec is not None:
            payload["d_vec"] = int(d_vec)
        return self._call("record_tensor_causal_transition", payload)

    def solve_world_dnc_deq(
        self,
        current_state,
        *,
        active_features=None,
        goal_states=None,
        goal_potentials=None,
        goals=None,
        gamma=0.90,
        dnc_linkage_weight=0.25,
        epistemic_beta=0.35,
        max_iters=32,
    ):
        payload = {
            "current_state": str(current_state),
            "gamma": float(gamma),
            "dnc_linkage_weight": float(dnc_linkage_weight),
            "epistemic_beta": float(epistemic_beta),
            "max_iters": int(max_iters),
        }
        if active_features is not None:
            payload["active_features"] = [str(f) for f in active_features]
        if goals is not None:
            payload["goals"] = {str(k): float(v) for k, v in dict(goals).items()}
        elif goal_states is not None:
            payload["goal_states"] = [str(s) for s in goal_states]
            payload["goal_potentials"] = [float(p) for p in (goal_potentials or [])]
        return self._call("solve_world_dnc_deq", payload)

    def configure_ssm_write_gate(
        self,
        *,
        enabled=True,
        surprise_weight=1.50,
        specificity_weight=1.25,
        bias=-0.80,
        min_dt=0.15,
        max_dt=3.00,
    ):
        return self._call(
            "configure_ssm_write_gate",
            {
                "enabled": bool(enabled),
                "surprise_weight": float(surprise_weight),
                "specificity_weight": float(specificity_weight),
                "bias": float(bias),
                "min_dt": float(min_dt),
                "max_dt": float(max_dt),
            },
        )

    def get_ssm_write_gate(self):
        return self._call("get_ssm_write_gate", {})

    def evaluate_slot_ssm_dt(self, origin_event_id):
        res = self._call("evaluate_slot_ssm_dt", {"origin_event_id": str(origin_event_id)})
        return res["dt"] if res.get("found") else None

    def dream_consolidate_ttt(
        self,
        now_utc_iso,
        *,
        dream_rollouts=16,
        rollout_depth=3,
        ttt_lr=0.15,
    ):
        return self._call(
            "dream_consolidate_ttt",
            {
                "now_utc_iso": str(now_utc_iso),
                "dream_rollouts": int(dream_rollouts),
                "rollout_depth": int(rollout_depth),
                "ttt_lr": float(ttt_lr),
            },
        )

    def evaluate_dream_multihop_mse(self, *, rollout_depth=3):
        return self._call("evaluate_dream_multihop_mse", {"rollout_depth": int(rollout_depth)})

    def configure_cold_rvq_codec(self, *, enabled=True, num_stages=4):
        return self._call(
            "configure_cold_rvq_codec",
            {"enabled": bool(enabled), "num_stages": int(num_stages)},
        )

    def get_cold_rvq_codec(self):
        return self._call("get_cold_rvq_codec", {})

    def get_cold_slot_vectors(self, cold_index):
        res = self._call("get_cold_slot_vectors", {"cold_index": int(cold_index)})
        return res if res.get("found") else None

    # ------------------------------------------------------------------
    # P5-1: Full-Attention a-film + Virtual Synaptic KV Landmarks ('V9FA')
    # ------------------------------------------------------------------
    def create_fa_adapter(
        self,
        model_arch_tag,
        *,
        num_layers=24,
        num_attn_heads=8,
        num_kv_heads=2,
        attn_head_dim=256,
        max_landmarks=8,
    ):
        return self._call(
            "create_fa_adapter",
            {
                "model_arch_tag": model_arch_tag,
                "num_layers": num_layers,
                "num_attn_heads": num_attn_heads,
                "num_kv_heads": num_kv_heads,
                "attn_head_dim": attn_head_dim,
                "max_landmarks": max_landmarks,
            },
        )

    def fit_fa_adapter_layer_ridge(
        self,
        layer_idx,
        fa_queries,
        fa_targets,
        *,
        v9_keys=None,
        v9_vals=None,
        afilm_gamma_targets=None,
        afilm_beta_targets=None,
        part_weights=None,
        kv_gain=12.0,
        afilm_gain=1.0,
        beta_slow=1.0,
        ridge_lambda=1e-5,
        sample_count=None,
    ):
        payload = {
            "layer_idx": layer_idx,
            "fa_queries": fa_queries,
            "fa_targets": fa_targets,
            "kv_gain": kv_gain,
            "afilm_gain": afilm_gain,
            "beta_slow": beta_slow,
            "ridge_lambda": ridge_lambda,
        }
        if part_weights is not None:
            payload["part_weights"] = part_weights
        if v9_keys is not None:
            payload["v9_keys"] = v9_keys
        if v9_vals is not None:
            payload["v9_vals"] = v9_vals
        if afilm_gamma_targets is not None:
            payload["afilm_gamma_targets"] = afilm_gamma_targets
        if afilm_beta_targets is not None:
            payload["afilm_beta_targets"] = afilm_beta_targets
        if sample_count is not None:
            payload["sample_count"] = sample_count
        return self._call("fit_fa_adapter_layer_ridge", payload)

    def fit_and_save_fa_adapter(
        self,
        model_arch_tag,
        *,
        num_layers,
        num_attn_heads,
        num_kv_heads,
        attn_head_dim,
        max_landmarks=8,
        layer_idx=0,
        fa_queries,
        fa_targets,
        v9_keys=None,
        v9_vals=None,
        afilm_gamma_targets=None,
        afilm_beta_targets=None,
        part_weights=None,
        kv_gain=12.0,
        afilm_gain=1.0,
        beta_slow=1.0,
        ridge_lambda=1e-5,
        sample_count=None,
        save_path=None,
    ):
        payload = {
            "model_arch_tag": model_arch_tag,
            "num_layers": num_layers,
            "num_attn_heads": num_attn_heads,
            "num_kv_heads": num_kv_heads,
            "attn_head_dim": attn_head_dim,
            "max_landmarks": max_landmarks,
            "layer_idx": layer_idx,
            "fa_queries": fa_queries,
            "fa_targets": fa_targets,
            "kv_gain": kv_gain,
            "afilm_gain": afilm_gain,
            "beta_slow": beta_slow,
            "ridge_lambda": ridge_lambda,
        }
        if part_weights is not None:
            payload["part_weights"] = part_weights
        if v9_keys is not None:
            payload["v9_keys"] = v9_keys
        if v9_vals is not None:
            payload["v9_vals"] = v9_vals
        if afilm_gamma_targets is not None:
            payload["afilm_gamma_targets"] = afilm_gamma_targets
        if afilm_beta_targets is not None:
            payload["afilm_beta_targets"] = afilm_beta_targets
        if sample_count is not None:
            payload["sample_count"] = sample_count
        if save_path is not None:
            payload["save_path"] = str(save_path)
        return self._call("fit_and_save_fa_adapter", payload)

    def save_fa_adapter(self, path):
        return self._call("save_fa_adapter", {"path": str(path)})

    def load_fa_adapter(self, path):
        return self._call("load_fa_adapter", {"path": str(path)})

    def get_fa_adapter_info(self):
        return self._call("get_fa_adapter_info", {})

    def project_fa_synaptic_state(
        self,
        layer_idx=0,
        *,
        beta_slow=1.0,
        part_weights=None,
        max_slots=8,
        global_scale=1.0,
        include_tensors=True,
    ):
        payload = {
            "layer_idx": layer_idx,
            "beta_slow": beta_slow,
            "max_slots": max_slots,
            "global_scale": global_scale,
            "include_tensors": include_tensors,
        }
        if part_weights is not None:
            payload["part_weights"] = part_weights
        return self._call("project_fa_synaptic_state", payload)

    def inject_h_into_fa_state(
        self,
        *,
        beta_slow=1.0,
        part_weights=None,
        max_slots=8,
        global_scale=1.0,
    ):
        payload = {
            "beta_slow": beta_slow,
            "max_slots": max_slots,
            "global_scale": global_scale,
        }
        if part_weights is not None:
            payload["part_weights"] = part_weights
        return self._call("inject_h_into_fa_state", payload)

    def clear_fa_synaptic_state(self):
        return self._call("clear_fa_synaptic_state", {})

    def inject_h_into_hybrid_model(
        self,
        *,
        beta_slow=1.0,
        part_weights=None,
        max_slots=8,
        gdn_global_scale=1.0,
        fa_global_scale=1.0,
    ):
        payload = {
            "beta_slow": beta_slow,
            "max_slots": max_slots,
            "gdn_global_scale": gdn_global_scale,
            "fa_global_scale": fa_global_scale,
        }
        if part_weights is not None:
            payload["part_weights"] = part_weights
        return self._call("inject_h_into_hybrid_model", payload)

    def clear_hybrid_synaptic_state(self):
        return self._call("clear_hybrid_synaptic_state", {})

    def build_em_anchor_frame(self, anchor_texts, *, target_layer=-1):
        return self._call("build_em_anchor_frame", {"anchor_texts": list(anchor_texts), "target_layer": target_layer})

    def set_em_anchor_frame(self, u_m, *, mean=None):
        return self._call("set_em_anchor_frame", {"u_m": u_m, **({"mean": mean} if mean is not None else {})})

    def set_em_anchor_whitener(self, *, key_mu=None, key_whiten=None, val_mu=None):
        p = {k: list(v) for k, v in (("key_mu", key_mu), ("key_whiten", key_whiten), ("val_mu", val_mu)) if v is not None}
        return self._call("set_em_anchor_whitener", p)

    def save_em_anchor_frame(self, path): return self._call("save_em_anchor_frame", {"path": str(path)})
    def load_em_anchor_frame(self, path): return self._call("load_em_anchor_frame", {"path": str(path)})

    def project_em_anchor_vec(self, h_vec, *, include_tangent=False):
        return self._call("project_em_anchor_vec", {"h_vec": list(h_vec), "include_tangent": include_tangent})

    def ws_write_anchor_binding(self, key_vec, val_vec, *, nlms_lr=1.0, head_group=-1):
        return self._call("ws_write_anchor_binding", {"key_vec": list(key_vec), "val_vec": list(val_vec), "nlms_lr": nlms_lr, "head_group": int(head_group)})

    def inject_ws_query_into_hybrid_model(self, query_vec, *, beta_slow=1.0, part_weights=None, alpha_gain=1.0,
        gdn_global_scale=0.08, fa_global_scale=1.0, max_gdn_head_frob=0.50, max_fa_kv_head_norm=64.0,
        min_activation_norm=0.05, zero_gate_on_empty=True, include_delta_h=False):
        payload = {"query_vec": list(query_vec), "beta_slow": beta_slow, "alpha_gain": alpha_gain,
            "gdn_global_scale": gdn_global_scale, "fa_global_scale": fa_global_scale, "max_gdn_head_frob": max_gdn_head_frob,
            "max_fa_kv_head_norm": max_fa_kv_head_norm, "min_activation_norm": min_activation_norm,
            "zero_gate_on_empty": zero_gate_on_empty, "include_delta_h": include_delta_h,
            **({"part_weights": part_weights} if part_weights is not None else {})}
        return self._call("inject_ws_query_into_hybrid_model", payload)

    def synaptic_slow_weight_telemetry(self, *, beta_slow=1.0):
        return self._call("synaptic_slow_weight_telemetry", {"beta_slow": beta_slow})

    def set_em_cue_common_mode(self, *, bg_mu=None, cm_basis=None):
        p = {}
        if bg_mu is not None: p["bg_mu"] = list(bg_mu)
        if cm_basis is not None: p["cm_basis"] = [list(r) for r in cm_basis]
        return self._call("set_em_cue_common_mode", p)

    def calibrate_em_cue_common_mode(self, texts, *, cue_layer=28, k_cm=2):
        return self._call("calibrate_em_cue_common_mode", {"texts": [str(t) for t in texts], "cue_layer": cue_layer, "k_cm": k_cm})

    def append_cold_neural_trace(self, z_k, v0_unit, *, hrr_z_steps=None, hrr_v_steps=None, cue_tids=None):
        p = {"z_k": list(z_k), "v0_unit": list(v0_unit)}
        if hrr_z_steps is not None:
            p["hrr_z_steps"] = [list(r) for r in hrr_z_steps]
        if hrr_v_steps is not None:
            p["hrr_v_steps"] = [list(r) for r in hrr_v_steps]
        if cue_tids is not None:
            p["cue_tids"] = [int(t) for t in cue_tids]
        return self._call("append_cold_neural_trace", p)

    def cold_neural_trace_count(self):
        return self._call("cold_neural_trace_count", {})

    def clear_cold_neural_traces(self):
        return self._call("clear_cold_neural_traces", {})

    def rehydrate_top_k_neural_traces(
        self,
        z_q,
        *,
        query_tids=None,
        query_tid_weights=None,
        max_k=8,
        min_score=0.25,
        min_z_snr=2.0,
        temperature=8.0,
    ):
        p = {
            "z_q": list(z_q),
            "max_k": int(max_k),
            "min_score": float(min_score),
            "min_z_snr": float(min_z_snr),
            "temperature": float(temperature),
        }
        if query_tids is not None:
            p["query_tids"] = [int(t) for t in query_tids]
        if query_tid_weights is not None:
            p["query_tid_weights"] = [float(w) for w in query_tid_weights]
        return self._call("rehydrate_top_k_neural_traces", p)

    def inject_top_k_traces_into_hybrid_model(
        self,
        query_vec=None,
        *,
        z_q=None,
        query_tids=None,
        query_tid_weights=None,
        max_k=8,
        min_score=0.25,
        min_z_snr=2.0,
        temperature=8.0,
        alpha_gain=1.0,
        gdn_global_scale=0.08,
        fa_global_scale=1.0,
        max_gdn_head_frob=0.50,
        max_fa_kv_head_norm=64.0,
        zero_gate_on_empty=True,
    ):
        p = {
            "max_k": int(max_k),
            "min_score": float(min_score),
            "min_z_snr": float(min_z_snr),
            "temperature": float(temperature),
            "alpha_gain": float(alpha_gain),
            "gdn_global_scale": float(gdn_global_scale),
            "fa_global_scale": float(fa_global_scale),
            "max_gdn_head_frob": float(max_gdn_head_frob),
            "max_fa_kv_head_norm": float(max_fa_kv_head_norm),
            "zero_gate_on_empty": bool(zero_gate_on_empty),
        }
        if query_vec is not None:
            p["query_vec"] = list(query_vec)
        if z_q is not None:
            p["z_q"] = list(z_q)
        if query_tids is not None:
            p["query_tids"] = [int(t) for t in query_tids]
        if query_tid_weights is not None:
            p["query_tid_weights"] = [float(w) for w in query_tid_weights]
        return self._call("inject_top_k_traces_into_hybrid_model", p)

    def pool_em_salience_cue(self, spans, *, temperature=3.0):
        return self._call("pool_em_salience_cue", {"spans": [list(s) for s in spans], "temperature": temperature})

    def build_or_set_em_lm_manifold(self, *, vocab_size=None, m_lm_unit=None):
        if m_lm_unit is not None:
            return self._call("build_or_set_em_lm_manifold", {"vocab_size": int(vocab_size), "m_lm_unit": list(m_lm_unit)})
        return self._call("build_or_set_em_lm_manifold", {})

    def ws_ingest_neural_experience(self, text, *, cue_layer=28, logit_layer=31, nlms_lr=0.75, sweeps=2,
                                    closure_logit_thresh=18.0, jump_margin=8.0, max_span_tokens=4, max_focus_words=2):
        return self._call("ws_ingest_neural_experience", {"text": str(text), "cue_layer": cue_layer, "logit_layer": logit_layer,
            "nlms_lr": nlms_lr, "sweeps": sweeps, "closure_logit_thresh": closure_logit_thresh, "jump_margin": jump_margin,
            "max_span_tokens": max_span_tokens, "max_focus_words": max_focus_words})

    def arm_ws_tangent_logit_gate(self, *, query_text=None, query_vec=None, cue_layer=28, beta_slow=1.0, gamma_scale=28.0,
                                  min_activation_norm=0.28, norm_saturation=0.45, max_chain_steps=4, normalize_direction=True,
                                  min_z_snr=8.0, min_top1_proj=0.22):
        p = {"cue_layer": cue_layer, "beta_slow": beta_slow, "gamma_scale": gamma_scale,
             "min_activation_norm": min_activation_norm, "norm_saturation": norm_saturation,
             "max_chain_steps": max_chain_steps, "normalize_direction": bool(normalize_direction),
             "min_z_snr": min_z_snr, "min_top1_proj": min_top1_proj}
        if query_text is not None: p["query_text"] = str(query_text)
        if query_vec is not None: p["query_vec"] = list(query_vec)
        return self._call("arm_ws_tangent_logit_gate", p)

    def clear_ws_tangent_logit_gate(self): return self._call("clear_ws_tangent_logit_gate", {})
    def tangent_gate_receipt(self): return self._call("tangent_gate_receipt", {})

    # ------------------------------------------------------------------
    # P5-2: Cross-Device Heterogeneous Effector GNN x Procrustes
    # ------------------------------------------------------------------
    def register_effector_spec(
        self,
        effector_key,
        *,
        arity=1,
        param_role_bits=0,
        reversible_flag=False,
        cost_prior=0.0,
    ):
        return self._call(
            "register_effector_spec",
            {
                "effector_key": effector_key,
                "arity": arity,
                "param_role_bits": param_role_bits,
                "reversible_flag": reversible_flag,
                "cost_prior": cost_prior,
            },
        )

    def get_effector_spec(self, effector_key):
        res = self._call("get_effector_spec", {"effector_key": effector_key})
        return res if res.get("found") else None

    def record_effector_latent_delta(
        self,
        effector_key,
        prev_set,
        cur_set,
        *,
        d_vec=None,
        ema_alpha=0.25,
    ):
        payload = {
            "effector_key": effector_key,
            "prev_set": prev_set,
            "cur_set": cur_set,
            "ema_alpha": ema_alpha,
        }
        if d_vec is not None:
            payload["d_vec"] = d_vec
        return self._call("record_effector_latent_delta", payload)

    def align_heterogeneous_effectors(
        self,
        *,
        anchors=None,
        sinkhorn_tau=0.10,
        max_entries=128,
    ):
        payload = {
            "sinkhorn_tau": sinkhorn_tau,
            "max_entries": max_entries,
        }
        if anchors is not None:
            payload["anchors"] = anchors
        return self._call("align_heterogeneous_effectors", payload)

    def solve_heterogeneous_target_deq(
        self,
        current_state,
        *,
        active_features=None,
        goals=None,
        goal_states=None,
        goal_potentials=None,
        anchors=None,
        gamma=0.90,
        dnc_linkage_weight=0.25,
        epistemic_beta=0.35,
        sinkhorn_tau=0.10,
        max_iters=32,
    ):
        payload = {
            "current_state": current_state,
            "gamma": gamma,
            "dnc_linkage_weight": dnc_linkage_weight,
            "epistemic_beta": epistemic_beta,
            "sinkhorn_tau": sinkhorn_tau,
            "max_iters": max_iters,
        }
        if active_features is not None:
            payload["active_features"] = active_features
        if goals is not None:
            payload["goals"] = goals
        elif goal_states is not None:
            payload["goal_states"] = goal_states
            payload["goal_potentials"] = goal_potentials if goal_potentials is not None else []
        if anchors is not None:
            payload["anchors"] = anchors
        return self._call("solve_heterogeneous_target_deq", payload)

    # ------------------------------------------------------------------
    # P5-3: Continuous SAE Step Outcome, DNC Logit-Energy & Proprio Reflex
    # ------------------------------------------------------------------
    def encode_tensor_state_signature(self, set_vectors, *, d_vec=None):
        payload = {"set_vectors": set_vectors}
        if d_vec is not None:
            payload["d_vec"] = d_vec
        return self._call("encode_tensor_state_signature", payload)

    def observe_tensor_step_outcome(
        self,
        prev_set,
        action_key,
        cur_set,
        *,
        action_instance=None,
        d_vec=None,
        explicit_fail_flag=False,
        reward_delta=0.0,
        noop_l1_threshold=0.05,
    ):
        payload = {
            "prev_set": prev_set,
            "action_key": action_key,
            "cur_set": cur_set,
            "explicit_fail_flag": explicit_fail_flag,
            "reward_delta": reward_delta,
            "noop_l1_threshold": noop_l1_threshold,
        }
        if action_instance is not None:
            payload["action_instance"] = action_instance
        if d_vec is not None:
            payload["d_vec"] = d_vec
        return self._call("observe_tensor_step_outcome", payload)

    def compile_world_dnc_logit_energy(
        self,
        current_state,
        candidates,
        *,
        active_features=None,
        goals=None,
        goal_states=None,
        goal_potentials=None,
        turn_prefix_token_ids=None,
        gamma=0.90,
        dnc_linkage_weight=0.25,
        epistemic_beta=0.35,
        rollout_horizon=32,
    ):
        payload = {
            "current_state": current_state,
            "candidates": candidates,
            "gamma": gamma,
            "dnc_linkage_weight": dnc_linkage_weight,
            "epistemic_beta": epistemic_beta,
            "rollout_horizon": rollout_horizon,
        }
        if active_features is not None:
            payload["active_features"] = active_features
        if goals is not None:
            payload["goals"] = goals
        elif goal_states is not None:
            payload["goal_states"] = goal_states
            payload["goal_potentials"] = goal_potentials if goal_potentials is not None else []
        if turn_prefix_token_ids is not None:
            payload["turn_prefix_token_ids"] = turn_prefix_token_ids
        return self._call("compile_world_dnc_logit_energy", payload)

    def set_proprioceptive_gate(
        self,
        valid_first_token_ids,
        *,
        decision_prefix_token_ids=None,
        min_valid_prior_mass=0.50,
        abort_on_mismatch=True,
        suffix_match=False,
    ):
        payload = {
            "valid_first_token_ids": valid_first_token_ids,
            "min_valid_prior_mass": min_valid_prior_mass,
            "abort_on_mismatch": abort_on_mismatch,
            "suffix_match": suffix_match,
        }
        if decision_prefix_token_ids is not None:
            payload["decision_prefix_token_ids"] = decision_prefix_token_ids
        return self._call("set_proprioceptive_gate", payload)

    def clear_proprioceptive_gate(self):
        return self._call("clear_proprioceptive_gate", {})

    def get_proprioceptive_receipt(self):
        return self._call("get_proprioceptive_receipt", {})

    def set_action_schema_dfa(
        self,
        commands,
        *,
        decision_suffixes=None,
        terminator_token_ids=None,
    ):
        payload = {"commands": commands}
        if decision_suffixes is not None:
            payload["decision_suffixes"] = decision_suffixes
        if terminator_token_ids is not None:
            payload["terminator_token_ids"] = terminator_token_ids
        return self._call("set_action_schema_dfa", payload)

    def clear_action_schema_dfa(self):
        return self._call("clear_action_schema_dfa", {})

    def encode_text(self, text):
        return self._call("encode_text", {"text": str(text)})["token_ids"]

    def decode_tokens(self, token_ids):
        return self._call("decode_tokens", {"token_ids": [int(t) for t in token_ids]})["text"]

    def capture_k_span_hidden(
        self,
        *,
        text=None,
        token_ids=None,
        span_end_indices=None,
        max_spans=8,
        target_layer=-1,
        normalize_and_center=True,
    ):
        payload = {
            "max_spans": max_spans,
            "target_layer": target_layer,
            "normalize_and_center": bool(normalize_and_center),
        }
        if text is not None:
            payload["text"] = str(text)
        if token_ids is not None:
            payload["token_ids"] = [int(t) for t in token_ids]
        if span_end_indices is not None:
            payload["span_end_indices"] = [int(i) for i in span_end_indices]
        return self._call("capture_k_span_hidden", payload)

    def copy_step0_logits(self, *, vocab_cap=262144):
        return self._call("copy_step0_logits", {"vocab_cap": int(vocab_cap)})["logits"]

    def metal_operator_telemetry(self):
        return self._call("metal_operator_telemetry", {})

    def set_subspace_dedup_enabled(self, enabled):
        if not isinstance(enabled, bool):
            raise NativeError("set_subspace_dedup_enabled", -22, "enabled must be bool")
        return self._call("set_subspace_dedup_enabled", {"enabled": enabled})

    def set_interoception_prose_enabled(self, enabled):
        if not isinstance(enabled, bool):
            raise NativeError("set_interoception_prose_enabled", -22, "enabled must be bool")
        return self._call("set_interoception_prose_enabled", {"enabled": enabled})

    def get_interoception_prose_enabled(self):
        return self._call("get_interoception_prose_enabled", {})

    def subspace_dedup_telemetry(self):
        return self._call("subspace_dedup_telemetry", {})

    def configure_em_latent_belief(
        self,
        *,
        dim,
        tau_base=6.0,
        surprise_kappa=1.5,
        repulsive_decay=0.85,
        query_blend_alpha=0.35,
        energy_pos_gain=6.0,
        energy_rep_gain=18.0,
    ):
        return self._call(
            "configure_em_latent_belief",
            {
                "dim": dim,
                "tau_base": tau_base,
                "surprise_kappa": surprise_kappa,
                "repulsive_decay": repulsive_decay,
                "query_blend_alpha": query_blend_alpha,
                "energy_pos_gain": energy_pos_gain,
                "energy_rep_gain": energy_rep_gain,
            },
        )

    def set_em_latent_belief_enabled(self, enabled):
        if not isinstance(enabled, bool):
            raise NativeError("set_em_latent_belief_enabled", -22, "enabled must be bool")
        return self._call("set_em_latent_belief_enabled", {"enabled": enabled})

    def clear_em_latent_belief(self):
        return self._call("clear_em_latent_belief", {})

    def step_em_latent_belief(
        self,
        obs_vec,
        *,
        dt=1.0,
        salience_gain=1.0,
        outcome_status=0,
        action_vec=None,
    ):
        payload = {
            "obs_vec": [float(v) for v in obs_vec],
            "dt": dt,
            "salience_gain": salience_gain,
            "outcome_status": outcome_status,
        }
        if action_vec is not None:
            payload["action_vec"] = [float(v) for v in action_vec]
        return self._call("step_em_latent_belief", payload)

    def read_em_latent_belief(self, *, include_vector=False):
        return self._call("read_em_latent_belief", {"include_vector": bool(include_vector)})

    def compile_em_belief_logit_energy(
        self,
        candidates,
        *,
        turn_prefix_token_ids=None,
        min_pos_cosine=0.10,
        min_rep_cosine=0.25,
    ):
        payload = {
            "candidates": candidates,
            "min_pos_cosine": min_pos_cosine,
            "min_rep_cosine": min_rep_cosine,
        }
        if turn_prefix_token_ids is not None:
            payload["turn_prefix_token_ids"] = turn_prefix_token_ids
        return self._call("compile_em_belief_logit_energy", payload)

    def configure_multiturn_lcp(
        self,
        *,
        max_checkpoints=4,
        max_checkpoint_bytes=256 * 1024 * 1024,
        record_post_turn_checkpoint=True,
    ):
        return self._call(
            "configure_multiturn_lcp",
            {
                "max_checkpoints": max_checkpoints,
                "max_checkpoint_bytes": max_checkpoint_bytes,
                "record_post_turn_checkpoint": bool(record_post_turn_checkpoint),
            },
        )

    def clear_multiturn_lcp(self):
        return self._call("clear_multiturn_lcp", {})

    def capture_multiturn_lcp_text_prefix(self, prefix):
        return self._call("capture_multiturn_lcp_text_prefix", {"prefix": prefix})

    def execute_multiturn_lcp_fork(self, prompt, *, max_new_tokens=32, record_post_turn_override=-1):
        return self._call(
            "execute_multiturn_lcp_fork",
            {
                "prompt": prompt,
                "max_new_tokens": max_new_tokens,
                "record_post_turn_override": record_post_turn_override,
            },
        )

    def bind_synthetic_hybrid_session(
        self, *, weight_seed=42, model_arch_tag="qwen3_5_hybrid_p5_test", max_seq_tokens=64, attach_byte_tokenizer=False,
    ):
        return self._call(
            "bind_synthetic_hybrid_session",
            {
                "weight_seed": weight_seed, "model_arch_tag": model_arch_tag,
                "max_seq_tokens": max_seq_tokens, "attach_byte_tokenizer": attach_byte_tokenizer,
            },
        )

    def generate_direct_tokens(self, prompt_token_ids, *, max_new_tokens=4, include_activations=True):
        return self._call(
            "generate_direct_tokens",
            {
                "prompt_token_ids": prompt_token_ids,
                "max_new_tokens": max_new_tokens,
                "include_activations": include_activations,
            },
        )

    def inspect_sources(self):
        return self._call("inspect_sources", {})

    def query_window(self, *, window_start="", window_end="NOW", known_at="NOW",
                     route_mode=1, source_filter="", topic_prefix="", max_records=32):
        return self._call("query_window", dict(
            window_start=window_start, window_end=window_end, known_at=known_at,
            route_mode=route_mode, source_filter=source_filter,
            topic_prefix=topic_prefix, max_records=max_records))

    def answer_window(self, question, *, window_start="", window_end="NOW", known_at="NOW",
                      route_mode=1, source_filter="", topic_prefix="", max_records=32,
                      max_new_tokens=128, allow_memo_reuse=1, cancel=None, on_token=None):
        return self._call("answer_window", dict(
            question=question, window_start=window_start, window_end=window_end, known_at=known_at,
            route_mode=route_mode, source_filter=source_filter, topic_prefix=topic_prefix,
            max_records=max_records, max_new_tokens=max_new_tokens, allow_memo_reuse=allow_memo_reuse),
            cancel=cancel, on_token=on_token)

    def answer_direct(self, question, *, max_new_tokens=128, cancel=None, on_token=None):
        return self._call("answer_direct", dict(question=question, max_new_tokens=max_new_tokens),
                          cancel=cancel, on_token=on_token)

    def build_auto_tool_planner_prompt(self, question, *, now_utc_iso="", now_local_str="",
                                       session_history=None, available_sources=None):
        payload = dict(question=question, now_utc_iso=now_utc_iso, now_local_str=now_local_str)
        if session_history is not None:
            payload["session_history"] = list(session_history)
        if available_sources is not None:
            payload["available_sources"] = list(available_sources)
        return self._call("build_auto_tool_planner_prompt", payload)["prompt"]

    def parse_memory_tool_call(self, raw_model_text, *, now_utc_iso=""):
        res = self._call("parse_memory_tool_call", dict(raw_model_text=str(raw_model_text or ""), now_utc_iso=now_utc_iso))
        return res["tool_call"] if res.get("matched") else None

    def answer_auto_tool(self, question, *, now_utc_iso="", now_local_str="", session_history=None,
                         route_mode=1, max_new_tokens=512, allow_memo_reuse=1, cancel=None, on_token=None):
        payload = dict(question=question, now_utc_iso=now_utc_iso, now_local_str=now_local_str,
                       route_mode=route_mode, max_new_tokens=max_new_tokens, allow_memo_reuse=allow_memo_reuse)
        if session_history is not None:
            payload["session_history"] = list(session_history)
        return self._call("answer_auto_tool", payload, cancel=cancel, on_token=on_token)

    def detect_degeneration(self, question, answer, *, finish_reason="eos"):
        return self._call("detect_degeneration", dict(question=question, answer=answer, finish_reason=finish_reason))

    def compile_tool_signature(self, tool_spec):
        if isinstance(tool_spec, dict):
            return self._call("compile_tool_signature", dict(tool_spec=tool_spec))
        return self._call("compile_tool_signature", dict(tool_spec_json=str(tool_spec)))

    def learn_episodic_packet(self, *, source, timestamp, text, topic="", max_chunk_bytes=320,
                              n_tok=4, source_kind=None):
        payload = dict(
            source=source, timestamp=timestamp, topic=topic, text=text,
            max_chunk_bytes=max_chunk_bytes, n_tok=n_tok)
        if source_kind is not None:
            payload["source_kind"] = source_kind
        return self._call("learn_episodic_packet", payload)

    def answer(self, question, *, max_new_tokens=128, prior_tool_call="", tool_observation="",
               cancel=None, on_token=None, **routing):
        payload = dict(question=question, max_new_tokens=max_new_tokens, **routing)
        if prior_tool_call:
            payload["prior_tool_call"] = prior_tool_call
        if tool_observation:
            payload["tool_observation"] = tool_observation
        return self._call("answer", payload, cancel=cancel, on_token=on_token)

    @staticmethod
    def _chat_request(messages, tools, body):
        if "max_new_tokens" in body:
            raise ValueError("Chat requests use max_tokens")
        body = dict(body, messages=messages)
        count, temperature, top_p, top_k, seed, penalty = options(body)
        return dict(body, messages=validate_messages(body, allow_tools=True), tools=schemas(list(tools)),
                    max_new_tokens=count, temperature=temperature, top_p=top_p, top_k=top_k,
                    seed=seed, presence_penalty=penalty, enable_thinking=False)

    def chat(self, messages, *, tools=(), cancel=None, on_token=None, **body):
        return self._call("chat", self._chat_request(messages, tools, body), cancel=cancel, on_token=on_token)

    def _stream(self, operation, request, capacity):
        self._check_callback(operation)
        with self._lifetime:
            if not self.handle or self._closing:
                raise NativeError(operation, -2, "Runtime is closed")
            if len(self._streams) >= self._max_pending_streams:
                raise NativeError(operation, -16, "Pending stream budget exhausted")
            stream = Stream(self, operation, request, capacity)
            self._streams.add(stream)
            stream._thread.start()
            return stream

    def stream_answer(self, question, *, max_new_tokens=128, queue_capacity=8, **routing):
        return self._stream("answer", dict(question=question, max_new_tokens=max_new_tokens, **routing), queue_capacity)

    def stream_answer_direct(self, question, *, max_new_tokens=128, queue_capacity=8):
        return self._stream("answer_direct", dict(question=question, max_new_tokens=max_new_tokens), queue_capacity)

    def stream_chat(self, messages, *, tools=(), queue_capacity=8, **body):
        return self._stream("chat", self._chat_request(messages, tools, body), queue_capacity)

    def close(self):
        self._check_callback("close")
        with self._lifetime:
            if not self.handle:
                return
            self._closing = True
            streams = tuple(self._streams)
            if self._active is not None:
                self.lib.v9_python_cancel(self.handle)
        for stream in streams:
            stream.close()
        # Direct calls and cancellation observers also finish before destroy.
        with self._operation, self._lifetime:
            if self.handle:
                self.lib.v9_python_destroy(self.handle)
                self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()


class Stream:
    """Use as a context manager so a consumer disconnect cancels and joins work."""
    def __init__(self, runtime, operation, request, capacity):
        if type(capacity) is not int or not 1 <= capacity <= 256:
            raise ValueError("queue_capacity must be 1..256")
        self.runtime = runtime
        self._queue = queue.Queue(maxsize=capacity)
        self._cancel, self._done = threading.Event(), threading.Event()
        self._closed = False
        self._result, self._error = None, None
        self.peak_queue_items = 0

        def emit(step, token, text):
            while not self._cancel.is_set():
                try:
                    self._queue.put(dict(type="token", step=step, token_id=token, text=text), timeout=.02)
                    self.peak_queue_items = max(self.peak_queue_items, self._queue.qsize())
                    return 0
                except queue.Full:
                    continue
            return 1

        def run():
            try:
                self._result = runtime._call(operation, request, cancel=self._cancel, on_token=emit, identity=self)
            except BaseException as exc:
                self._error = exc
            finally:
                # Completion does not need a free queue slot.
                self._done.set()
                with runtime._lifetime:
                    runtime._streams.discard(self)

        self._thread = threading.Thread(target=run, name="v9-stream")

    def __iter__(self):
        return self

    def __next__(self):
        while not self._closed:
            try:
                return self._queue.get(timeout=.02)
            except queue.Empty:
                if self._done.is_set():
                    if self._error:
                        raise self._error
                    raise StopIteration
        raise StopIteration

    @property
    def result(self):
        if not self._done.is_set():
            raise RuntimeError("Stream is still running")
        if self._error:
            raise self._error
        return self._result

    def close(self):
        self.runtime._check_callback("close stream")
        self._closed = True
        self._cancel.set()
        self.runtime._request_cancel(self)
        self._thread.join()

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()


_NATIVE_HELPERS_CACHE = {}


def _load_native_helpers_lib(library_path=None):
    import os
    cand = ""
    for candidate in (
        library_path,
        os.environ.get("V9_TEST_LIBRARY", ""),
        os.environ.get("V9_PYTHON_LIBRARY", ""),
        os.environ.get("DEMO_ONE_V9_LIBRARY", ""),
    ):
        s = str(candidate or "").strip()
        if s and Path(s).is_file():
            cand = s
            break
    if cand:
        key = str(Path(cand).resolve())
    else:
        key = None
        for p in (
            Path(__file__).resolve().parents[1] / "build" / "libv9_python.dylib",
            Path(__file__).resolve().parents[1] / "build" / "libv9_python.so",
        ):
            if p.is_file():
                key = str(p.resolve())
                break
    if not key:
        raise FileNotFoundError("libv9_python shared library not found; pass library_path or set V9_TEST_LIBRARY")
    lib = _NATIVE_HELPERS_CACHE.get(key)
    if lib is None:
        lib = c.CDLL(key)
        lib.v9_runtime_build_auto_tool_planner_prompt.argtypes = [
            c.c_void_p, c.c_char_p, c.c_char_p, c.c_char_p, c.c_char_p, c.c_char_p, c.c_char_p, c.c_size_t
        ]
        lib.v9_runtime_build_auto_tool_planner_prompt.restype = c.c_int32
        lib.v9_runtime_parse_memory_tool_call_json.argtypes = [
            c.c_char_p, c.c_char_p, c.c_char_p, c.c_size_t
        ]
        lib.v9_runtime_parse_memory_tool_call_json.restype = c.c_int32
        lib.v9_runtime_compile_tool_signature_json.argtypes = [
            c.c_char_p, c.c_char_p, c.c_size_t, c.c_char_p, c.c_size_t
        ]
        lib.v9_runtime_compile_tool_signature_json.restype = c.c_int32
        lib.edge_infer_gdn_adapter_load.argtypes = [c.c_char_p, c.POINTER(c.c_void_p)]
        lib.edge_infer_gdn_adapter_load.restype = c.c_int32
        lib.edge_infer_gdn_adapter_destroy.argtypes = [c.c_void_p]
        lib.edge_infer_gdn_adapter_destroy.restype = None
        lib.edge_infer_gdn_adapter_get_info.argtypes = [c.c_void_p, c.c_void_p]
        lib.edge_infer_gdn_adapter_get_info.restype = c.c_int32
        lib.edge_infer_project_gdn_synaptic_delta.argtypes = [
            c.c_void_p, c.c_int32, c.POINTER(c.c_float), c.c_int32, c.c_float, c.POINTER(c.c_float), c.c_int32
        ]
        lib.edge_infer_project_gdn_synaptic_delta.restype = c.c_int32
        lib.edge_infer_gdn_recurrence_step_f32.argtypes = [
            c.POINTER(c.c_float), c.POINTER(c.c_float), c.POINTER(c.c_float), c.POINTER(c.c_float),
            c.POINTER(c.c_float), c.POINTER(c.c_float),
            c.c_int32, c.c_int32, c.c_int32, c.c_int32, c.POINTER(c.c_float)
        ]
        lib.edge_infer_gdn_recurrence_step_f32.restype = c.c_int32
        lib.edge_infer_fa_adapter_load.argtypes = [c.c_char_p, c.POINTER(c.c_void_p)]
        lib.edge_infer_fa_adapter_load.restype = c.c_int32
        lib.edge_infer_fa_adapter_destroy.argtypes = [c.c_void_p]
        lib.edge_infer_fa_adapter_destroy.restype = None
        lib.edge_infer_fa_adapter_get_info.argtypes = [c.c_void_p, c.c_void_p]
        lib.edge_infer_fa_adapter_get_info.restype = c.c_int32
        lib.edge_infer_fa_sdpa_with_landmarks_f32.argtypes = [
            c.POINTER(c.c_float), c.POINTER(c.c_float), c.POINTER(c.c_float), c.c_int32,
            c.POINTER(c.c_float), c.POINTER(c.c_float), c.c_int32,
            c.POINTER(c.c_float), c.POINTER(c.c_float), c.POINTER(c.c_float),
            c.c_int32, c.c_int32, c.c_int32, c.POINTER(c.c_float)
        ]
        lib.edge_infer_fa_sdpa_with_landmarks_f32.restype = c.c_int32
        _NATIVE_HELPERS_CACHE[key] = lib
    return lib


def build_auto_tool_planner_prompt_native(
    question,
    now_utc_iso,
    now_local_str,
    *,
    session_history=None,
    available_sources=None,
    library_path=None,
):
    lib = _load_native_helpers_lib(library_path)
    hist_b = json.dumps(list(session_history), ensure_ascii=False).encode("utf-8") if session_history else None
    src_b = json.dumps(list(available_sources), ensure_ascii=False).encode("utf-8") if available_sources is not None else None
    buf = c.create_string_buffer(65536)
    rc = lib.v9_runtime_build_auto_tool_planner_prompt(
        None,
        str(question or "").encode("utf-8"),
        str(now_utc_iso or "").encode("utf-8"),
        str(now_local_str or "").encode("utf-8"),
        hist_b,
        src_b,
        buf,
        len(buf),
    )
    if rc != 0:
        raise NativeError("build_auto_tool_planner_prompt", rc, "native planner prompt build failed")
    return buf.value.decode("utf-8")


def parse_memory_tool_call_native(raw_model_text, *, now_utc_iso="", library_path=None):
    lib = _load_native_helpers_lib(library_path)
    buf = c.create_string_buffer(8192)
    rc = lib.v9_runtime_parse_memory_tool_call_json(
        str(raw_model_text or "").encode("utf-8"),
        str(now_utc_iso or "").encode("utf-8") if now_utc_iso else None,
        buf,
        len(buf),
    )
    if rc < 0:
        raise NativeError("parse_memory_tool_call", rc, "native tool call parser failed")
    if rc == 0 or not buf.value:
        return None
    return json.loads(buf.value.decode("utf-8"))


def compile_tool_signature_native(tool_spec, *, library_path=None):
    lib = _load_native_helpers_lib(library_path)
    spec_str = json.dumps(tool_spec, ensure_ascii=False) if isinstance(tool_spec, dict) else str(tool_spec)
    top_buf = c.create_string_buffer(512)
    txt_buf = c.create_string_buffer(131073)
    rc = lib.v9_runtime_compile_tool_signature_json(
        spec_str.encode("utf-8"),
        top_buf,
        len(top_buf),
        txt_buf,
        len(txt_buf),
    )
    if rc != 0:
        raise NativeError("compile_tool_signature", rc, "native tool signature compiler rejected spec")
    return {"topic": top_buf.value.decode("utf-8"), "text": txt_buf.value.decode("utf-8")}


class _EdgeGdnSynapticAdapterInfoC(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("format_version", c.c_uint32),
        ("d_model_v9", c.c_int32),
        ("num_layers", c.c_int32),
        ("num_v_heads", c.c_int32),
        ("head_v_dim", c.c_int32),
        ("head_k_dim", c.c_int32),
        ("gdn_layer_mask", c.c_uint64),
        ("fitted_head_count", c.c_int32),
        ("reserved0", c.c_int32),
        ("model_arch_tag", c.c_char * 64),
    ]


def project_gdn_synaptic_delta(
    adapter_path,
    layer_idx,
    blended_4xdxd,
    d_model_v9,
    *,
    global_scale=1.0,
    library_path=None,
):
    lib = _load_native_helpers_lib(library_path)
    ad_ptr = c.c_void_p()
    rc = lib.edge_infer_gdn_adapter_load(str(adapter_path).encode("utf-8"), c.byref(ad_ptr))
    if rc != 0:
        raise NativeError("edge_infer_gdn_adapter_load", rc, "failed to load V9GA synaptic adapter")
    try:
        info = _EdgeGdnSynapticAdapterInfoC()
        info.struct_size = c.sizeof(_EdgeGdnSynapticAdapterInfoC)
        rc = lib.edge_infer_gdn_adapter_get_info(ad_ptr, c.byref(info))
        if rc != 0:
            raise NativeError("edge_infer_gdn_adapter_get_info", rc, "failed to read V9GA adapter info")
        expected_in = 4 * int(d_model_v9) * int(d_model_v9)
        if len(blended_4xdxd) != expected_in:
            raise NativeError("project_gdn_synaptic_delta", -22, "blended_4xdxd length mismatch")
        in_arr = (c.c_float * expected_in)(*blended_4xdxd)
        out_len = int(info.num_v_heads) * int(info.head_v_dim) * int(info.head_k_dim)
        out_arr = (c.c_float * out_len)()
        rc = lib.edge_infer_project_gdn_synaptic_delta(
            ad_ptr,
            int(layer_idx),
            in_arr,
            int(d_model_v9),
            float(global_scale),
            out_arr,
            out_len,
        )
        if rc != 0:
            raise NativeError("project_gdn_synaptic_delta", rc, "native synaptic delta projection failed")
        return list(out_arr)
    finally:
        if ad_ptr.value:
            lib.edge_infer_gdn_adapter_destroy(ad_ptr)


def gdn_recurrence_step_native(
    s_layer,
    q_raw,
    k_raw,
    v_raw,
    g_gates,
    beta_gates,
    *,
    num_v_heads,
    head_v_dim,
    num_k_heads,
    head_k_dim,
    library_path=None,
):
    lib = _load_native_helpers_lib(library_path)
    s_len = int(num_v_heads) * int(head_v_dim) * int(head_k_dim)
    k_len = int(num_k_heads) * int(head_k_dim)
    v_len = int(num_v_heads) * int(head_v_dim)
    if (
        len(s_layer) != s_len
        or len(q_raw) != k_len
        or len(k_raw) != k_len
        or len(v_raw) != v_len
        or len(g_gates) != int(num_v_heads)
        or len(beta_gates) != int(num_v_heads)
    ):
        raise NativeError("gdn_recurrence_step_native", -22, "GDN recurrence buffer dimension mismatch")
    s_arr = (c.c_float * s_len)(*s_layer)
    q_arr = (c.c_float * k_len)(*q_raw)
    k_arr = (c.c_float * k_len)(*k_raw)
    v_arr = (c.c_float * v_len)(*v_raw)
    g_arr = (c.c_float * int(num_v_heads))(*g_gates)
    b_arr = (c.c_float * int(num_v_heads))(*beta_gates)
    y_arr = (c.c_float * v_len)()
    rc = lib.edge_infer_gdn_recurrence_step_f32(
        s_arr,
        q_arr,
        k_arr,
        v_arr,
        g_arr,
        b_arr,
        int(num_v_heads),
        int(head_v_dim),
        int(num_k_heads),
        int(head_k_dim),
        y_arr,
    )
    if rc != 0:
        raise NativeError("gdn_recurrence_step_native", rc, "native GDN recurrence step failed")
    return {"y_out": list(y_arr), "s_next": list(s_arr)}


def fa_sdpa_with_landmarks_native(
    q_hqd,
    *,
    seq_k=None,
    seq_v=None,
    seq_len=0,
    syn_k=None,
    syn_v=None,
    landmark_count=0,
    gate_z=None,
    afilm_gamma=None,
    afilm_beta=None,
    num_attn_heads,
    num_kv_heads,
    attn_head_dim,
    library_path=None,
):
    lib = _load_native_helpers_lib(library_path)
    q_len = int(num_attn_heads) * int(attn_head_dim)
    kv_stride = int(num_kv_heads) * int(attn_head_dim)
    if len(q_hqd) != q_len:
        raise NativeError("fa_sdpa_with_landmarks_native", -22, "q_hqd length mismatch")
    q_arr = (c.c_float * q_len)(*q_hqd)
    sk_arr = None
    sv_arr = None
    if int(seq_len) > 0:
        exp_seq = int(seq_len) * kv_stride
        if seq_k is None or seq_v is None or len(seq_k) != exp_seq or len(seq_v) != exp_seq:
            raise NativeError("fa_sdpa_with_landmarks_native", -22, "seq_k/seq_v length mismatch")
        sk_arr = (c.c_float * exp_seq)(*seq_k)
        sv_arr = (c.c_float * exp_seq)(*seq_v)
    mk_arr = None
    mv_arr = None
    if int(landmark_count) > 0:
        exp_lm = int(landmark_count) * kv_stride
        if syn_k is None or syn_v is None or len(syn_k) != exp_lm or len(syn_v) != exp_lm:
            raise NativeError("fa_sdpa_with_landmarks_native", -22, "syn_k/syn_v length mismatch")
        mk_arr = (c.c_float * exp_lm)(*syn_k)
        mv_arr = (c.c_float * exp_lm)(*syn_v)
    gz_arr = (c.c_float * q_len)(*gate_z) if gate_z is not None else None
    gm_arr = (c.c_float * q_len)(*afilm_gamma) if afilm_gamma is not None else None
    bm_arr = (c.c_float * q_len)(*afilm_beta) if afilm_beta is not None else None
    out_arr = (c.c_float * q_len)()
    rc = lib.edge_infer_fa_sdpa_with_landmarks_f32(
        q_arr,
        sk_arr,
        sv_arr,
        int(seq_len),
        mk_arr,
        mv_arr,
        int(landmark_count),
        gz_arr,
        gm_arr,
        bm_arr,
        int(num_attn_heads),
        int(num_kv_heads),
        int(attn_head_dim),
        out_arr,
    )
    if rc != 0:
        raise NativeError("fa_sdpa_with_landmarks_native", rc, "native FA landmark SDPA failed")
    return list(out_arr)


V9RuntimeClient = Runtime
