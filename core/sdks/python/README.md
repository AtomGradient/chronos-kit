# Chronos Dual SDK (`chronos-learn` + `chronos-infer`) & V9 Native Python Consumer

This directory contains the standalone dual Python wheels (`chronos-learn` wrapping
the 42-symbol `libchronos_learn` C ABI and `chronos-infer` wrapping `libchronos_infer`)
as well as the `v9_runtime` native runtime consumer (`v9_python_bridge`). It contains
**no Python model execution or prototype algorithm code** and is physically isolated
from `core/python` (no imports, symlinks, or copied files from `core/python`).

## Zero-Config Sovereign Memory & Unified `ChronosBrain` Quickstart

Persistent `H/C` cognition is always AEAD-encrypted on disk while requiring **zero key
parameters** in daily development (`vault.json` + local keystore / `CHRONOS_MASTER_KEY`):

```python
from chronos_learn import ChronosMemory
from chronos_infer import ChronosBrain

# 1) Standalone continual-learning memory (~1.5 MiB wheel, zero inference dependency)
with ChronosMemory(state_dir="./mem") as mem:
    mem.remember("Lab-7 cryogenic freezer setpoint is -80C.", topic="lab7_freezer")
    mem.save()
    ans = mem.ask("What is the Lab-7 freezer setpoint?")

# 2) Unified Learn x Infer facade (live [T x H] dual-hidden tap + anti-bleed format=3)
with ChronosBrain.open(
    "./Qwen3.5-Chronos-0.8B-4bit",
    v9rk_path="./chronos_coupling.v9rk",
    state_dir="./mem",
) as brain:
    reply = brain.ask("What is the Lab-7 freezer setpoint?")
    print(reply.answer)

# 3) Zero-raw-key cross-machine / cross-device migration (passphrase or X25519 device key)
peer_pk = ChronosMemory.device_public_key()  # destination device -> "chrpk1_..."
with ChronosMemory(state_dir="./mem") as src:
    src.export_bundle("./backup.chronos-bundle", passphrase="correct-horse-battery-staple")
    src.export_bundle("./peer.chronos-bundle", peer_pubkey=peer_pk)

ChronosMemory.import_bundle("./backup.chronos-bundle", "./restored_mem", passphrase="correct-horse-battery-staple")
ChronosMemory.import_bundle("./peer.chronos-bundle", "./peer_mem")
```

## Chronos Infer SDK (Phase 1 Lockless Quickstart)

Phase 1 runs in lockless compatibility mode (`V9_COLOCK_ENFORCE_COMPAT=0`) using
standard unpermuted quantized weights + the precompiled `3.5 MB .v9rk` coordinate
bridge (`AtomGradient/Qwen3.5-Chronos-0.8B-4bit`, cataloged in
`docs/releases/v9_phase1_lockless_models.v1.json`).

```python
from v9_runtime import InferSession, SamplingParams, resolve_model_source

# Resolve local staging (.local/staging/models/), loopback URL, or HF/ModelScope mirror
source = resolve_model_source("Qwen3.5-Chronos-0.8B-4bit")

with InferSession.open(
    model_path=source["target"],
    v9rk_path=source["v9rk_target"] if source.get("v9rk_exists") else None,
    prefer_metal=True,  # Apple Metal on macOS; falls back to CPU SIMD when unavailable
    sampling=SamplingParams(temperature=0.0, top_p=1.0, seed=42),
) as session:
    result = session.generate("Explain on-device continual learning.", max_new_tokens=64)
    print(result.text)
    print(f"TTFT={result.ttft_ms:.1f}ms  speed={result.tokens_per_second:.1f} tok/s")

    # Streaming token iterator (context manager cancels and joins worker on close)
    with session.stream("List three edge devices.", max_new_tokens=32) as stream:
        for chunk in stream:
            print(chunk["text"], end="", flush=True)
```

Environment overrides for offline / staging verification:

