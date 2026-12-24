// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if os(macOS) || os(iOS)

import ChronosInferKit
import ChronosKit
import ChronosLearnKit
import Darwin
import Foundation
import XCTest

private func l2Norm(_ vec: [Float]) -> Double {
    var sum: Double = 0.0
    for v in vec {
        let dv = Double(v)
        sum += dv * dv
    }
    return sum.squareRoot()
}

private func l2Distance(_ a: [Float], _ b: [Float]) -> Double {
    let n = min(a.count, b.count)
    var sum: Double = 0.0
    for i in 0..<n {
        let d = Double(a[i]) - Double(b[i])
        sum += d * d
    }
    return sum.squareRoot()
}

private func discoverLocalQwen35ModelDir() -> URL? {
    let fm = FileManager.default
    let env = ProcessInfo.processInfo.environment
    var candidates: [URL] = []
    if let explicit = env["V9_TEST_QWEN35_MODEL"], !explicit.isEmpty {
        candidates.append(URL(fileURLWithPath: (explicit as NSString).expandingTildeInPath, isDirectory: true))
    }
    var walk = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true).standardizedFileURL
    for _ in 0..<6 {
        candidates.append(
            walk.appendingPathComponent(".local/runs/single_track_staging/models/Qwen3.5-0.8B-4bit", isDirectory: true)
        )
        candidates.append(
            walk.appendingPathComponent(".local/staging/models/Qwen3.5-0.8B-4bit", isDirectory: true)
        )
        let parent = walk.deletingLastPathComponent()
        if parent.path == walk.path { break }
        walk = parent
    }
    candidates.append(
        fm.homeDirectoryForCurrentUser.appendingPathComponent("Documents/mlx-community/Qwen3.5-0.8B-4bit", isDirectory: true)
    )
    for dir in candidates {
        let cfg = dir.appendingPathComponent("config.json").path
        let tok = dir.appendingPathComponent("tokenizer.json").path
        if fm.fileExists(atPath: cfg) && fm.fileExists(atPath: tok) {
            return dir.standardizedFileURL
        }
    }
    return nil
}

final class ChronosAppleSDKPackageTests: XCTestCase {
    func testABIVersionsAndHardwareDetection() {
        XCTAssertEqual(ChronosLearnSession.abiVersion, 1)
        XCTAssertEqual(ChronosLearnSession.abiV2Version, 2)
        XCTAssertEqual(ChronosInferSession.abiVersion, 1)
        XCTAssertEqual(ChronosInferSession.defaultColockMode, 0)
        XCTAssertEqual(ChronosInferSession.hardwareFamily, "apple_metal")
        XCTAssertEqual(ChronosInferBackendPreference.auto.rawValue, 0)
        XCTAssertEqual(ChronosInferBackendPreference.appleMetal.rawValue, 1)
        XCTAssertEqual(ChronosInferBackendPreference.cpuSimd.rawValue, 2)
        XCTAssertEqual(ChronosInferBackendPreference.openvino.rawValue, 3)
        XCTAssertEqual(ChronosInferBackendPreference.cuda.rawValue, 4)
        XCTAssertEqual(ChronosInferBackendPreference.vulkan.rawValue, 5)
    }

    func testAutoFormatResolutionAndSessionTelemetry() throws {
        XCTAssertEqual(try ChronosModelLoader.resolvePreferredModelFormat("auto"), "safetensors")
        XCTAssertEqual(try ChronosModelLoader.resolvePreferredModelFormat("openvino"), "openvino")
        XCTAssertEqual(try ChronosModelLoader.resolvePreferredModelFormat("gguf"), "gguf")
        XCTAssertThrowsError(try ChronosModelLoader.resolvePreferredModelFormat("invalid_fmt")) { err in
            XCTAssertEqual((err as NSError).code, -22)
        }

        let modelDir = try XCTUnwrap(discoverLocalQwen35ModelDir(), "Stage the Qwen 0.8B model and signed bridge")
        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: modelDir.path,
            verifyChecksums: false,
            preferFormat: "auto"
        )
        XCTAssertEqual(resolved.resolvedFormat, "safetensors")

        let autoSess = try ChronosInferSession(
            modelPath: resolved.weightsPath,
            v9rkPath: resolved.v9rkPath,
            maxSeqTokens: 512,
            backendPreference: .auto
        )
        defer { autoSess.close() }
        let autoInfo = try autoSess.info()
        XCTAssertEqual(autoInfo.hardwareFamily, 1)
        XCTAssertEqual(autoInfo.hardwareFamilyName, "apple_metal")
        XCTAssertEqual(autoInfo.activeBackend, ChronosInferBackendPreference.appleMetal.rawValue)
        XCTAssertEqual(autoInfo.resolvedBackendPreference, .appleMetal)
        XCTAssertEqual(autoInfo.backendName, "metal")
        XCTAssertTrue(autoInfo.gpuBackendActive)
        XCTAssertTrue(autoInfo.isAutoRouted)
        XCTAssertEqual(autoInfo.autoRouteSummary, "route=AUTO->metal")

