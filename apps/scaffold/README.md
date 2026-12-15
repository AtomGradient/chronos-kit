# Chronos V9 Reference Consumers (`apps/scaffold`)

Canonical cross-platform V9 SDK reference consumers bound to `contracts/version_contract.v1.json`:

- `ios/`: Apple Swift consumer linked against `ChronosV9Kit.xcframework` (`core/sdks/apple`).
- `desktop/`: Desktop Node.js N-API consumer (`macos-arm64`, `windows-x86_64`, `linux-x86_64`, `core/sdks/node`).
- `android/`: Android JNI/Kotlin consumer (`core/sdks/android`).
- `harmonyos/`: HarmonyOS NEXT ArkTS/N-API consumer (`core/sdks/arkts`).
- `daemon/`: Headless Go/cgo continual-learning daemon consumer (`core/sdks/go`).

## Verification

- Go daemon suite: `(cd apps/scaffold/daemon && go test ./...)`
- HarmonyOS smoke: `node apps/scaffold/harmonyos/smoke.mjs`
- iOS XCFramework build & consumer check: `./harness/chronos build apple && ./harness/chronos py apps/scaffold/ios/build.py`