- `CHRONOS_INFER_PYTHON_LIBRARY` / `V9_PYTHON_LIBRARY`: path to built `libv9_python.{dylib,so,dll}`
- `CHRONOS_LOCAL_MODEL_STAGING_DIR`: local model directory (convention `.local/staging/models`)
- `CHRONOS_MODEL_BASE_URL`: `https://...` or loopback `http://127.0.0.1:<port>/models`
- `CHRONOS_MODEL_MIRROR`: `huggingface` (default) or `modelscope`

## Chronos Learn SDK (Standalone CPU Learning, Introspection/Replay/Self-Ref & ZK Relay)

`LearnSession` (`ChronosLearnSession`) is a thin FFI entrypoint for standalone
continual learning (zero foundation model required in `backend="learning"`),
versioned `H/C` persistence (`V9HX <= 16 MiB` ceiling with explicit
`schema_version` and read-only compatibility for legacy `3.10 MiB` v1 bundles),
autonomous and explicit introspection / replay / self-reference (`自省/回放/自指`),
`.v9rk` + `InferSession` coupled consumption, and zero-knowledge ciphertext
`H/C` cross-device relay envelopes.

Verified v1.0 continual-learning capabilities covered by this SDK:
- **Lexical memory routing**, **slot lifecycle & supersession**, and **bi-temporal** (`valid_at` / `known_at`) retrieval windows;
- **Zero-trust source isolation** (`0.00%` cross-source leak across untrusted/pending sources);
- **Cross-device encrypted `H/C` roaming** via 2FA ciphertext relay envelopes.
- Pure zero-lexical semantic generalization is **not** claimed for v1.0 (`.v9fa` / `.v9ga` remain internal default-OFF research switches).

Developer-facing tier presets (`LEARN_TIER_PROFILES`, backfilled from Stage A `ROI #1.1` verdict `A-Pro-Slots`) are strictly decoupled from the binary `V9HX` / `V9CX` Schema (zero tier enums in binary headers):

| Tier | `d_model` | `max_hot_slots` | `cold_budget` (records / bytes) | Binary Schema Coupled |
| :--- | :---: | :---: | :--- | :---: |
| `Standard` (default) | `256` | `32` | `4096` entries / `16 MiB` (`16,777,216 B`) | `False` |
| `Pro` | `256` | `64` | `16384` entries / `64 MiB` (`67,108,864 B`) | `False` |
| `Max` | `256` | `128` | `32768` entries / `128 MiB` (`134,217,728 B`) | `False` |

Light profiles with `< 32` hot slots (e.g. `max_hot_slots=16`) are preserved across
`load()` by calling native `set_hot_capacity` prior to opening/loading persisted `H/C`.

```python
from v9_runtime import (
    InferSession,
    LEARN_TIER_PROFILES,
    LearnSession,
    get_learn_tier_profile,
)

profile = get_learn_tier_profile("Standard")  # A-Pro-Slots config preset (zero binary tier enums)

with LearnSession.open(tier=profile.tier, state_dir="./state_hc") as learn:
    # Filtered ingest & versioned H/C persistence (<= 16 MiB V9HX bound)
    learn.ingest(
        source="owner",
        observed_at_utc="2026-12-07T08:00:00Z",
        topic="desk",
        text="Backup key is stored in the top-left drawer.",
    )
    learn.assert_self_invariant("device_role:desk_agent", holder="self")
    learn.configure_autonomous_replay(enabled=True, cooldown_steps=4, max_cold_scan=32)

    report = learn.introspect(self_holder="self")
    replay = learn.consolidate(now_utc_iso="2026-12-07T09:00:00Z", phase_level=1)
    saved = learn.save()  # verifies 0 < hot_bytes <= 16 MiB

    # Zero-knowledge ciphertext H/C relay envelope (zero plaintext or secrets)
    relay = learn.export_zk_relay_envelope(space_id="spc_demo", device_id="dev_a")

    # Coupled consumption with InferSession + optional .v9rk coordinate bridge
    # coupled = learn.consume_with_infer(infer_session, "Where is the backup key?", v9rk_path=...)
```

Environment overrides for `Chronos Learn SDK`:

- `CHRONOS_LEARN_PYTHON_LIBRARY` / `V9_PYTHON_LIBRARY`: path to built `libv9_python.{dylib,so,dll}`

