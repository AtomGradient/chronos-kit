# Chronos Dual SDK (`chronos-learn` + `chronos-infer`) & Python Consumer Facade

This directory contains the standalone dual Python wheels (`chronos-learn` wrapping
the 46-symbol `libchronos_learn` C ABI and `chronos-infer` wrapping `libchronos_infer`)
as well as the `v9_runtime` compatibility facade backed directly by `libchronos_learn`
and `libchronos_infer`. It contains **no Python model execution or prototype algorithm
code** and is physically isolated from `core/python` (no imports, symlinks, or copied
files from `core/python`).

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

Phase 1 runs in lockless compatibility mode (`CHRONOS_INFER_COLOCK_COMPAT=0`) using
standard unpermuted quantized weights + the precompiled `.v9rk` coordinate bridge
(`AtomGradient/Qwen3.5-Chronos-0.8B-4bit`, cataloged in
`docs/releases/v9_phase1_lockless_models.v1.json`):

```python
from chronos_infer import BackendKind, LLMSession
from chronos_learn import resolve_model_source

source = resolve_model_source("Qwen3.5-Chronos-0.8B-4bit")

with LLMSession.open(
    model_path=source["target"],
    v9rk_path=source["v9rk_target"] if source.get("v9rk_exists") else None,
    backend=BackendKind.AUTO,
) as session:
    result = session.generate("Explain on-device continual learning.", max_new_tokens=64)
    print(result.text)
```

Environment overrides for offline / staging verification:

- `CHRONOS_INFER_LIBRARY`: path to built `libchronos_infer.{dylib,so,dll}`
- `CHRONOS_LEARN_LIBRARY` / `CHRONOS_LEARN_CABI_LIBRARY`: path to built `libchronos_learn.{dylib,so,dll}`
- `CHRONOS_LOCAL_MODEL_STAGING_DIR`: local model directory (convention `.local/staging/models`)
- `CHRONOS_MODEL_BASE_URL`: `https://...` or loopback `http://127.0.0.1:<port>/models`
- `CHRONOS_MODEL_MIRROR`: `huggingface` (default) or `modelscope`

## Chronos Learn SDK Tier Presets

Developer-facing tier presets (`LEARN_TIER_PROFILES`) are strictly decoupled from the
binary `V9HX` / `V9CX` Schema (zero tier enums in binary headers):

| Tier | `d_model` | `max_hot_slots` | `cold_budget` (records / bytes) | Binary Schema Coupled |
| :--- | :---: | :---: | :--- | :---: |
| `Standard` (default) | `256` | `32` | `4096` entries / `16 MiB` (`16,777,216 B`) | `False` |
| `Pro` | `256` | `64` | `16384` entries / `64 MiB` (`67,108,864 B`) | `False` |
| `Max` | `256` | `128` | `32768` entries / `128 MiB` (`134,217,728 B`) | `False` |
