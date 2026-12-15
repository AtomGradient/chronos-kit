# EdgeScaffold HarmonyOS NEXT Reference Consumer (`C-01` Target Tier: `Preview`)

HarmonyOS NEXT (`harmonyos-next-arm64`, `API-12`) ArkTS static-subset reference consumer uses `../../../core/sdks/arkts`. The host build verifies the SHA-256 of `../../../contracts/version_contract.v1.json`. Add `--strict-lock` with a clean SDK checkout at the revision in `sdk-source.json` to verify the source pin.

- **Target Release Tier**: `preview` (non-blocking for 5-OS GA launch per `C-01`).
- **Wired Surface**: Standalone CPU `(H, C)` learning via `LearnSession`, `SyncClient` (including `C-03` version delete & quota ack), `LeaseStore` Ed25519/X25519 registration, offline validation and `C-04` 30-day lease renewal, `C-04` `KeyEnvelope v1` + personal-space online device enrollment (`buildSpaceDeviceRegistrationJson`) + offline `RecoveryKey` / `RecoveryCommitment v1` (`-403` anti-downgrade), and opaque `agent_public_handle.v1`.
- **Open Hardware Gate (`OPEN`)**: Physical HarmonyOS NEXT `.har/.hap` packaging and on-device HUKS (`@kit.UniversalKeystoreKit`) TEE hardware-key acceptance remain `OPEN` prior to GA promotion.

The host smoke verifies that P-256 device identity generation and the legacy B1 model unlock entry point reject requests. The lease fixture contains test data only.

## Build & Host-Contract Verify
```bash
./harness/chronos py apps/scaffold/harmonyos/build.py --test
node apps/scaffold/harmonyos/smoke.mjs
```