## V9 Native Runtime & Continual-Learning Consumer

Lower-level `Runtime` and `ChatConsumer` call `V9NativeRuntime` for explicit
learning, protected H/C persistence, ReadPlan routing, and model execution.
`protocol.py`, `tool_schema.py` and `wire.py` validate/encode the declared protocol
and parse generated calls; the model chooses the tool. Tool execution belongs to
the application. `ChatConsumer.learn_tools()` is an explicit learning operation;
generation never calls it.

Build the shared library with an isolated build directory:

```sh
cmake -S core/sdks/python -B "$V9_PYTHON_BUILD" -DV9_SANITIZE=OFF
cmake --build "$V9_PYTHON_BUILD" --parallel 2
```

OpenVINO is optional (`-DV9_ENABLE_OPENVINO=ON`, SDK via `OpenVINO_DIR`). The
`learning` backend needs neither a model nor an accelerator. `native` uses the
existing CPU/native inference session. `openvino` uses the managed Graph session
and adds the B2 text chat profile. Requesting OpenVINO from a build without it
returns `-95`. Model paths, credentials, SDK paths and the Python interpreter are
supplied by owner configuration; the build does not install anything.
For an existing Linux OpenVINO toolchain without CMake, a standalone build script
can pass `V9E_SHARED_LIBRARY=1` and `V9E_AUDIT_SOURCE` pointing to
`v9_python_bridge.cpp` to produce a shared library.

Use the owner-approved canonical Python environment and add `core/sdks/python`
to `PYTHONPATH`. The library validates the entire existing
`contracts/version_contract.v1.json` before creating a runtime. `version_contract=` can
point at the exact manifest shipped with a consumer; mismatches are rejected.
The package-internal bridge does not change the cross-repository v1 contract.

```python
from v9_runtime import Runtime

# Low-level JSON bridge config for V9NativeRuntime (`backend`, `d_raw`, and
# for native inference, `model_path`; OpenVINO additionally needs `model_dir`,
# `device`, `tokenizer_extension` and `cache_dir`; high-level `ChronosMemory`
# and `LearnSession` manage vault keys automatically without explicit key fields).
with Runtime(config, library=library_path) as runtime:
    runtime.open_or_recover_state_dir(state_directory)
    runtime.transact_learn_event(
        state_directory, source="user", timestamp="2026-01-01T00:00:00Z",
        topic="commute", text="Synthetic event supplied by the host.")

with Runtime(config, library=library_path) as restored:
    restored.open_or_recover_state_dir(state_directory)
    with restored.stream_answer(question, max_new_tokens=32, queue_capacity=2) as stream:
        for event in stream:
            consume(event["text"])
        result = stream.result
```

Lifecycle operations call the existing native C API through the JSON bridge.
`lifecycle_status()` and transaction results preserve the native field names and
integer enums. Python does not cache generation IDs, decide migration/no-op,
restore snapshots, or maintain its own failure flag.

- `open_or_recover_state_dir(directory, allow_rollback=False)` opens or bootstraps
  through native validation. A damaged current manifest requiring rollback raises
  `NativeError(-412)` until the caller explicitly requests `allow_rollback=True`.
  `inspect_state_dir()` returns native manifest metadata without opening H/C.
- `transact_learn_event()` and `transact_reinterpret_clue()` commit the next
  generation atomically. Failed persistence restores the native snapshot and
  fences subsequent operations with `-410` until native recovery succeeds.
- `reconcile_tool_catalog(events, directory=...)` migrates and commits tool
  material and its receipt in one native transaction. `events` use the existing
  `{topic, text}` protocol; `protocol_events()` can encode declared tool schemas.
  Omitting `directory` explicitly requests in-memory reconciliation only.
  Changed material for the same catalog requires `allow_material_migration=True`.
- `compute_tool_catalog_digests(events)` delegates sorted digest computation to
  native code. Optional `catalog_sha256` / `material_sha256` parameters preserve
  existing caller receipt encodings. `adopt_external_tool_receipt()` imports a
  validated legacy receipt against its exact `expected_generation_id`; the
  application owns legacy sidecar decoding and source authentication.
