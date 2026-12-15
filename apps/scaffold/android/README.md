# Chronos V9 Android JNI / Kotlin Reference Consumer (`C-01` Target Tier: `GA`)

Reference consumer pinned via `sdk-source.json` (`release_tier: "ga"` target tier) to `../../core/sdks/android` (`ChronosV9Engine`, `ChronosSyncClient`, `ChronosLeaseStore`, and `ChronosV9JniRunner` with Android 11+ ARM64 Scudo TBI-safe `!= 0L` JNI handles).

## Capabilities Covered

1. Exact machine-readable `../../contracts/version_contract.v1.json` verification.
2. Android KeyStore / StrongBox + AEAD owner-key provisioning (`ChronosStrongBoxKeyProvider`).
3. Encrypted `(H, C)` cross-device sync (`stageLocal -> applyReceiptJson -> stageDeleteJson -> applyDeleteAck -> restoreRemote -> continued learn & readout`).
4. Project-scoped `ChronosLeaseStore` (`platform = "android"`), signed `DeviceGrant` + `ModelUnlockEnvelope` persistence, grant binding & signed 30-day lease renewal (`getGrantBindingJson` / `buildRenewalJson`), offline verification, revocation rejection, and pure in-RAM B1 `nativeApplyModelUnlockP256`.
5. Opaque `chronos.v9.agent_public_handle.v1` minting.
6. Zero-knowledge `C-04` `KeyEnvelope v1` (`device_to_device` + `recovery_rebind`), personal-space online device enrollment registration (`buildSpaceDeviceRegistrationJson`), offline `CHRK-...` `RecoveryKey` / `RecoveryCommitment v1`, and mode anti-downgrade (`-403`).

## Host & Physical Android ART JNI Verification

```bash
./harness/chronos py apps/scaffold/android/build.py --test
./harness/chronos py apps/scaffold/android/build.py --adb-serial <serial> --prebuilt-arm64-so /path/to/libchronos_v9.so
```

`release_tier: "ga"` denotes the `C-01` target launch tier. Verified on host JNI (`ASan + UBSan` + `-Xcheck:jni`) and on physical Android 14 hardware (`PHQ110`, API `34`, `arm64-v8a`) via `dalvikvm64` ART loading `libchronos_v9.so` (`Posix0600KeyEnvelopeAEAD`, `SyncClient`, `LeaseStore` P-256 B1 unlock, and 3-class counterexamples); APK-sandboxed `AndroidKeyStore` installation remains `PARTIAL` where OEM ROMs gate `adb install` behind an interactive confirmation prompt.
