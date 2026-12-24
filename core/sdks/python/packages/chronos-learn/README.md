# `chronos-learn` — Standalone On-Device Continual Learning SDK

Lightweight (`~1.5 MiB`) pure continual-learning Python wheel bundling only the
symbol-stripped `libchronos_learn` C ABI (42 symbols), public header
`chronos_learn.h`, and the Phase-1 lockless model catalog. Zero inference
dependency and zero internal test bridges.

## Zero-Config Persistent Memory (Any External LLM)

```python
from chronos_learn import ChronosMemory

with ChronosMemory(state_dir="./mem") as mem:
    mem.remember("Lab-7 cryogenic freezer setpoint updated to -80C.", topic="lab7_freezer")
    mem.save()
    ans = mem.ask("What is the Lab-7 freezer setpoint?", llm=lambda prompt: my_llm(prompt))
```

## Correct a single property

Choose a stable `spatial_locus` for each property. Use the same source, scope
and precision for both observations. A topic can group several properties.

```python
from chronos_learn import ChronosMemory

with ChronosMemory() as mem:
    mem.remember("Freezer in Lab 7", spatial_locus="freezer/location")
    mem.remember("Setpoint -75 C", spatial_locus="freezer/setpoint")
    change = mem.remember("Setpoint -80 C", spatial_locus="freezer/setpoint")
    assert change["relation_to_prior"] == 4
    page = mem.introspect(include_cold=False)["snapshot"]["memories_page"]
    assert {row["text"] for row in page["items"]} == {"Freezer in Lab 7", "Setpoint -80 C"}
```

Automatic interpretation of unkeyed corrections is experimental in 0.7.0.
For example, if one person leads two projects, give each project its own
property key. Otherwise the second assignment may wait for confirmation.

With a model bridge, an unkeyed owner statement can produce an unresolved
proposal to confirm or replace an earlier statement. A receipt with
`relation_to_prior == 5` means undecided. To inspect such proposals, call
`introspect(include_cold=True)` and look for `status == "pending_confirmation"`.
The original remains available by `origin_event_id`. The proposal contributes
no confirmations and stays out of routed answers, including historical recall.
Without a model, distinct free-text observations can coexist.

## Reading from two stores

In 0.7.0, `route_federated` can return zero, one or both sources. Check
`world_slot_count` and `self_slot_count` before relying on both sources.
Include the entity name in the question. Retrieving both memories from
unkeyed descriptions with no shared terms is experimental. An empty result
does not establish that an event never occurred.

Finding past images by text in paged memory is outside the supported scope.

## Zero-Raw-Key Cross-Machine / Cross-Device Migration

```python
from chronos_learn import ChronosMemory

# 1) Passphrase mode (PBKDF2-HMAC-SHA256-600K + ChaCha20-Poly1305)
with ChronosMemory(state_dir="./mem") as src:
    src.export_bundle("./lab7.chronos-bundle", passphrase="correct-horse-battery-staple")
ChronosMemory.import_bundle("./lab7.chronos-bundle", "./restored_mem", passphrase="correct-horse-battery-staple")

# 2) Device-to-device X25519 mode (zero passphrase, zero raw key exposure)
peer_pk = ChronosMemory.device_public_key()  # run on destination device -> "chrpk1_..."
with ChronosMemory(state_dir="./mem") as src:
    src.export_bundle("./peer.chronos-bundle", peer_pubkey=peer_pk)
ChronosMemory.import_bundle("./peer.chronos-bundle", "./peer_mem")
```

## 5-Second Zero-Download A/B Demo

```bash
python -m chronos_learn.demo
```
