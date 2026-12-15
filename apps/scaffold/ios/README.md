# Chronos V9 iOS / Apple Swift Reference Consumer (`C-01` Target Tier: `GA`)

Reference consumer pinned via `sdk-source.json` (`release_tier: "ga"` target tier) to `../../core/sdks/apple` (`.local/build/apple/ChronosV9Kit.xcframework` with `ios-arm64` + `macos-arm64` hardware slices).

## Capabilities Covered

1. Exact machine-readable `../../contracts/version_contract.v1.json` verification (`validateVersionManifestJSON`).
2. Apple Keychain / AEAD owner-key provisioning (`ChronosV9Session.getOrCreateOsOwnerKeyHex`).
3. Encrypted `(H, C)` cross-device sync (`ChronosV9SyncClient`: `stageLocal -> applyReceiptJSON -> stageDeleteJSON -> applyDeleteAck -> restoreRemote -> continued learn & readout`).
4. Project-scoped `ChronosV9LeaseStore` (`platform = "ios"`), signed `DeviceGrant` + `ModelUnlockEnvelope` persistence, grant binding & signed 30-day lease renewal (`getGrantBindingJSON` / `buildRenewalJSON`), offline verification, revocation rejection, and pure in-RAM B1 `applyModelUnlockEnvelopeP256`.
5. Opaque `chronos.v9.agent_public_handle.v1` minting (`mintPublicAgentHandle`).
6. Zero-knowledge `C-04` `KeyEnvelope v1` (`device_to_device` + `recovery_rebind`), personal-space online device enrollment registration (`buildSpaceDeviceRegistrationJSON`), offline `CHRK-...` `RecoveryKey` / `RecoveryCommitment v1`, and mode anti-downgrade (`-403`) via `ChronosV9KeyEnvelopeBridge`.

## Host & Physical iOS Device Verification

```bash
./harness/chronos py apps/scaffold/ios/build.py --test
./harness/chronos py apps/scaffold/ios/build.py --device <coredevice-uuid>
```

`release_tier: "ga"` denotes the `C-01` target launch tier. Verified on both macOS `arm64` host (`ASan + UBSan` + `Release`, enforcing `0700` private run directory permissions) and physical iOS hardware (`iPhone Air`, `iPhone18,4`, iOS `27.0.1`) via signed `.app` bundle linked against `ChronosV9Kit.xcframework/ios-arm64/libchronos_v9_core.a` with live `AppleKeychain` owner-key sealing and pure in-RAM B1 P-256 unlock.
