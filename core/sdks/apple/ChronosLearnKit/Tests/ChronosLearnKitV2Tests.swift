// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

import CryptoKit
import Darwin
import Foundation

@inline(__always)
private func requireTrue(_ condition: @autoclosure () throws -> Bool, _ message: String, line: Int = #line) {
    do {
        if !(try condition()) {
            fputs("ChronosLearnKitV2Tests FAILED at line \(line): \(message)\n", stderr)
            exit(1)
        }
    } catch {
        fputs("ChronosLearnKitV2Tests FAILED at line \(line): \(message) (threw \(error))\n", stderr)
        exit(1)
    }
}

private func buildSignedV9rkData(dEm: Int32) -> Data {
    var body = Data()
    func appendLE<T: FixedWidthInteger>(_ val: T) {
        var le = val.littleEndian
        withUnsafeBytes(of: &le) { body.append(contentsOf: $0) }
    }
    func appendFloats(_ arr: [Float]) {
        arr.withUnsafeBytes { body.append(contentsOf: $0) }
    }
    let dem = Int(dEm)
    let dSem = 192
    let dRole = 128
    appendLE(UInt32(0x4B52_3956))
    appendLE(UInt32(1))
    appendLE(UInt32(1))
    appendLE(dEm)
    appendLE(Int32(256))
    appendLE(Int32(dRole))
    appendLE(Int32(dSem))
    appendLE(Int32(24))
    body.append(Data(repeating: 0, count: 32))
    appendFloats([Float](repeating: 0.0, count: dem))
    appendFloats([Float](repeating: 0.0, count: dem))
    appendFloats([Float](repeating: 0.0, count: dSem * dem))
    var wSemHm = [Float](repeating: 0.0, count: dSem * dem)
    for i in 0..<min(dSem, dem) { wSemHm[i * dem + i] = 1.0 }
    appendFloats(wSemHm)
    appendFloats([Float](repeating: 0.0, count: dSem))
    appendFloats([Float](repeating: 0.0, count: dRole * dem))
    var wHm = [Float](repeating: 0.0, count: dRole * dem)
    for r in 0..<min(dRole, dem) { wHm[r * dem + r] = 1.0 }
    appendFloats(wHm)
    appendFloats([Float](repeating: 1.0, count: dRole))
    appendFloats([Float](repeating: 0.0, count: dRole))
    appendFloats([Float](repeating: 0.0, count: 66_820))
    appendFloats([Float](repeating: 1.0, count: dRole))
    appendFloats([Float](repeating: 0.0, count: 123_588))
    appendFloats([0.85, 0.85, 0.65, 0.0, 0.0, 0.0])
    body.append(Data("Shuhong_5201314\0".utf8))
    let hexTail = SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()
    body.append(Data(hexTail.utf8))
    return body
}

private func makeUnitVector(_ dim: Int, primary: Int, secondary: Int) -> [Float] {
    var vec = [Float](repeating: 0.0, count: dim)
    let p = ((primary % dim) + dim) % dim
    let s = ((secondary % dim) + dim) % dim
    if p == s {
        vec[p] = 1.0
    } else {
        vec[p] = 0.8
        vec[s] = 0.6
    }
    return vec
}