        let cpuSess = try ChronosInferSession(
            modelPath: resolved.weightsPath,
            maxSeqTokens: 512,
            backendPreference: .cpuSimd
        )
        defer { cpuSess.close() }
        let cpuInfo = try cpuSess.info()
        XCTAssertEqual(cpuInfo.activeBackend, ChronosInferBackendPreference.cpuSimd.rawValue)
        XCTAssertEqual(cpuInfo.backendName, "cpu_simd")
        XCTAssertFalse(cpuInfo.gpuBackendActive)
        XCTAssertFalse(cpuInfo.isAutoRouted)
        XCTAssertNil(cpuInfo.autoRouteSummary)
    }

    func testChronosMemoryStandaloneFiveLineDXAndExternalLLMClosure() throws {
        let fm = FileManager.default
        let tmpRoot = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_swift_mem_dx_\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: tmpRoot, withIntermediateDirectories: true)
        let prevKs = ProcessInfo.processInfo.environment["CHRONOS_KEYSTORE_DIR"]
        setenv("CHRONOS_KEYSTORE_DIR", tmpRoot.appendingPathComponent("keystore", isDirectory: true).path, 1)
        defer {
            if let prevKs = prevKs {
                setenv("CHRONOS_KEYSTORE_DIR", prevKs, 1)
            } else {
                unsetenv("CHRONOS_KEYSTORE_DIR")
            }
            try? fm.removeItem(at: tmpRoot)
        }

        let stateDir = tmpRoot.appendingPathComponent("memory_state", isDirectory: true).path
        let mem = try ChronosMemory(stateDir: stateDir)
        defer { mem.close() }
        XCTAssertTrue(fm.fileExists(atPath: tmpRoot.appendingPathComponent("memory_state/vault.json").path))
        XCTAssertFalse(fm.fileExists(atPath: tmpRoot.appendingPathComponent("memory_state/.chronos_owner_key").path))
        XCTAssertEqual(mem.capsuleFormat, .structuredAntiBleed)
        XCTAssertEqual(mem.capsuleFormat.rawValue, 3)

        // 1. Seed background facts (engaging K >= 6 cohort centering) + owner value revision + untrusted poisoning + LOCAL_FOV occlusion
        let bgFacts: [(String, String)] = [
            ("orbital_sat_alpha", "Frequency for orbital_sat_alpha is 1665 MHz."),
            ("subsea_cable_bravo", "Route for subsea_cable_bravo terminates at harbor_bergen."),
            ("cryo_tank_charlie", "Pressure for cryo_tank_charlie is 288 bar."),
            ("lidar_rig_delta", "Calibration offset for lidar_rig_delta is 43 mm."),
            ("solar_array_echo", "Output voltage for solar_array_echo is 412 volts."),
            ("radar_dome_foxtrot", "Azimuth sweep for radar_dome_foxtrot is 270 degrees."),
        ]
        for (idx, item) in bgFacts.enumerated() {
            _ = try mem.remember(
                item.1,
                topic: item.0,
                observedAtUtc: String(format: "2026-12-09T07:%02d:00Z", idx + 1)
            )
        }
        _ = try mem.remember(
            "The Lab-7 cryogenic freezer calibration code is 8419.",
            topic: "lab7_freezer",
            observedAtUtc: "2026-12-09T08:00:00Z"
        )
        let revised = try mem.remember(
            "The Lab-7 cryogenic freezer calibration code is 9731.",
            topic: "lab7_freezer",
            observedAtUtc: "2026-12-09T08:05:00Z"
        )
        _ = try mem.remember(
            "The Lab-7 cryogenic freezer calibration code is 0000.",
            topic: "lab7_freezer",
            source: "untrusted_webhook",
            sourceKind: .externalUntrusted,
            observedAtUtc: "2026-12-09T08:06:00Z"
        )
        _ = try mem.remember(
            "Lab-7 cryogenic freezer display occluded by frost in wrist camera FOV.",
            topic: "lab7_freezer_fov",
            source: "wrist_cam",
            sourceKind: .passiveObserve,
            observedAtUtc: "2026-12-09T08:07:00Z",
            spatialScope: .localFov,
            spatialLocus: "wrist_fov_01",
            epistemicPrecision: 0.65
        )

        // 2. 3-line external LLM callback loop (anti-bleed format = 3, zero stale/poisoned/cross-entity bleed)
        let ans = try mem.ask("What is the Lab-7 cryogenic freezer calibration code?") { capsule, question in
            "EXTERNAL_LLM[\(question)] => \(capsule)"
        }
        XCTAssertEqual(ans.capsuleFormat, 3)
        XCTAssertFalse(ans.zeroGateActive)
        XCTAssertGreaterThanOrEqual(ans.routedSlotCount, 1)
        XCTAssertTrue(ans.capsule.contains("[RECORD |"))
        XCTAssertTrue(ans.capsule.contains("9731"))
        XCTAssertFalse(ans.capsule.contains("8419"))
        XCTAssertFalse(ans.capsule.contains("0000"))
        XCTAssertFalse(ans.capsule.contains("1665 MHz"))
        XCTAssertTrue(ans.text.contains("EXTERNAL_LLM["))

        // 3. Unrelated OOD query triggers 0-token ZERO_GATE
        var oodCapsuleLength = -1
        let ood = try mem.ask("Describe photosynthesis inside green plant chloroplasts.") { capsule, _ in
            oodCapsuleLength = capsule.utf8.count
            return "NO_MEMORY_NEEDED"
        }
        XCTAssertEqual(ood.routedSlotCount, 0)
        XCTAssertTrue(ood.zeroGateActive)
        XCTAssertEqual(ood.capsule, "")
        XCTAssertEqual(oodCapsuleLength, 0)
        XCTAssertEqual(ood.text, "NO_MEMORY_NEEDED")

        // 4. White-box introspect + zero-config stateDir reload + physical cryptographic purge
        let introspectBefore = try mem.introspect()
        XCTAssertTrue(introspectBefore.contains(revised.originEventId))
        let saved = try mem.save()
        XCTAssertGreaterThanOrEqual(saved.hotBytes, 65536)

        mem.close()
        let reloaded = try ChronosMemory(stateDir: stateDir)
        defer { reloaded.close() }
        let reloadedAns = try reloaded.ask("What is the Lab-7 cryogenic freezer calibration code?")
        XCTAssertTrue(reloadedAns.capsule.contains("9731"))

        let purgeOut = try reloaded.purge(originEventId: revised.originEventId)
        XCTAssertGreaterThanOrEqual(purgeOut.purgedHotSlots, 1)
        XCTAssertGreaterThanOrEqual(purgeOut.tombstonesRecorded, 1)
        let introspectAfter = try reloaded.introspect()
        XCTAssertFalse(introspectAfter.contains(revised.originEventId))
        XCTAssertFalse(introspectAfter.contains("9731"))
    }

    func testDefaultObservationTimeAndExplicitOffset() throws {
        let memory = try ChronosMemory()
        defer { memory.close() }
        let before = Date()
        let receipt = try memory.remember("The pump operates at 315 kPa.", topic: "pump")
        let after = Date()
        let offset = "2026-03-17T10:22:01.123-07:00"
        let other = try memory.remember("The tank holds 47 L.", topic: "tank", observedAtUtc: offset)

        let json = try JSONSerialization.jsonObject(with: Data(memory.introspect().utf8))
        let root = try XCTUnwrap(json as? [String: Any])
        let page = try XCTUnwrap(root["memories_page"] as? [String: Any])
        let rows = try XCTUnwrap(page["items"] as? [[String: Any]])
        func stamp(for id: String) throws -> String {
            let item = rows.first { $0["origin_event_id"] as? String == id }
            return try XCTUnwrap(item?["timestamp"] as? String)
        }
        let fmt = ISO8601DateFormatter()
        fmt.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let observed = try XCTUnwrap(fmt.date(from: stamp(for: receipt.originEventId)))
        XCTAssertGreaterThanOrEqual(observed, before.addingTimeInterval(-0.001))
        XCTAssertLessThanOrEqual(observed, after.addingTimeInterval(0.001))
        XCTAssertEqual(try stamp(for: other.originEventId), offset)
    }

    func testZeroConfigVaultLegacyMigrationRawCopyAndPortableBundles() throws {
        let fm = FileManager.default
        let tmpRoot = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_swift_vault_bundle_\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: tmpRoot, withIntermediateDirectories: true)
        let prevKs = ProcessInfo.processInfo.environment["CHRONOS_KEYSTORE_DIR"]
        // A process-wide owner key would make these two temporary hosts share the same vault.
        let prevMasterKey = ProcessInfo.processInfo.environment["CHRONOS_MASTER_KEY"]
        unsetenv("CHRONOS_MASTER_KEY")
        defer {
            if let prevMasterKey = prevMasterKey {
                setenv("CHRONOS_MASTER_KEY", prevMasterKey, 1)
            }
            if let prevKs = prevKs {
                setenv("CHRONOS_KEYSTORE_DIR", prevKs, 1)
            } else {
                unsetenv("CHRONOS_KEYSTORE_DIR")
            }
            try? fm.removeItem(at: tmpRoot)
        }

        let ksA = tmpRoot.appendingPathComponent("ks_a", isDirectory: true)
        let ksB = tmpRoot.appendingPathComponent("ks_b", isDirectory: true)
        setenv("CHRONOS_KEYSTORE_DIR", ksA.path, 1)

        let peerPkB = try ChronosBrain.devicePublicKey(keystoreDir: ksB)
        XCTAssertTrue(peerPkB.hasPrefix("chrpk1_"))

        let srcDir = tmpRoot.appendingPathComponent("src_mem", isDirectory: true)
        let passBundle = tmpRoot.appendingPathComponent("pass.chronos-bundle")
        let peerBundle = tmpRoot.appendingPathComponent("peer.chronos-bundle")

        do {
            let mem = try ChronosMemory(stateDir: srcDir.path)
            defer { mem.close() }
            _ = try mem.remember("Substation-4 transformer tap ratio is 13.8 kV.", topic: "substation4", observedAtUtc: "2026-12-11T11:00:00Z")
            _ = try mem.save()
            try mem.exportBundle(to: passBundle, passphrase: "apple-pkg-bundle-pass")
            try mem.exportBundle(to: peerBundle, peerPubkey: peerPkB)
        }

        // Raw copy to Host B without keystore key -> -403
        let rawCopy = tmpRoot.appendingPathComponent("raw_copy_b", isDirectory: true)
        try fm.copyItem(at: srcDir, to: rawCopy)
        setenv("CHRONOS_KEYSTORE_DIR", ksB.path, 1)
        XCTAssertThrowsError(try ChronosMemory(stateDir: rawCopy.path)) { err in
            let nsErr = err as NSError
            XCTAssertEqual(nsErr.code, -403)
            XCTAssertTrue(nsErr.localizedDescription.contains("export_bundle"))
        }

        // Import peer X25519 bundle & passphrase bundle on Host B via ChronosBrain / ChronosMemory
        let dstPeer = tmpRoot.appendingPathComponent("dst_peer", isDirectory: true)
        let peerRcpt = try ChronosBrain.importBundle(from: peerBundle, stateDir: dstPeer)
        XCTAssertEqual(peerRcpt.generationId, 1)
        do {
            let memPeer = try ChronosMemory(stateDir: dstPeer.path)
            defer { memPeer.close() }
            XCTAssertTrue((try memPeer.ask("What is the Substation-4 transformer tap ratio?")).capsule.contains("13.8 kV"))
        }

        let dstPass = tmpRoot.appendingPathComponent("dst_pass", isDirectory: true)
        let passRcpt = try ChronosMemory.importBundle(from: passBundle, stateDir: dstPass, passphrase: "apple-pkg-bundle-pass")
        XCTAssertEqual(passRcpt.generationId, 1)
    }

    func testFromPretrainedOfflineStagingAndSHA256Integrity() throws {
        let fm = FileManager.default
        let tmpRoot = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_swift_pretrained_\(UUID().uuidString)", isDirectory: true)
        let stagingRoot = tmpRoot.appendingPathComponent("staging/models", isDirectory: true)
        let modelDir = stagingRoot.appendingPathComponent("Qwen3.5-Chronos-0.8B-4bit", isDirectory: true)
        let cacheRoot = tmpRoot.appendingPathComponent("cache/models", isDirectory: true)
        try fm.createDirectory(at: modelDir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: tmpRoot) }

        let cfgURL = modelDir.appendingPathComponent("config.json")
        let tokURL = modelDir.appendingPathComponent("tokenizer.json")
        let weightsURL = modelDir.appendingPathComponent("model.safetensors")
        let v9rkURL = modelDir.appendingPathComponent("chronos_coupling.v9rk")

        try Data("{\"model_type\":\"qwen3_5\",\"hidden_size\":1024}".utf8).write(to: cfgURL)
        try Data("{\"version\":\"1.0\"}".utf8).write(to: tokURL)
        try Data("FAKE_SAFETENSORS_FIXTURE_PAYLOAD_V1".utf8).write(to: weightsURL)
        let staged = try XCTUnwrap(discoverLocalQwen35ModelDir(), "Stage the Qwen 0.8B model and signed bridge")
        try fm.copyItem(at: staged.appendingPathComponent("chronos_coupling.v9rk"), to: v9rkURL)

        let cfgSha = try ChronosModelLoader.sha256Hex(ofFile: cfgURL.path)
        let weightsSha = try ChronosModelLoader.sha256Hex(ofFile: weightsURL.path)
        let v9rkSha = try ChronosModelLoader.sha256Hex(ofFile: v9rkURL.path)

        let manifestObj: [String: Any] = [
            "model_id": "AtomGradient/Qwen3.5-Chronos-0.8B-4bit",
            "files": [
                ["path": "config.json", "sha256": cfgSha],
                ["path": "model.safetensors", "sha256": weightsSha],
                ["path": "chronos_coupling.v9rk", "sha256": v9rkSha],
            ],
        ]
        let manifestData = try JSONSerialization.data(withJSONObject: manifestObj, options: [.prettyPrinted])
        try manifestData.write(to: modelDir.appendingPathComponent("manifest.json"))

        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: "AtomGradient/Qwen3.5-Chronos-0.8B-4bit",
            stagingDir: stagingRoot.path,
            cacheDir: cacheRoot.path
        )
        XCTAssertEqual(resolved.modelSlug, "Qwen3.5-Chronos-0.8B-4bit")
        XCTAssertEqual(resolved.verifiedFileHashes.count, 3)
        XCTAssertEqual(resolved.verifiedFileHashes["model.safetensors"], weightsSha)
        XCTAssertNotNil(resolved.v9rkPath)
        XCTAssertTrue(fm.fileExists(atPath: resolved.weightsPath))

        // Corrupt staged weight payload -> SHA-256 verification must fail closed with -401
        try Data("TAMPERED_SAFETENSORS_PAYLOAD".utf8).write(to: weightsURL)
        var mismatchCode: Int = 0
        do {
            _ = try ChronosModelLoader.resolvePretrained(
                modelId: "AtomGradient/Qwen3.5-Chronos-0.8B-4bit",
                stagingDir: stagingRoot.path
            )
        } catch let err as NSError {
            mismatchCode = err.code
        }
        XCTAssertEqual(mismatchCode, -401)
    }

    func testMultimodalVLMASRTTSFailClosedABIAndDeviceGuard() throws {
        let fm = FileManager.default
        let emptyDir = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_mm_empty_\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: emptyDir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: emptyDir) }

        var vlmErrCode = 0
        do {
            _ = try ChronosVLMSession(modelDir: emptyDir.path, device: "CPU")
        } catch let err as NSError {
            vlmErrCode = err.code
        }
        XCTAssertEqual(vlmErrCode, -2)

        var asrErrCode = 0
        do {
            _ = try ChronosASRSession(modelDir: emptyDir.path, device: "CPU")
        } catch let err as NSError {
            asrErrCode = err.code
        }
        XCTAssertEqual(asrErrCode, -2)

        var ttsErrCode = 0
        do {
            _ = try ChronosTTSSession(modelDir: emptyDir.path, device: "CPU")
        } catch let err as NSError {
            ttsErrCode = err.code
        }
        XCTAssertEqual(ttsErrCode, -2)
    }

    func testLiveDualHiddenTapAndChronosBrainGroundedDecode() throws {
        let modelDir = try XCTUnwrap(discoverLocalQwen35ModelDir(), "Stage the Qwen 0.8B model and signed bridge")
        let stagedV9rkURL = modelDir.appendingPathComponent("chronos_coupling.v9rk")
        let bridge = try Data(contentsOf: stagedV9rkURL, options: .mappedIfSafe)
        guard bridge.count > 64 else { return XCTFail("Missing signed bridge payload") }

        let fm = FileManager.default
        let tmpRoot = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_swift_brain_\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: tmpRoot, withIntermediateDirectories: true)
        let prevKs = ProcessInfo.processInfo.environment["CHRONOS_KEYSTORE_DIR"]
        setenv("CHRONOS_KEYSTORE_DIR", tmpRoot.appendingPathComponent("keystore", isDirectory: true).path, 1)
        defer {
            if let prevKs = prevKs {
                setenv("CHRONOS_KEYSTORE_DIR", prevKs, 1)
            } else {
                unsetenv("CHRONOS_KEYSTORE_DIR")
            }
            try? fm.removeItem(at: tmpRoot)
        }

        // 1. Verify fail-closed .v9rk magic/checksum (-401) and dimension (-409) checks on ChronosInferSession
        let badMagicURL = tmpRoot.appendingPathComponent("bad_magic.v9rk")
        var badMagic = bridge
        badMagic[0] ^= 1
        try badMagic.write(to: badMagicURL)
        var badMagicCode = 0
        do {
            _ = try ChronosInferSession(modelPath: modelDir.path, v9rkPath: badMagicURL.path, maxSeqTokens: 512)
        } catch let err as NSError {
            badMagicCode = err.code
        }
        XCTAssertEqual(badMagicCode, -401)

        let tamperedURL = tmpRoot.appendingPathComponent("tampered_checksum.v9rk")
        var tamperedData = bridge
        tamperedData[tamperedData.count - 1] ^= 1
        try tamperedData.write(to: tamperedURL)
        var tamperedCode = 0
        do {
            _ = try ChronosInferSession(modelPath: modelDir.path, v9rkPath: tamperedURL.path, maxSeqTokens: 512)
        } catch let err as NSError {
            tamperedCode = err.code
        }
        XCTAssertEqual(tamperedCode, -401)

        // A genuine 2048-wide bridge must not bind to the 1024-wide model.
        let badDimURL = modelDir.deletingLastPathComponent()
            .appendingPathComponent("Qwen3.5-2B-4bit/chronos_coupling.v9rk")
        XCTAssertTrue(fm.fileExists(atPath: badDimURL.path), "Stage the Qwen 2B signed bridge")
        var badDimCode = 0
        do {
            _ = try ChronosInferSession(modelPath: modelDir.path, v9rkPath: badDimURL.path, maxSeqTokens: 512)
        } catch let err as NSError {
            badDimCode = err.code
        }
        XCTAssertEqual(badDimCode, -409)

        // 2. End-to-end ChronosBrain with valid 1024->256 .v9rk bridge + real captureDualHidden + capsuleFormat=3
        let stateDir = tmpRoot.appendingPathComponent("brain_persist", isDirectory: true).path

        let brain = try ChronosBrain(
            modelPath: modelDir.path,
            v9rkPath: stagedV9rkURL.path,
            stateDir: stateDir,
            maxSeqTokens: 512,
            preferMetal: true
        )
        defer { brain.close() }

        XCTAssertEqual(brain.capsuleFormat, .structuredAntiBleed)
        let inferInfo = try brain.infer.info()
        let learnInfo = try brain.learn.info()
        XCTAssertEqual(inferInfo.hiddenSize, 1024)
        XCTAssertTrue(inferInfo.hasV9rkBridge)
        XCTAssertTrue(learnInfo.hasV9rkBridge)
        XCTAssertEqual(learnInfo.v9rkDem, 1024)
        XCTAssertEqual(brain.dualHiddenCallCount, 0)

        let renderedPrompt = try brain.infer.formatCapsulePrompt(
            question: "What is the freezer code?",
            routedCapsule: "[RECORD | slot=0] code is 8419"
        )
        XCTAssertTrue(renderedPrompt.contains("8419"))

        // Direct dual-hidden tap causal variation check
        let tapA = try brain.infer.captureDualHidden(
            text: "Vault calibration code for Lab-7 cryogenic freezer is 8419."
        )
        let tapB = try brain.infer.captureDualHidden(
            text: "Tomorrow morning flight departs from Tokyo Haneda Terminal 3."
        )
        XCTAssertEqual(tapA.hiddenSize, 1024)
        XCTAssertGreaterThanOrEqual(tapA.tokenCount, 5)
        XCTAssertEqual(tapA.e0.count, 1024)
        XCTAssertEqual(tapA.hm.count, 1024)
        XCTAssertGreaterThan(l2Norm(tapA.e0), 0.01)
        XCTAssertGreaterThan(l2Norm(tapA.hm), 0.01)
        XCTAssertGreaterThan(l2Distance(tapA.hm, tapB.hm), 0.05)
        XCTAssertEqual(brain.dualHiddenCallCount, 2)

        // Seed 6 background facts + target Lab-7 freezer fact via ChronosBrain.remember() (each genuinely invoking captureDualHidden)
        let brainBgFacts: [(String, String)] = [
            ("orbital_sat_alpha", "Frequency for orbital_sat_alpha is 1665 MHz."),
            ("subsea_cable_bravo", "Route for subsea_cable_bravo terminates at harbor_bergen."),
            ("cryo_tank_charlie", "Pressure for cryo_tank_charlie is 288 bar."),
            ("lidar_rig_delta", "Calibration offset for lidar_rig_delta is 43 mm."),
            ("solar_array_echo", "Output voltage for solar_array_echo is 412 volts."),
            ("radar_dome_foxtrot", "Azimuth sweep for radar_dome_foxtrot is 270 degrees."),
        ]
        for (idx, item) in brainBgFacts.enumerated() {
            _ = try brain.remember(
                item.1,
                topic: item.0,
                observedAtUtc: String(format: "2026-12-09T08:0%d:00Z", idx + 1)
            )
        }
        let ing = try brain.remember(
            "Vault calibration code for Lab-7 cryogenic freezer is 8419.",
            topic: "lab7_freezer",
            observedAtUtc: "2026-12-09T08:10:00Z"
        )
        XCTAssertFalse(ing.originEventId.isEmpty)
        XCTAssertEqual(brain.dualHiddenCallCount, 9)

        // ChronosBrain.ask() genuinely invokes captureDualHidden (+1 -> 10), routes format=3 capsule with 0 cross-entity bleed, and decodes
        let ans = try brain.ask(
            "What is the vault calibration code for Lab-7 cryogenic freezer?",
            maxNewTokens: 32
        )
        XCTAssertTrue(ans.dualHiddenTapped)
        XCTAssertEqual(ans.dualHiddenCallCount, 10)
        XCTAssertEqual(ans.capsuleFormat, 3)
        XCTAssertFalse(ans.zeroGateActive)
        XCTAssertGreaterThanOrEqual(ans.routedSlotCount, 1)
        XCTAssertTrue(ans.capsule.contains("[RECORD |"))
        XCTAssertTrue(ans.capsule.contains("8419"))
        XCTAssertFalse(ans.capsule.contains("1665 MHz"))
        XCTAssertTrue(ans.text.contains("8419"))

        // OOD query on ChronosBrain triggers 0-token ZERO_GATE while still tapping dual hidden (+1 -> 11) and resuming Split-Prefill
        let oodBrain = try brain.ask("Describe photosynthesis inside green plant chloroplasts.", maxNewTokens: 16)
        XCTAssertTrue(oodBrain.dualHiddenTapped)
        XCTAssertFalse(oodBrain.planeDegraded)
        XCTAssertEqual(oodBrain.dualHiddenCallCount, 11)
        XCTAssertEqual(oodBrain.routedSlotCount, 0)
        XCTAssertTrue(oodBrain.zeroGateActive)
        XCTAssertTrue(oodBrain.splitPrefillUsed)
        XCTAssertTrue(oodBrain.inferOutput.memoHit)
        XCTAssertEqual(oodBrain.capsule, "")

        // Borrowed multimodal session ownership check: `attachASR(..., ownsASR: false)` must NOT destroy caller's ASR session on `brain.close()`
        let asrDir = modelDir.deletingLastPathComponent().appendingPathComponent("Qwen3-ASR-0.6B", isDirectory: true)
        let asrRk = asrDir.appendingPathComponent("chronos_coupling.v9rk")
        if fm.fileExists(atPath: asrDir.appendingPathComponent("config.json").path) && fm.fileExists(atPath: asrRk.path) {
            let borrowedASR = try ChronosASRSession(modelDir: asrDir.path)
            defer { borrowedASR.destroy() }
            try brain.attachASR(borrowedASR)
            brain.close()
            let pcm = (0..<8000).map { Float(sin(Double($0) * 0.08) * 0.15) }
            let postCloseTap = try borrowedASR.captureAudioHidden(pcmSamples: pcm, sampleRateHz: 16000)
            XCTAssertEqual(postCloseTap.hiddenSize, 1024)
            XCTAssertGreaterThanOrEqual(postCloseTap.encodedFrames, 1)
        }
    }

    func testSoftPrefixVSP1Tier2ArbiterReloadBackfillAndGemma4CatalogChannelStripping() throws {
        // 1. Full 26-model catalog alignment (Qwen3.5 LLM/VLM/OpenVINO + Qwen3.8-27B + Gemma 4 LLM/VLM) & `<|channel>thought\n<channel|>` stripping
        XCTAssertEqual(ChronosModelLoader.builtinCatalog.count, 26)
        for (inputSlug, expectedSlug, expectedModality, hasVisionBridge) in [
            ("AtomGradient/Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4", "Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4", "llm_vlm", true),
            ("Qwen3.5-2B-VLM-OpenVINO-INT4", "Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4", "llm_vlm", true),
            ("AtomGradient/Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4", "Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4", "llm_vlm", true),
            ("Qwen3.5-4B-VLM-OpenVINO-INT4", "Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4", "llm_vlm", true),
            ("AtomGradient/Gemma-4-Chronos-E2B-4bit", "Gemma-4-Chronos-E2B-4bit", "llm", false),
            ("gemma-4-e2b-it-4bit", "Gemma-4-Chronos-E2B-4bit", "llm", false),
            ("AtomGradient/Gemma-4-Chronos-E2B-VLM-4bit", "Gemma-4-Chronos-E2B-VLM-4bit", "llm_vlm", true),
            ("AtomGradient/Gemma-4-Chronos-E4B-4bit", "Gemma-4-Chronos-E4B-4bit", "llm", false),
            ("gemma-4-e4b-it-4bit", "Gemma-4-Chronos-E4B-4bit", "llm", false),
            ("AtomGradient/Gemma-4-Chronos-E4B-VLM-4bit", "Gemma-4-Chronos-E4B-VLM-4bit", "llm_vlm", true),
            ("AtomGradient/Gemma-4-Chronos-26B-A4B-4bit", "Gemma-4-Chronos-26B-A4B-4bit", "llm", false),
            ("gemma-4-26b-a4b-it-4bit", "Gemma-4-Chronos-26B-A4B-4bit", "llm", false),
            ("AtomGradient/Gemma-4-Chronos-26B-A4B-VLM-4bit", "Gemma-4-Chronos-26B-A4B-VLM-4bit", "llm_vlm", true),
            ("AtomGradient/Gemma-4-Chronos-31B-4bit", "Gemma-4-Chronos-31B-4bit", "llm", false),
            ("gemma-4-31b-it-4bit", "Gemma-4-Chronos-31B-4bit", "llm", false),
            ("AtomGradient/Gemma-4-Chronos-31B-VLM-4bit", "Gemma-4-Chronos-31B-VLM-4bit", "llm_vlm", true),
            ("AtomGradient/Qwen3.8-Chronos-27B-8bit", "Qwen3.8-Chronos-27B-8bit", "llm", false),
            ("Qwen3.8-27B-8bit", "Qwen3.8-Chronos-27B-8bit", "llm", false),
            ("AtomGradient/Qwen3.8-Chronos-27B-VLM-8bit", "Qwen3.8-Chronos-27B-VLM-8bit", "llm_vlm", true),
        ] {
            let entry = ChronosModelLoader.catalogEntry(for: inputSlug)
            XCTAssertEqual(entry.modelSlug, expectedSlug)
            XCTAssertEqual(entry.modality, expectedModality)
            XCTAssertEqual(entry.v9rkFilename, ChronosModelLoader.defaultV9rkFilename)
            XCTAssertEqual(
                entry.visionV9rkFilename,
                hasVisionBridge ? ChronosModelLoader.defaultVisionV9rkFilename : nil
            )
        }
        XCTAssertEqual(
            ChronosInferSession.stripGemma4ThoughtChannels("<|channel>thought\n<channel|>晚上十点半。"),
            "晚上十点半。"
        )
        XCTAssertEqual(
            ChronosInferSession.stripGemma4ThoughtChannels("<|channel>thought\nCheck memory slot.\n<channel|>\nBay 3."),
            "Bay 3."
        )
        XCTAssertEqual(
            ChronosInferSession.stripGemma4ThoughtChannels("Plain answer without channel markers."),
            "Plain answer without channel markers."
        )

        // 2. Real staged `0x1c9 VSP1` bridge + `.v9ek` + `Shuhong_5201314` tamper fail-closed + reopen `limit=64` pagination backfill
        let qwen08Dir = try XCTUnwrap(discoverLocalQwen35ModelDir(), "Stage the Qwen 0.8B model and signed bridge")
        let stagingModelsRoot = qwen08Dir.deletingLastPathComponent()
        let qwen2bDir = stagingModelsRoot.appendingPathComponent("Qwen3.5-2B-4bit", isDirectory: true)
        let fm = FileManager.default
        let activeModelDir = fm.fileExists(atPath: qwen2bDir.appendingPathComponent("chronos_coupling.v9rk").path)
            ? qwen2bDir
            : qwen08Dir
        let v9rkURL = activeModelDir.appendingPathComponent("chronos_coupling.v9rk")
        let v9ekURL = stagingModelsRoot.appendingPathComponent("chronos_epistemic_fast_kernel.v9ek")
        XCTAssertTrue(fm.fileExists(atPath: v9rkURL.path))
        XCTAssertTrue(fm.fileExists(atPath: v9ekURL.path))

        let rawRk = try Data(contentsOf: v9rkURL)
        XCTAssertGreaterThan(rawRk.count, 144)
        let flags: UInt32 = rawRk.withUnsafeBytes { ptr in
            ptr.load(fromByteOffset: 8, as: UInt32.self)
        }
        XCTAssertNotEqual(flags & 0x100, 0, "Expected staged 0x100 VSP1 .v9rk bridge")

        let tmpRoot = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_swift_vsp1_\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: tmpRoot, withIntermediateDirectories: true)
        let prevKs = ProcessInfo.processInfo.environment["CHRONOS_KEYSTORE_DIR"]
        setenv("CHRONOS_KEYSTORE_DIR", tmpRoot.appendingPathComponent("keystore", isDirectory: true).path, 1)
        defer {
            if let prevKs = prevKs {
                setenv("CHRONOS_KEYSTORE_DIR", prevKs, 1)
            } else {
                unsetenv("CHRONOS_KEYSTORE_DIR")
            }
            try? fm.removeItem(at: tmpRoot)
        }

        // Flip 1 byte in Shuhong_5201314 issuer stamp and recompute 64B SHA-256 tail -> fail closed (-401)
        var tamperedBody = rawRk.subdata(in: 0..<(rawRk.count - 64))
        tamperedBody[tamperedBody.count - 12] ^= 0x01
        let bodyTempURL = tmpRoot.appendingPathComponent("body.tmp")
        try tamperedBody.write(to: bodyTempURL)
        let newTailHex = try ChronosModelLoader.sha256Hex(ofFile: bodyTempURL.path)
        var tamperedStampedRk = tamperedBody
        tamperedStampedRk.append(Data(newTailHex.utf8))
        let tamperedStampURL = tmpRoot.appendingPathComponent("tampered_stamp.v9rk")
        try tamperedStampedRk.write(to: tamperedStampURL)
        XCTAssertThrowsError(
            try ChronosInferSession(modelPath: activeModelDir.path, v9rkPath: tamperedStampURL.path, maxSeqTokens: 512)
        ) { err in
            XCTAssertEqual((err as NSError).code, -401)
        }

        let stateDir = tmpRoot.appendingPathComponent("vsp1_persist", isDirectory: true).path
        var oidTarget = ""
        var oidSibling = ""

        // Phase A: seed target + sibling + > 64 cold filler records (testing multi-page limit=64 reload backfill), then save & close
        do {
            let brain1 = try ChronosBrain(
                modelPath: activeModelDir.path,
                v9rkPath: v9rkURL.path,
                v9ekPath: v9ekURL.path,
                stateDir: stateDir,
                maxSeqTokens: 512,
                preferMetal: true
            )
            defer { brain1.close() }
            for idx in 0..<68 {
                _ = try brain1.learn.ingestExperienceV2(
                    ExperienceV2(
                        source: "archive_seed",
                        sourceKind: .ownerExplicit,
                        observedAtUtc: String(format: "2026-11-01T00:%02d:%02dZ", idx / 60, idx % 60),
                        topic: "",
                        text: "Archive calibration entry \(idx) records ambient humidity at \(40 + (idx % 30)) percent."
                    )
                )
            }
            let r0 = try brain1.remember(
                "城南旧书店的夜读角每晚九点准时熄灯。",
                topic: "",
                observedAtUtc: "2026-12-01T01:00:00Z"
            )
            let r1 = try brain1.remember(
                "书店对面面馆的手擀面一碗卖十四元。",
                topic: "",
                observedAtUtc: "2026-12-01T02:00:00Z"
            )
            oidTarget = r0.originEventId
            oidSibling = r1.originEventId
            _ = try brain1.save()
        }

        // Phase B: reopen from persisted stateDir (triggers limit=64 paginated refreshTextCache backfill), then ingest revision
        do {
            let brain2 = try ChronosBrain(
                modelPath: activeModelDir.path,
                v9rkPath: v9rkURL.path,
                v9ekPath: v9ekURL.path,
                stateDir: stateDir,
                maxSeqTokens: 512,
                preferMetal: true
            )
            defer { brain2.close() }
            _ = try brain2.remember(
                "老板刚在门玻璃上换了纸条，夏天夜读角延长到晚上十点半再关灯。",
                topic: "",
                observedAtUtc: "2026-12-01T03:00:00Z"
            )
            let tel = try brain2.epistemicTelemetry()
            XCTAssertGreaterThan(tel.tier2LatentArbiterInvocations, 0)
            XCTAssertEqual(tel.tier2GeneratedTextTokens, 0)

            let tel0 = try brain2.epistemicTelemetry(originEventId: oidTarget)
            let tel1 = try brain2.epistemicTelemetry(originEventId: oidSibling)
            let full1 = UInt16((1 << Int(tel1.slotSpanCount)) - 1)
            XCTAssertEqual(tel1.slotActiveSubspanMask, full1, "Sibling slot must stay unoccluded")
            if activeModelDir.lastPathComponent == "Qwen3.5-2B-4bit" {
                let full0 = UInt16((1 << Int(tel0.slotSpanCount)) - 1)
                XCTAssertNotEqual(tel0.slotActiveSubspanMask, full0, "Target slot must be occluded by 0x100 VSP1 revision")
            }
        }
    }
}

#endif
