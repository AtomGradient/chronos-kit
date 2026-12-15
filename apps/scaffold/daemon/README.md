# Local learning node and optional cloud sync

This template runs the reviewed Go cgo learning SDK as a local process with no
model asset. It calls native `OpenState`, `Learn`, `Reinterpret`, `Status` and
`Plan`; it adds no learning rules, migration state machine or inference engine.
The native capsule returned by `plan` is memory readout, not a generated answer.

The node uses a development JSON-lines stdio adapter. The optional cloud
client makes outbound requests for owner-triggered sync and lease operations.
External RPC, pairing, optional model inference, platform credential providers,
service-manager packaging and Linux/NAS device acceptance remain **OPEN**.
The stdio shape is an internal template interface pending consumer review.

## Build from exact reviewed sources

`sdk-source.json` pins the Chronos monorepo revision (`core/sdks/go`) and the exact
`../../contracts/version_contract.v1.json` manifest.
The build checks both repositories' manifests and builds the native archive
from the same checkout as the cgo headers. It uses an ignored local Go modfile,
with dependency downloads and automatic toolchain downloads disabled. No
checkout, dependency environment or installed service is modified.

Run with the owner-approved canonical external Python after its read-only
identity preflight. Existing Go, CMake and C++ toolchains are required:

```sh
./harness/chronos py apps/scaffold/daemon/build.py --test
```

The regular build runs Go race/cgo checks; the second instruments native C/C++
and cgo with ASan+UBSan. Both run the same synthetic process regression and
write local `daemon/.local/{release,sanitize}/smoke.json`. No model, network or
real user data is needed. The current Unix process lease supports macOS/Linux
build targets; Windows service support is a separate slice.

## Owner configuration and local requests

Create an owner-only JSON configuration file (`0600`) with these fields:

| Field | Meaning |
| --- | --- |
| `state_dir` | Owner-only node directory (`0700`). Contains the process lease and native-owned `hc/` subdirectory. |
| `contract_file` | The `../../contracts/version_contract.v1.json` matching the pinned runtime. |
| `projection_key`, `sketch_key`, `owner_key` | Explicit credentials supplied by the owner; no defaults. |
| `raw_dimension`, `model_dimension` | Optional native dimensions; SDK defaults apply when zero. |
| `allow_rollback` | Explicit recovery opt-in, false by default; native recovery decides the result. |

Paths resolve relative to the config file. Keep the node directory in local,
owner-controlled storage. Do not point it at an existing H/C directory: the
native state lives in its `hc/` child. The scaffold process lock remains outside
the native state directory, whose bootstrap/foreign-directory checks are
unchanged. All writers to this template's state must hold its process lease.
An existing state directory with broader permissions is rejected, not chmodded.

```sh
daemon/.local/release/edge-node --config "$NODE_CONFIG"
```

One request and one response per line (input must be smaller than 1 MiB).
`event` and `query` fields use the reviewed Go SDK field names:

```json
{"id":"s1","op":"status"}
{"id":"l1","op":"learn","event":{"Source":"owner","Timestamp":"2026-11-16T10:00:00Z","Topic":"architecture-review","Text":"Synthetic review takes place in room 402."}}
{"id":"p1","op":"plan","query":{"Text":"Where does the synthetic review take place?","RouteMode":0}}
```

`reinterpret` takes the same event schema and delegates new-clue processing to
the native SDK. Responses include `id`, `ok` and either the SDK result or a
numeric `error_code`; errors do not echo credentials, event text or paths.
Request IDs correlate responses; they do not deduplicate retried transactions.
Unknown fields, duplicate JSON keys, malformed numbers and invalid UTF-8 are
rejected before a native call. No query text is interpreted by the adapter.

EOF/SIGINT/SIGTERM stops accepting requests, lets an admitted native atomic
transaction finish and closes the native holder before releasing the process
lease. It also closes stdio to release blocked readers/writers. A committed
transaction survives interrupted response delivery; use native status to
reconcile its generation before retrying. Restarting restores committed H/C
into a new runtime; its instance-local `StateVersion` fence may differ while
the durable generation, hashes and capsule remain the same. The lock inode is
kept to prevent separate processes from locking different files at the same
pathname. Native transaction/recovery semantics remain authoritative. Config
credentials are kept in process memory while opening the SDK; Go-managed
memory is not claimed to support guaranteed secret erasure.

The synthetic smoke covers actual process exit/restart, continued learning,
non-default dimensions, wrong-owner/contract rejection, exclusive ownership,
SIGTERM release, native capsule/hash consistency and legal ZERO_GATE routing.

## Optional cloud connection

Add `cloud.origin` and either or both of the following owner-configured
sections. The origin is HTTPS or an explicit local HTTP loopback address.
Credential and signing key files are owner-only, resolve relative to the
configuration and hold a single token or lowercase private key hex value.

| Section | Configuration |
| --- | --- |
| `cloud.space` | `space_id`, `lineage_id`, `device_id`, `signature_suite`, `device_signing_pubkey_sha256`, `credential_file`, `signing_key_file`, optional `initial_key_generation`. For restore, `trusted_issuer_sha256` and `trusted_issuer_public_key_b64url` come from the trusted device roster. |
| `cloud.project` | `project_id`, `environment`, `signing_suite`, `signing_pubkey_b64url`, `kem_suite`, `kem_pubkey_b64url`, `signing_key_file`, `platform_keyring_file`, optional `renewal_lead_seconds`, optional `auto_renew_interval_seconds` (`0` disables background polling; positive seconds `<= 2592000` enable periodic lease-window checks and automatic online renewal while `Serve` runs), and `model` with `release_id`, `model_id` and `model_sha256`. Registration additionally needs `sdk_version`, `platform` and a `credential_file` or `enrollment_ticket_file`. |

With an enrolled space device, use `sync_push` after learning. Use
`sync_pull` on an authorized recipient with its local cognitive credentials.
Pass `version_id` to restore a specific generation, or omit it to restore the
lineage head. The node reopens the verified H/C state before further learning.
`sync_delete` requires an explicit `version_id`.

For the separate project device, use `lease_activate` to register and
persist the signed lease, `lease_check` to read offline authorization, and
`lease_renew` to renew or record a service revocation. When
`auto_renew_interval_seconds` is configured, `Serve` periodically checks the
cached lease window and runs `Renew` automatically when renewal is due, stopping
fail-closed on grant revocation and waiting for any in-flight renewal to exit on
shutdown. The proof journal and lease artifacts stay local. Startup and local
learning operate offline.

Personal-space device enrollment and local credential recovery use the
existing provisioning path. Platform keychains remain **OPEN** for this
template.

Run the loopback smoke with an exact cloud source checkout and its installed
service dependencies. It starts an isolated service with synthetic keys and
records the replay, restore, branch retention and lease checks in JSON.

```sh
node apps/scaffold/daemon/smoke_cloud.mjs "$CHRONOS_ROOT/cloud" "$NODE_BINARY" \
  "$CHRONOS_ROOT/contracts/version_contract.v1.json" "$SMOKE_JSON" 1024
```

Run the same smoke with the sanitized binary and dimension `4096` for the
non-default native configuration.
