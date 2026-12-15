# Copyright (c) 2026 AtomGradient
"""Generic service adapter; tool selection is produced by the native model."""
from .tool_schema import schemas, protocol_events
from .wire import Output


class ChatConsumer:
    def __init__(self, runtime, tools=()):
        self.runtime = runtime
        self.tools = schemas(list(tools))

    def learn_tools(self, tools, *, timestamp=None, state_directory, generation, prune_missing=True):
        tools = schemas(list(tools))
        events = protocol_events(tools)
        sync = self.runtime.sync_tools(events, timestamp=timestamp, prune_missing=prune_missing)
        persisted = self.runtime.save(state_directory, generation=generation)
        self.tools = tools
        return {"learned_events": sync["added"] + sync["updated"],
                "added": sync["added"], "updated": sync["updated"],
                "unchanged": sync["unchanged"], "removed": sync["removed"],
                "active_tools": sync["active_tools"],
                "legacy_tool_slots": sync.get("legacy_tool_slots", 0),
                "persisted": persisted}

    def generate(self, messages, emit, *, queue_capacity=8, **body):
        """emit may raise on disconnect; the context cancels and joins generation."""
        wire = Output(self.tools, body.get("tool_choice", "auto") != "none")
        if "route_mode" not in body and body.get("tool_context") == "memory":
            body["route_mode"] = 2
        pieces = []
        with self.runtime.stream_chat(messages, tools=self.tools, queue_capacity=queue_capacity, **body) as stream:
            for token in stream:
                pieces.append(token["text"])
                delta = wire.feed("".join(pieces))
                if delta:
                    emit({"type": "text", "text": delta})
            result = stream.result
        message = wire.finish()
        if message.get("tool_calls") and result["finish_reason"] != "eos":
            raise ValueError("Incomplete native tool generation")
        final = {"type": "complete", "message": message, "native": result}
        emit(final)
        return final


def consume_with_infer(
    learn_session,
    infer_session,
    question: str,
    *,
    v9rk_path=None,
    max_new_tokens: int = 512,
    route_mode: int = 1,
    valid_at: str = "NOW",
    known_at: str = "NOW",
    max_slots: int = 4,
    neighbor_hops: int = 1,
    capsule_format: int = 3,
    target_layer: int = -1,
    on_token=None,
):
    """Coupled `Learn x Infer` consumption helper enforcing dual-hidden tap + `capsule_format = 3`.

    Supports both ``LearnSession.consume_with_infer(...)`` and standalone
    ``ChronosMemory`` + ``LLMSession`` (via ``ChronosBrain``) with genuine
    ``chronos_infer_session_capture_dual_hidden_f32`` and native model-family
    template dispatch via ``chronos_infer_session_answer_with_capsule``.
    """
    if hasattr(learn_session, "consume_with_infer"):
        return learn_session.consume_with_infer(
            infer_session,
            question,
            v9rk_path=v9rk_path,
            max_new_tokens=max_new_tokens,
            route_mode=route_mode,
            valid_at=valid_at,
            known_at=known_at,
            max_slots=max_slots,
            neighbor_hops=neighbor_hops,
            capsule_format=capsule_format,
            target_layer=target_layer,
            on_token=on_token,
        )
    from .infer import ChronosBrain

    if v9rk_path is not None:
        if hasattr(infer_session, "attach_v9rk") and not infer_session.info().get("has_v9rk_bridge"):
            infer_session.attach_v9rk(v9rk_path)
        if hasattr(learn_session, "load_v9rk"):
            learn_session.load_v9rk(v9rk_path)
    if hasattr(learn_session, "set_capsule_format"):
        learn_session.set_capsule_format(int(capsule_format))
    brain = ChronosBrain(
        memory=learn_session,
        infer=infer_session,
        owns_memory=False,
        owns_infer=False,
        use_dual_hidden=True,
        target_layer=target_layer,
    )
    return brain.ask(
        question,
        max_new_tokens=max_new_tokens,
        route_mode=route_mode,
        max_slots=max_slots,
        neighbor_hops=neighbor_hops,
        valid_at=None if (not valid_at or valid_at == "NOW") else valid_at,
        known_at=None if (not known_at or known_at == "NOW") else known_at,
        on_token=on_token,
    )
