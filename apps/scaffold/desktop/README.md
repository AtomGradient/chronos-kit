# EdgeScaffold Desktop Reference Consumer (`C-01` Target Tier: `GA`)

Primary desktop first-run host (`macos-arm64`, `windows-x86_64`, `linux-x86_64`, `linux-arm64`) bound to `../../core/sdks/node` via exact `sdk-source.json` revision (`release_tier: "ga"` target tier) and `../../contracts/version_contract.v1.json` SHA-256 verification.

## Capabilities Wired
- `--learn-only` standalone CPU continual learning without requiring a base model or network.
- OS Credential Store `K_owner` sealing (`Apple Keychain`, `Windows DPAPI`, `POSIX 0600 AEAD` keystore).
- User-space `(H, C)` sync staging, `CommitReceipt v1` advancement, historical version delete staging & quota watermark ack (`C-03`), cross-device remote restore, and continued learning (`SyncClient`).
- Project-scoped `LeaseStore` P-256 device registration, grant binding & signed 30-day lease renewal (`C-04`), revocation, and in-RAM B1 `ModelUnlockEnvelope v1` verification.
- Zero-knowledge `C-04` `KeyEnvelope v1` (`device_to_device` + `recovery_rebind`), personal-space online device enrollment registration (`buildSpaceDeviceRegistrationJson`), offline `CHRK-...` `RecoveryKey` / `RecoveryCommitment v1`, and mode anti-downgrade (`-403`).
- Agent Public Integration Plane opaque handle minting (`chronos.v9.agent_public_handle.v1`).

## Build & Host-Contract Verify
```bash
./harness/chronos py apps/scaffold/desktop/build.py --test
```

`release_tier: "ga"` denotes the `C-01` target launch tier; signed Windows/Linux desktop installer packaging and end-to-end release acceptance remain `OPEN`.