@main
struct ChronosLearnKitV2Tests {
    static func main() throws {
        requireTrue(ChronosLearnSession.abiVersion == 1, "abiVersion must remain 1 for v1 binary compatibility")
        requireTrue(ChronosLearnSession.abiV2Version == 2, "abiV2Version must equal 2")

        let stdProfile = try ChronosLearnSession.resolveTierProfile(.standard)
        requireTrue(!stdProfile.binarySchemaCoupled, "tier profile must remain decoupled from binary schema")
        requireTrue(stdProfile.dModel == 256, "standard tier dModel == 256")

        let fm = FileManager.default
        let rootTmp = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            .appendingPathComponent("chronos_learn_kit_v2_\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: rootTmp, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: rootTmp) }

        // 1. Paged cold config, structured anti-bleed capsule format, single-track .v9rk bridge, and ExperienceV2 (zero-key default init)
        let ksRoot = rootTmp.appendingPathComponent("keystore_main", isDirectory: true)
        try fm.createDirectory(at: ksRoot, withIntermediateDirectories: true)
        setenv("CHRONOS_KEYSTORE_DIR", ksRoot.path, 1)
        unsetenv("CHRONOS_MASTER_KEY")

        let session = try ChronosLearnSession(tier: .standard)
        defer { session.close() }

        try session.configureColdPaging(enabled: true, maxLruPages: 32, resetCounters: true)
        let paging0 = try session.getColdPagingStats()
        requireTrue(!paging0.pagedMounted, "fresh in-memory session has not mounted a disk V9CX bundle yet")
        requireTrue(paging0.totalPages == 0, "fresh in-memory session starts with 0 mounted disk pages")

        try session.setCapsuleFormat(.structuredAntiBleed)

        let dMod = 256
        let rkURL = rootTmp.appendingPathComponent("chronos_coupling.v9rk")
        let savedRkURL = rootTmp.appendingPathComponent("chronos_coupling_saved.v9rk")
        try buildSignedV9rkData(dEm: Int32(dMod)).write(to: rkURL)
        try session.loadV9rkBridge(path: rkURL.path)
        try session.saveV9rkBridge(path: savedRkURL.path)
        try session.loadV9rkBridge(path: savedRkURL.path)
        let infoAfterBridge = try session.info()
        requireTrue(infoAfterBridge.hasV9rkBridge && infoAfterBridge.v9rkDem == 256, "single-track v9rk bridge active")

        // Fail-closed Swift hidden buffer length guard
        var caughtShortHidden = false
        do {
            _ = try session.ingestExperience(
                ExperienceV2(
                    source: "sensor_alpha",
                    sourceKind: .ownerExplicit,
                    observedAtUtc: "2026-06-01T10:00:00Z",
                    topic: "manifold channel alpha",
                    text: "The cobalt beacon has frequency set to stabilized.",
                    dHidden: 256,
                    nTok: 1,
                    e0Hidden: [1.0, 0.0],
                    hmHidden: [1.0, 0.0]
                )
            )
        } catch let err as NSError {
            caughtShortHidden = (err.code == -22)
        }
        requireTrue(caughtShortHidden, "undersized hidden state buffer must fail closed with -22")

        let e0Alpha = makeUnitVector(dMod, primary: 7, secondary: 19)
        let hmAlpha = makeUnitVector(dMod, primary: 11, secondary: 23)
        let ingDomain = try session.ingestExperience(
            ExperienceV2(
                source: "owner_primary",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-01T10:01:00Z",
                topic: "cobalt beacon status",
                text: "The cobalt beacon has frequency set to stabilized.",
                observationKind: .stateHead,
                spatialScope: .domainWide,
                spatialLocus: "sector_north",
                validTtlSec: 7200,
                outcomeStatus: .succeeded,
                eventStartUtc: "2026-06-01T10:01:00Z",
                dHidden: 256,
                nTok: 1,
                e0Hidden: e0Alpha,
                hmHidden: hmAlpha
            )
        )
        requireTrue(!ingDomain.originEventId.isEmpty, "v2 ingest must return canonical originEventId")

        // 1B. LOCAL_FOV spatial occlusion barrier preserves global DOMAIN_WIDE belief
        let ingLocalFov = try session.ingestExperienceV2(
            ExperienceV2(
                source: "wearable_cam",
                sourceKind: .passiveObserve,
                observedAtUtc: "2026-06-01T10:02:00Z",
                topic: "cobalt beacon occlusion",
                text: "Cobalt beacon occluded behind gantry in wrist camera local FOV.",
                observationKind: .stateHead,
                spatialScope: .localFov,
                spatialLocus: "fov_wrist_01",
                epistemicPrecision: 0.65,
                modality: "vision"
            )
        )
        requireTrue(!ingLocalFov.originEventId.isEmpty, "LOCAL_FOV occlusion ingest must succeed")

        // 1C. Plane A1 text-only bitemporal BOUNDED_WINDOW + PENDING_TELEMETRY for lazy re-embedding
        let ingPlaneA1 = try session.ingestExperienceV2(
            ExperienceV2(
                source: "owner_primary",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-01T10:02:30Z",
                topic: "silver pendulum window",
                text: "The silver pendulum reports elevation as suspended during calibration window.",
                observationKind: .boundedWindow,
                spatialScope: .domainWide,
                spatialLocus: "sector_east",
                validTtlSec: 1800,
                outcomeStatus: .pendingTelemetry,
                ingestedAtUtc: "2026-06-01T10:02:31Z",
                eventStartUtc: "2026-06-01T10:02:00Z",
                eventEndUtc: "2026-06-01T10:32:00Z",
                modality: "telemetry"
            )
        )
        requireTrue(!ingPlaneA1.originEventId.isEmpty, "Plane A1 bitemporal PENDING_TELEMETRY ingest must succeed")

        let routeV2 = try session.routeReadoutV2(
            query: "What is the current frequency of the cobalt beacon?",
            options: ChronosLearnRouteOptions(
                routeMode: .auto,
                maxSlots: 4,
                neighborHops: 1,
                validAtIso: "2026-06-01T10:05:00Z",
                dHidden: 256,
                queryNTok: 1,
                queryE0Hidden: e0Alpha,
                queryHmHidden: hmAlpha
            ),
            includeCleanChat: true,
            maxSlotsOut: 8
        )
        requireTrue(routeV2.routedSlotCount >= 1, "routeReadoutV2 must route cobalt beacon slot")
        requireTrue(routeV2.capsule.contains("[RECORD |"), "structuredAntiBleed (=3) must emit [RECORD | ...] delimiter")
        requireTrue(
            routeV2.slots.contains(where: { $0.originEventId == ingDomain.originEventId }),
            "routed slots must carry canonical originEventId matching ingest receipt"
        )

        // 2. Plane A1 -> Plane A2 bounded lazy re-embedding via Swift closure trampoline
        var callbackInvocations = 0
        let reembedOut = try session.replayReembed(
            maxReembedRecords: 16,
            callbackDVec: 256,
            nowUtcIso: "2026-06-01T10:10:00Z",
            idlePhaseLevel: 1
        ) { items, dVec in
            callbackInvocations += 1
            let dim = Int(dVec)
            var e0Batch = [Float](repeating: 0.0, count: items.count * dim)
            var hmBatch = [Float](repeating: 0.0, count: items.count * dim)
            for (idx, item) in items.enumerated() {
                let seed = item.originEventId.utf8.reduce(0) { ($0 &* 31 &+ Int($1)) & 0x7FFF }
                let u0 = makeUnitVector(dim, primary: seed + 3, secondary: seed + 17)
                let um = makeUnitVector(dim, primary: seed + 5, secondary: seed + 29)
                e0Batch.replaceSubrange((idx * dim)..<((idx + 1) * dim), with: u0)
                hmBatch.replaceSubrange((idx * dim)..<((idx + 1) * dim), with: um)
            }
            return (e0: e0Batch, hm: hmBatch)
        }
        requireTrue(callbackInvocations >= 1, "replayReembed closure must be invoked for Plane A1 record")
        requireTrue(
            reembedOut.upgradedHotCount + reembedOut.upgradedColdCount >= 1 && reembedOut.remainingPlaneA1Count == 0,
            "Plane A1 record must upgrade cleanly to Plane A2"
        )

        // 3. Federated `world × self` routing & fail-closed owner-key isolation
        var sameHandleRejected = false
        do {
            _ = try ChronosLearnSession.routeFederated(
                worldSession: session,
                selfSession: session,
                query: "What is the current frequency of the cobalt beacon?"
            )
        } catch let err as NSError {
            sameHandleRejected = (err.code == -403)
        }
        requireTrue(sameHandleRejected, "routeFederated with identical world/self handle must fail closed with -403")

        let worldExplicit = try ChronosLearnSession(ownerKey: "apple_swift_v2_world_owner_key_01")
        defer { worldExplicit.close() }
        let dupKeySession = try ChronosLearnSession(ownerKey: "apple_swift_v2_world_owner_key_01")
        defer { dupKeySession.close() }

        var sameKeyRejected = false
        do {
            _ = try worldExplicit.routeFederated(
                selfSession: dupKeySession,
                query: "What is the current frequency of the cobalt beacon?"
            )
        } catch let err as NSError {
            sameKeyRejected = (err.code == -403)
        }
        requireTrue(sameKeyRejected, "routeFederated with identical ownerKey must fail closed with -403")

        let selfSession = try ChronosLearnSession()
        defer { selfSession.close() }

        _ = try session.ingestExperience(
            ExperienceV2(
                source: "world_telemetry",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-01T10:11:00Z",
                topic: "actuator_limit",
                text: "Actuator joint alpha external telemetry reports default torque limit 45 units.",
                observationKind: .stateHead,
                spatialScope: .domainWide,
                spatialLocus: "actuator_joint_alpha",
                epistemicPrecision: 0.72,
                modality: "telemetry"
            )
        )
        _ = try selfSession.ingestExperience(
            ExperienceV2(
                source: "self:safety_governor",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-01T10:12:00Z",
                topic: "actuator_limit",
                text: "Actuator joint alpha subject safety governor enforces torque limit 18 units under thermal load.",
                observationKind: .stateHead,
                spatialScope: .localFov,
                spatialLocus: "actuator_joint_alpha",
                epistemicPrecision: 0.98,
                modality: "proprioception"
            )
        )
        let fedOut = try session.routeFederated(
            selfSession: selfSession,
            query: "What is the actuator joint alpha torque limit?",
            options: ChronosLearnRouteOptions(
                routeMode: .coldAllowed,
                maxSlots: 4,
                validAtIso: "2026-06-01T10:15:00Z"
            )
        )
        requireTrue(
            fedOut.routedSlotCount >= 2 && fedOut.worldSlotCount >= 1 && fedOut.selfSlotCount >= 1,
            "federated world x self routing must combine world and self slots"
        )
        requireTrue(fedOut.selfOverrideActive, "federated self:safety_governor locus override must set selfOverrideActive == true")
        requireTrue(
            fedOut.slots.contains(where: { $0.federatedOrigin == .world })
                && fedOut.slots.contains(where: { $0.federatedOrigin == .selfDomain }),
            "federated slots must tag .world and .selfDomain origins"
        )

        // 4. Sparse V9HX v2 persistence, RTBF `purgeRecords` (32 B HMAC tombstone), and commutative `mergeRetainedBranch`
        let sharedOwnerKey = "apple_swift_v2_sync_merge_owner_key"
        let dirA = rootTmp.appendingPathComponent("dev_a", isDirectory: true).path
        let dirB = rootTmp.appendingPathComponent("dev_b", isDirectory: true).path
        let dirAB = rootTmp.appendingPathComponent("merged_ab", isDirectory: true).path
        let dirBA = rootTmp.appendingPathComponent("merged_ba", isDirectory: true).path

        let devA = try ChronosLearnSession(ownerKey: sharedOwnerKey)
        defer { devA.close() }
        try devA.configureColdPaging(enabled: true, maxLruPages: 16, resetCounters: true)

        _ = try devA.ingestExperience(
            ExperienceV2(
                source: "owner_primary",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-02T08:00:00Z",
                topic: "shared anchor",
                text: "The amber prism has polarity set to dormant."
            )
        )
        let baseKeep = try devA.ingestExperience(
            ExperienceV2(
                source: "owner_primary",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-02T08:00:30Z",
                topic: "shared anchor",
                text: "The amber prism has polarity set to calibrated."
            )
        )
        let basePurgeTarget = try devA.ingestExperience(
            ExperienceV2(
                source: "owner_primary",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-02T08:01:00Z",
                topic: "ephemeral secret",
                text: "The obsidian cipher has alignment set to inverted."
            )
        )
        let baseSaved = try devA.saveGeneration(stateDir: dirA, generationId: 1)
        requireTrue(
            baseSaved.hotBytes >= 65536 && baseSaved.hotBytes <= 327680 && (baseSaved.hotBytes % 65536) == 0,
            "sparse V9HX v2 hot bundle must be 64 KiB aligned without 3.10 MiB floor, got \(baseSaved.hotBytes)"
        )

        // Clone gen 1 to offline Device B before Device A purges `basePurgeTarget`
        try fm.copyItem(atPath: dirA, toPath: dirB)
        let devB = try ChronosLearnSession(ownerKey: sharedOwnerKey)
        defer { devB.close() }
        try devB.configureColdPaging(enabled: true, maxLruPages: 16, resetCounters: true)
        _ = try devB.loadGeneration(stateDir: dirB, allowRollback: false)
        let pagingMounted = try devB.getColdPagingStats()
        requireTrue(pagingMounted.pagedEnabled, "mounted V9CX v2 bundle must report pagedEnabled == true")
        requireTrue(pagingMounted.pagedMounted, "mounted V9CX v2 bundle must report pagedMounted == true")
        requireTrue(pagingMounted.totalPages >= 1, "mounted V9CX v2 bundle with cold history must have >= 1 16 KiB data page")
        requireTrue(pagingMounted.residentDirEntries >= 1, "mounted V9CX v2 bundle must track >= 1 resident 24 B directory entry")
        requireTrue(pagingMounted.preadPageDecrypts == 0, "V9CX v2 mount must perform 0 data-page pread decrypts")
        requireTrue(pagingMounted.fullColdRecordsUnpacked == 0, "V9CX v2 mount must unpack 0 full cold records")
        _ = try devB.ingestExperience(
            ExperienceV2(
                source: "device_b",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-02T08:10:00Z",
                topic: "branch observation",
                text: "The emerald turbine has tension set to amplified."
            )
        )
        _ = try devB.saveGeneration(stateDir: dirB, generationId: 2)

        // Device A adds its own observation and physically purges `basePurgeTarget` with a 32 B HMAC tombstone
        _ = try devA.ingestExperience(
            ExperienceV2(
                source: "device_a",
                sourceKind: .ownerExplicit,
                observedAtUtc: "2026-06-02T08:09:00Z",
                topic: "head observation",
                text: "The lunar chronometer has resonance set to oscillating."
            )
        )
        let purgeOut = try devA.purgeRecords(
            originEventId: basePurgeTarget.originEventId,
            recordTombstones: true,
            pruneUnleasedOldGenerations: true,
            stateDir: dirA
        )
        requireTrue(purgeOut.purgedHotSlots >= 1, "purgeRecords must wipe targeted hot slot")
        requireTrue(purgeOut.tombstonesRecorded >= 1, "purgeRecords must record 32 B HMAC tombstone")
        requireTrue(purgeOut.committedGenerationId >= 2, "purgeRecords with stateDir must commit fresh generation")

        // Commutative offline retained_branch merge: Merge(A, B) == Merge(B, A) with 0 resurrection
        let mergerAB = try ChronosLearnSession(ownerKey: sharedOwnerKey)
        defer { mergerAB.close() }
        let mergedAB = try mergerAB.mergeRetainedBranch(
            headStateDir: dirA,
            branchStateDir: dirB,
            targetMergedStateDir: dirAB
        )

        let mergerBA = try ChronosLearnSession(ownerKey: sharedOwnerKey)
        defer { mergerBA.close() }
        let mergedBA = try mergerBA.mergeRetainedBranch(
            headStateDir: dirB,
            branchStateDir: dirA,
            targetMergedStateDir: dirBA
        )

        requireTrue(mergedAB.tombstoneSuppressedCount >= 1, "retained_branch merge must suppress tombstoned record (0 resurrection)")
        requireTrue(mergedAB.dedupedEventCount >= 1, "retained_branch merge must deduplicate shared baseKeep event")
        requireTrue(
            mergedAB.hotCognitiveDigest == mergedBA.hotCognitiveDigest
                && mergedAB.coldRecordsDigest == mergedBA.coldRecordsDigest,
            "Merge(A, B) and Merge(B, A) must yield identical hot and cold cognitive digests"
        )
        let introspectMerged = try mergerAB.introspect(includeCold: true, limit: 32)
        requireTrue(introspectMerged.contains(baseKeep.originEventId), "surviving shared event preserved after merge")
        requireTrue(!introspectMerged.contains(basePurgeTarget.originEventId), "purged event must never resurrect after merge")

        // 5. Sovereign Zero-Config Vault, Legacy `.chronos_owner_key` Migration, Raw-Copy -403, and Portable Bundles
        let ksHostA = rootTmp.appendingPathComponent("ks_host_a", isDirectory: true)
        let ksHostB = rootTmp.appendingPathComponent("ks_host_b", isDirectory: true)
        let ksHostC = rootTmp.appendingPathComponent("ks_host_c", isDirectory: true)
        setenv("CHRONOS_KEYSTORE_DIR", ksHostA.path, 1)

        // 5a. Zero-key ChronosMemory(stateDir:) persistence across reopen + directory rename + dirty flush on exportBundle
        let zeroDirURL = rootTmp.appendingPathComponent("zero_mem_a", isDirectory: true)
        do {
            let memA = try ChronosMemory(stateDir: zeroDirURL.path)
            defer { memA.close() }
            requireTrue(
                fm.fileExists(atPath: zeroDirURL.appendingPathComponent("vault.json").path),
                "zero-key ChronosMemory must initialize state_dir/vault.json"
            )
            requireTrue(
                !fm.fileExists(atPath: zeroDirURL.appendingPathComponent(".chronos_owner_key").path),
                "ChronosMemory must never write .chronos_owner_key inside state_dir"
            )
            _ = try memA.remember("Titanium airlock seal code is 7742.", topic: "airlock_seal", observedAtUtc: "2026-12-11T09:00:00Z")
            _ = try memA.save()
        }

        let renamedDirURL = rootTmp.appendingPathComponent("zero_mem_a_renamed", isDirectory: true)
        try fm.moveItem(at: zeroDirURL, to: renamedDirURL)

        let peerPubkeyB = try ChronosMemory.devicePublicKey(keystoreDir: ksHostB)
        requireTrue(peerPubkeyB.hasPrefix("chrpk1_"), "devicePublicKey must return chrpk1_ X25519 token")
        requireTrue(
            try ChronosMemory.devicePublicKey(keystoreDir: ksHostB) == peerPubkeyB,
            "devicePublicKey must be idempotent for the same keystore"
        )

        let passBundleURL = rootTmp.appendingPathComponent("airlock_pass.chronos-bundle")
        let peerBundleURL = rootTmp.appendingPathComponent("airlock_peer.chronos-bundle")
        do {
            let reopenedA = try ChronosMemory(stateDir: renamedDirURL.path)
            defer { reopenedA.close() }
            let ans1 = try reopenedA.ask("What is the titanium airlock seal code?")
            requireTrue(ans1.capsule.contains("7742"), "zero-key ChronosMemory must decrypt across reopen and directory rename")

            // Uncommitted remember() after prior save() must be flushed automatically before exportBundle
            _ = try reopenedA.remember("Backup oxygen reserve pressure is 295 bar.", topic: "oxygen_reserve", observedAtUtc: "2026-12-11T09:05:00Z")
            try reopenedA.exportBundle(to: passBundleURL, passphrase: "swift-portable-passphrase")
            try reopenedA.exportBundle(to: peerBundleURL, peerPubkey: peerPubkeyB)
        }

        // 5b. Pure in-memory ChronosMemory() -> save(stateDir:) promotion -> zero-key reopen
        let ramPromotedURL = rootTmp.appendingPathComponent("ram_promoted", isDirectory: true)
        do {
            let ramMem = try ChronosMemory()
            defer { ramMem.close() }
            _ = try ramMem.remember("Gyroscope drift bias is 14 micro-rad.", topic: "gyro_bias", observedAtUtc: "2026-12-11T09:10:00Z")
            _ = try ramMem.save(stateDir: ramPromotedURL.path)
        }
        do {
            let ramReopened = try ChronosMemory(stateDir: ramPromotedURL.path)
            defer { ramReopened.close() }
            let ramAns = try ramReopened.ask("What is the gyroscope drift bias?")
            requireTrue(ramAns.capsule.contains("14 micro-rad"), "pure-RAM session promoted via save(stateDir:) must reopen with zero keys")
        }

        // 5c. Legacy `.chronos_owner_key` migration into local keystore + vault.json (unlinking `.chronos_owner_key`)
        let legacyDirURL = rootTmp.appendingPathComponent("legacy_dotfile_mem", isDirectory: true)
        let legacySecret = "legacy_swift_owner_key_hex_0123456789abcdef0123456789abcdef"
        do {
            let legacyWriter = try ChronosMemory(stateDir: legacyDirURL.path, ownerKey: legacySecret)
            defer { legacyWriter.close() }
            _ = try legacyWriter.remember("Legacy dome azimuth lock is 128 degrees.", topic: "legacy_dome", observedAtUtc: "2026-12-11T09:15:00Z")
            _ = try legacyWriter.save()
        }
        try Data((legacySecret + "\n").utf8).write(to: legacyDirURL.appendingPathComponent(".chronos_owner_key"))
        do {
            let migrated = try ChronosMemory(stateDir: legacyDirURL.path)
            defer { migrated.close() }
            requireTrue(
                !fm.fileExists(atPath: legacyDirURL.appendingPathComponent(".chronos_owner_key").path),
                "legacy .chronos_owner_key must be unlinked after migration"
            )
            requireTrue(
                fm.fileExists(atPath: legacyDirURL.appendingPathComponent("vault.json").path),
                "legacy migration must create state_dir/vault.json"
            )
            let migAns = try migrated.ask("What is the legacy dome azimuth lock?")
            requireTrue(migAns.capsule.contains("128 degrees"), "migrated legacy .chronos_owner_key store must decrypt cleanly with zero keys")
        }

        // 5d. Raw copy to empty keystore (Host B) must fail closed with -403 and migration guidance
        let rawCopyURL = rootTmp.appendingPathComponent("raw_copy_host_b", isDirectory: true)
        try fm.copyItem(at: renamedDirURL, to: rawCopyURL)
        setenv("CHRONOS_KEYSTORE_DIR", ksHostB.path, 1)
        var rawCopyCode = 0
        var rawCopyMsg = ""
        do {
            let shouldFail = try ChronosMemory(stateDir: rawCopyURL.path)
            shouldFail.close()
        } catch let err as NSError {
            rawCopyCode = err.code
            rawCopyMsg = err.localizedDescription
        }
        requireTrue(rawCopyCode == -403, "raw state_dir copy without keystore key must fail closed with -403 (got \(rawCopyCode))")
        requireTrue(
            rawCopyMsg.contains("export_bundle") && rawCopyMsg.contains("import_bundle"),
            "raw copy -403 error must guide user to export_bundle / import_bundle (got: \(rawCopyMsg))"
        )

        // 5e. Passphrase import on Host C (wrong passphrase -> -403; right passphrase -> zero-key reopen PASS)
        setenv("CHRONOS_KEYSTORE_DIR", ksHostC.path, 1)
        let importedPassURL = rootTmp.appendingPathComponent("imported_pass_c", isDirectory: true)
        var wrongPassCode = 0
        do {
            _ = try ChronosMemory.importBundle(from: passBundleURL, stateDir: importedPassURL, passphrase: "wrong-passphrase")
        } catch let err as NSError {
            wrongPassCode = err.code
        }
        requireTrue(wrongPassCode == -403, "wrong passphrase importBundle must fail closed with -403")

        let passReceipt = try ChronosMemory.importBundle(
            from: passBundleURL,
            stateDir: importedPassURL,
            passphrase: "swift-portable-passphrase"
        )
        requireTrue(passReceipt.generationId >= 2, "imported bundle must preserve flushed generation >= 2")
        do {
            let memC = try ChronosMemory(stateDir: importedPassURL.path)
            defer { memC.close() }
            requireTrue((try memC.ask("What is the titanium airlock seal code?")).capsule.contains("7742"), "imported passphrase bundle must recall initial fact")
            requireTrue((try memC.ask("What is the backup oxygen reserve pressure?")).capsule.contains("295 bar"), "imported passphrase bundle must recall flushed dirty fact")
        }

        // 5f. Device X25519 import: Host C (wrong device) -> -403; Host B (recipient device) -> zero-passphrase PASS
        _ = try ChronosMemory.devicePublicKey(keystoreDir: ksHostC)
        var wrongDevCode = 0
        do {
            _ = try ChronosMemory.importBundle(
                from: peerBundleURL,
                stateDir: rootTmp.appendingPathComponent("wrong_dev_c", isDirectory: true),
                keystoreDir: ksHostC
            )
        } catch let err as NSError {
            wrongDevCode = err.code
        }
        requireTrue(wrongDevCode == -403, "non-recipient device X25519 importBundle must fail closed with -403")

        setenv("CHRONOS_KEYSTORE_DIR", ksHostB.path, 1)
        let importedPeerURL = rootTmp.appendingPathComponent("imported_peer_b", isDirectory: true)
        let peerReceipt = try ChronosMemory.importBundle(from: peerBundleURL, stateDir: importedPeerURL)
        requireTrue(peerReceipt.generationId >= 2, "X25519 peer importBundle must succeed with zero passphrase")
        do {
            let memB = try ChronosMemory(stateDir: importedPeerURL.path)
            defer { memB.close() }
            requireTrue((try memB.ask("What is the titanium airlock seal code?")).capsule.contains("7742"), "X25519 peer imported memory must recall initial fact")
            requireTrue((try memB.ask("What is the backup oxygen reserve pressure?")).capsule.contains("295 bar"), "X25519 peer imported memory must recall flushed dirty fact")
        }

        print("ChronosLearnKitV2Tests PASS (42-symbol v2 ABI, sovereign zero-config vault, portable bundles, anti-bleed=3, paged V9CX, v9rk coupling, federated world x self, replayReembed, RTBF purge, commutative merge)")
    }
}