- `mark_lifecycle_needs_reload()` delegates an explicit external failure fence
  to native code. `fault_mode=1..4` on transactions is the existing native fault
  injection contract for verification; normal callers use the default `0`.

Existing `learn_event`, `reinterpret`, `sync_tools`, `save(generation=...)`,
`load`, and `ChatConsumer.learn_tools` retain their compatibility behavior.
New durable consumers should use the atomic lifecycle methods above. These
bindings do not by themselves migrate a product service or authorize rollback,
material changes, or deployment.

The native bridge can be checked under ASan+UBSan without loading a sanitizer
late into a Python process:

```sh
cmake --build "$V9_PYTHON_BUILD" --target v9_python_lifecycle_audit --parallel 2
"$V9_PYTHON_BUILD/v9_python_lifecycle_audit" contracts/version_contract.v1.json "$EMPTY_AUDIT_DIRECTORY"
```

Run `core/tests/test_t01_python_lifecycle.py` with the canonical Python interpreter
and `V9_TEST_LIBRARY` pointing to the built bridge. `V9_TEST_MODEL` enables the
real model recovery check; `V9_TEST_LEGACY_ROOT` enables migration checks against
synthetic `legacy-1024` / `legacy-4096` directories generated by a real old native
producer (record that producer's fixed SHA). Missing model or old fixtures are
reported as skipped; they are not evidence of those capabilities. On hosts
whose Python launcher cannot preload ASan, use a separate ordinary bridge build
for Python tests and the sanitized native audit above for the same bridge code.

`chat()`/`stream_chat()` use `max_tokens`, messages, declared tools and B2 sampling
options. `answer()`/`stream_answer()` use `max_new_tokens`. Chat is currently the
OpenVINO text profile; the native backend retains its existing answer contract.
ReadPlan may legitimately be empty. `read_plan()` is also available in a
learning-only process, allowing cognition to be saved/restored without a model.
The application authenticates the event's source and passes that source through;
unknown/non-owner sources retain the core's Pending/Cold behavior. The consumer
does not promote source authority or force a pending memory into a ReadPlan.

Use stream objects as context managers. A full queue applies backpressure;
disconnect/close cancels the relevant request and joins its worker. Completion
does not require a queue slot. Pending streams are bounded (default two), and
all calls on a runtime are serialized. A queued request's cancellation cannot
cancel another request. Callback exceptions cancel generation and propagate to
the caller; reentrant operations/close from a native token callback return a
Python `NativeError` with code `-16`. Runtime close joins calls and cancellation
observers before destroying the native handle. A backend/model remains fixed
for that handle's life; create a new runtime to replace it.

`ChatConsumer.generate(messages, emit, ...)` is the generic service integration
example. Its emitter receives text and a final parsed message plus the untouched
native result, including raw answer, generated token count and native
`finish_reason`. An emitter exception (for example a disconnected connection)
unwinds the stream context. If the caller cancels before entering native code,
the result explicitly includes `cancelled_before_native=True`. A generated tool
call must finish natively with `eos` and pass the schema; this does not establish
answer quality or learning improvement.

Scope: these are new V9 consumer entry points. Existing Python research and
differential implementations remain explicitly outside this consumer package;
no existing research entry point or Zima production service is claimed migrated.
Zima business imports, spoken-response rules and service deployment are absent.

OpenVINO retains the token IDs actually committed to its current mutable
request, including the end-of-turn token. A chat can reuse that state only when
its newly rendered and tokenized prompt begins with the entire committed token
sequence. Otherwise it restores the bounded prefix memo or prefills a new one.
`allow_memo_reuse=0` disables both forms of reuse. Cancellation and failed model
execution discard the mutable state; H/C is unchanged. This is a generic model
session optimization, independent of application history or tool names.
The native execution snapshot exposes `resident_reuse_count` (reuse selections,
including subsequently cancelled calls) and `prefix_tokens` (the latest rendered
system prefix length). `memo_hit` includes either memo or resident reuse.
