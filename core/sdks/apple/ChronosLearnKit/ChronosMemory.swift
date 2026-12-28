// SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if canImport(ChronosLearnC)
import ChronosLearnC
#endif
import Darwin
import Foundation
import Security

public struct ChronosMemoryAnswer: Sendable, Equatable {
    public let text: String
    public let capsule: String
    public let cleanChat: String
    public let routedSlotCount: Int32
    public let zeroGateActive: Bool
    public let capsuleFormat: Int32
    public let slots: [ChronosLearnRoutedSlot]
    public let capsuleSha256: String
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

/// 5-Line Minimal High-Level Continual-Learning Facade (`M5`, `macOS` / `iOS` / `watchOS`).
///
/// Standalone `~1.5 MiB` pure learning engine (`ChronosLearnKit`, zero inference dependency).
/// Defaults to `capsuleFormat = .structuredAntiBleed` (`3`, `CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED`),
/// manages sovereign AEAD vault keys automatically (`vault.json` + Data Protection Keychain / `~/.chronos/keys`),
/// and supports 3-line external LLM integration (OpenAI / Claude / Ollama / `llama.cpp` closure):
/// ```swift
/// let mem = try ChronosMemory(stateDir: "./mem")
/// try mem.remember("Lab-7 freezer calibration code is 8419.")
/// let ans = try mem.ask("What is the Lab-7 freezer code?") { cap, q in myExternalLLM(cap, q) }
/// ```
public final class ChronosMemory: @unchecked Sendable {
    public typealias ExternalLLMHandler = @Sendable (String, String) throws -> String

    private static let vaultSchema = "chronos.vault.v1"
    private static let keychainService = "com.atomgradient.chronos.vault.v1"

    public let session: ChronosLearnSession
    public let stateDir: String?
    public let capsuleFormat: ChronosLearnCapsuleFormat

    private let lock = NSRecursiveLock()
    private var externalLLM: ExternalLLMHandler?
    private var nextGenerationId: Int32 = 1
    private var hasUncommittedWrites: Bool = false
    private let autoSave: Bool

    public init(
        stateDir: String? = nil,
        ownerKey: String? = nil,
        tier: ChronosLearnTier = .standard,
        v9rkPath: String? = nil,
        v9ekPath: String? = nil,
        capsuleFormat: ChronosLearnCapsuleFormat = .structuredAntiBleed,
        autoSave: Bool = false,
        externalLLM: ExternalLLMHandler? = nil
    ) throws {
        let resolvedOwnerKey = try Self.resolveOrPersistOwnerKey(explicitKey: ownerKey, stateDir: stateDir)
        let learnSession = try ChronosLearnSession(
            ownerKey: resolvedOwnerKey,
            tier: tier,
            stateDir: stateDir,
            v9rkPath: v9rkPath
        )
        do {
            if let ek = v9ekPath, !ek.isEmpty {
                try learnSession.loadV9ekFastKernel(path: ek)
            }
            try learnSession.configureColdPaging(enabled: true, maxLruPages: 32, resetCounters: false)
            try learnSession.setCapsuleFormat(capsuleFormat)
            var nextGen: Int32 = 1
            if let dir = stateDir, !dir.isEmpty, Self.hasPersistedGeneration(in: dir) {
                let loaded = try learnSession.loadGeneration(stateDir: dir, allowRollback: true)
                nextGen = max(1, loaded.generationId + 1)
            }
            self.session = learnSession
            self.stateDir = stateDir
            self.capsuleFormat = capsuleFormat
            self.autoSave = autoSave
            self.externalLLM = externalLLM
            self.nextGenerationId = nextGen
            self.hasUncommittedWrites = false
        } catch {
            learnSession.close()
            throw error
        }
    }

    public func close() {
        session.close()
    }

    public func loadV9ekFastKernel(path: String) throws {
        try session.loadV9ekFastKernel(path: path)
    }

    public func queryUnresolvedConflicts(
        nowUtcMs: Int64 = -1,
        disturbLambda: Float = 0.08,
        limit: Int32 = 32,
        offset: Int32 = 0
    ) throws -> (total: Int32, items: [ChronosLearnUnresolvedConflict]) {
        try session.queryUnresolvedConflicts(
            nowUtcMs: nowUtcMs,
            disturbLambda: disturbLambda,
            limit: limit,
            offset: offset
        )
    }

    public func epistemicTelemetry(originEventId: String? = nil) throws -> ChronosLearnEpistemicTelemetry {
        try session.epistemicTelemetry(originEventId: originEventId)
    }

    /// Gets or creates this device's sovereign `X25519` public key token (`chrpk1_<43-char-base64url>`).
    public static func devicePublicKey(keystoreDir: URL? = nil) throws -> String {
        try ChronosLearnSession.devicePublicKey(keystoreDir: keystoreDir?.path)
    }

    /// Exports encrypted `H/C` cognition and AEAD-wrapped vault key into a portable bundle file
    /// (`passphrase` or `peerPubkey`, zero raw-key exposure).
    public func exportBundle(
        to bundleURL: URL,
        passphrase: String? = nil,
        peerPubkey: String? = nil
    ) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: bundleURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        let activeDir: String? = {
            if let dir = stateDir, !dir.isEmpty {
                return dir
            }
            return nil
        }()
        if let dir = activeDir {
            let shouldFlush: Bool = {
                lock.lock()
                defer { lock.unlock() }
                return hasUncommittedWrites && Self.hasPersistedGeneration(in: dir)
            }()
            if shouldFlush {
                _ = try save(stateDir: dir)
            }
        }
        try session.exportBundle(
            stateDir: activeDir,
            to: bundleURL.path,
            passphrase: passphrase,
            recipientDevicePubkey: peerPubkey
        )
        if activeDir != nil {
            let committedGen = (try? session.info().currentGenerationId) ?? 0
            lock.lock()
            if committedGen > 0 {
                nextGenerationId = max(nextGenerationId, committedGen + 1)
            }
            hasUncommittedWrites = false
            lock.unlock()
        }
    }

    /// Unwraps and installs a portable bundle into `stateDir` and the local keystore / Data Protection Keychain.
    @discardableResult
    public static func importBundle(
        from bundleURL: URL,
        stateDir: URL,
        passphrase: String? = nil,
        keystoreDir: URL? = nil
    ) throws -> ChronosLearnPersistenceOutcome {
        let env = ProcessInfo.processInfo.environment
        let hasMasterKey = !(env["CHRONOS_MASTER_KEY"] ?? "").isEmpty
        if keystoreDir == nil && !hasMasterKey && isDataProtectionKeychainEntitled() {
            let fm = FileManager.default
            let tempKs = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
                .appendingPathComponent("chronos_dpkc_import_\(UUID().uuidString)", isDirectory: true)
            try fm.createDirectory(at: tempKs, withIntermediateDirectories: true)
            _ = Darwin.chmod(tempKs.path, 0o700)
            defer { zeroWipeAndRemoveDirectory(tempKs) }

            let defaultKs = resolveLocalKeystoreDirectory()
            let devIdSrc = defaultKs.appendingPathComponent("device_identity_x25519.key")
            if fm.fileExists(atPath: devIdSrc.path) {
                let devIdDst = tempKs.appendingPathComponent("device_identity_x25519.key")
                try? fm.copyItem(at: devIdSrc, to: devIdDst)
                _ = Darwin.chmod(devIdDst.path, 0o600)
            }

            let receipt = try ChronosLearnSession.importBundle(
                from: bundleURL.path,
                to: stateDir.path,
                passphrase: passphrase,
                keystoreDir: tempKs.path
            )
            let vaultId = try readVaultIdFromFile(stateDir.appendingPathComponent("vault.json"))
            let stagedKeyFile = tempKs.appendingPathComponent("\(vaultId).key")
            let unwrappedKey = try String(contentsOf: stagedKeyFile, encoding: .utf8)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            guard !unwrappedKey.isEmpty else {
                throw makeVaultError(code: -403, message: "Imported portable bundle produced an empty vault key")
            }
            let kcStatus = saveKeychainSecret(account: vaultId, secret: unwrappedKey)
            if kcStatus == errSecMissingEntitlement {
                try writeLocalKeystoreKey(keystoreDir: defaultKs, vaultId: vaultId, secret: unwrappedKey, allowReplace: true)
            } else if kcStatus != errSecSuccess {
                throw makeVaultError(
                    code: -403,
                    message: "Failed to store imported vault key in Data Protection Keychain (OSStatus=\(kcStatus))"
                )
            }
            return receipt
        }

        return try ChronosLearnSession.importBundle(
            from: bundleURL.path,
            to: stateDir.path,
            passphrase: passphrase,
            keystoreDir: keystoreDir?.path
        )
    }

    /// Binds or replaces an external LLM callback `(routedCapsule, question) throws -> answer`.
    public func bindExternalLLM(_ handler: ExternalLLMHandler?) {
        lock.lock()
        defer { lock.unlock() }
        self.externalLLM = handler
    }

    /// Ingests an observation or experience into Hot `H` / paged Cold `C`.
    @discardableResult
    public func remember(
        _ text: String,
        topic: String = "general",
        source: String = "owner",
        sourceKind: ChronosLearnSource = .ownerExplicit,
        observedAtUtc: String = "NOW",
        observationKind: ChronosLearnObservationKind = .stateHead,
        spatialScope: ChronosLearnSpatialScope = .domainWide,
        spatialLocus: String? = nil,
        sensitivity: Int32 = 0,
        validTtlSec: Int32 = 0,
        epistemicPrecision: Float = 1.0,
        eventStartUtc: String? = nil,
        eventEndUtc: String? = nil,
        modality: String? = nil
    ) throws -> ChronosLearnIngestOutcome {
        let outcome = try session.ingestExperienceV2(
            ExperienceV2(
                source: source,
                sourceKind: sourceKind,
                observedAtUtc: observedAtUtc,
                topic: topic,
                text: text,
                observationKind: observationKind,
                spatialScope: spatialScope,
                spatialLocus: spatialLocus,
                sensitivity: sensitivity,
                validTtlSec: validTtlSec,
                epistemicPrecision: epistemicPrecision,
                eventStartUtc: eventStartUtc,
                eventEndUtc: eventEndUtc,
                modality: modality
            )
        )
        lock.lock()
        hasUncommittedWrites = true
        lock.unlock()
        if autoSave, let dir = stateDir, !dir.isEmpty {
            _ = try save(stateDir: dir)
        }
        return outcome
    }

    /// Routes `query` against `H/C` (`ZERO_GATE` emits `0` memory tokens on unrelated OOD queries)
    /// and invokes an optional 3-line external LLM closure `(routedCapsule, query) -> answer`.
    public func ask(
        _ query: String,
        validAtIso: String? = nil,
        knownAtIso: String? = nil,
        routeMode: ChronosLearnRoutingMode = .auto,
        maxSlots: Int32 = 4,
        llm: ((String, String) throws -> String)? = nil
    ) throws -> ChronosMemoryAnswer {
        let routed = try session.routeReadoutV2(
            query: query,
            options: ChronosLearnRouteOptions(
                routeMode: routeMode,
                maxSlots: maxSlots,
                neighborHops: 1,
                validAtIso: validAtIso,
                knownAtIso: knownAtIso
            ),
            includeCleanChat: true,
            maxSlotsOut: max(4, maxSlots)
        )
        let zeroGate = (routed.routedSlotCount == 0)
        let activeCapsule = zeroGate ? "" : routed.capsule

        let boundHandler: ExternalLLMHandler? = {
            lock.lock()
            defer { lock.unlock() }
            return self.externalLLM
        }()

        let finalText: String
        if let llm = llm {
            finalText = try llm(activeCapsule, query)
        } else if let bound = boundHandler {
            finalText = try bound(activeCapsule, query)
        } else {
            finalText = zeroGate ? "" : (routed.cleanChat.isEmpty ? routed.capsule : routed.cleanChat)
        }

        return ChronosMemoryAnswer(
            text: finalText,
            capsule: activeCapsule,
            cleanChat: routed.cleanChat,
            routedSlotCount: routed.routedSlotCount,
            zeroGateActive: zeroGate,
            capsuleFormat: capsuleFormat.rawValue,
            slots: routed.slots,
            capsuleSha256: routed.capsuleSha256,
            hotCognitiveDigest: routed.hotCognitiveDigest,
            coldRecordsDigest: routed.coldRecordsDigest
        )
    }

    /// White-box JSON introspection across Hot `H` and paged Cold `C`.
    public func introspect(
        sourceFilter: String? = nil,
        includeCold: Bool = true,
        limit: Int32 = 32,
        offset: Int32 = 0
    ) throws -> String {
        try session.introspect(
            sourceFilter: sourceFilter,
            includeCold: includeCold,
            limit: limit,
            offset: offset
        )
    }

    /// Physical cryptographic Right-to-be-Forgotten (`purge`) with `32 B` HMAC tombstones.
    @discardableResult
    public func purge(
        originEventId: String? = nil,
        topic: String? = nil,
        source: String? = nil,
        observedStartUtcMs: Int64 = -1,
        observedEndUtcMs: Int64 = -1,
        stateDir: String? = nil
    ) throws -> ChronosLearnPurgeOutcome {
        let targetDir = stateDir ?? self.stateDir
        let out = try session.purgeRecords(
            ChronosLearnPurgeRequest(
                originEventId: originEventId,
                topicExact: topic,
                sourceExact: source,
                observedStartUtcMs: observedStartUtcMs,
                observedEndUtcMs: observedEndUtcMs,
                recordTombstones: true,
                pruneUnleasedOldGenerations: true,
                stateDir: targetDir
            )
        )
        lock.lock()
        if out.committedGenerationId > 0 {
            nextGenerationId = max(nextGenerationId, out.committedGenerationId + 1)
            hasUncommittedWrites = false
        } else {
            hasUncommittedWrites = true
        }
        lock.unlock()
        return out
    }

    @discardableResult
    public func save(stateDir: String? = nil, generationId: Int32? = nil) throws -> ChronosLearnPersistenceOutcome {
        guard let dir = stateDir ?? self.stateDir, !dir.isEmpty else {
            throw NSError(
                domain: ChronosLearnSession.errorDomain,
                code: -22,
                userInfo: [NSLocalizedDescriptionKey: "ChronosMemory.save requires a non-empty stateDir"]
            )
        }
        lock.lock()
        let genId = generationId ?? nextGenerationId
        lock.unlock()
        let out = try session.saveGeneration(stateDir: dir, generationId: genId)
        Self.promoteLocalKeystoreKeyToKeychainIfEntitled(stateDir: dir)
        lock.lock()
        nextGenerationId = max(nextGenerationId, out.generationId + 1)
        hasUncommittedWrites = false
        lock.unlock()
        return out
    }

    @discardableResult
    public func load(stateDir: String? = nil, allowRollback: Bool = true) throws -> ChronosLearnPersistenceOutcome {
        guard let dir = stateDir ?? self.stateDir, !dir.isEmpty else {
            throw NSError(
                domain: ChronosLearnSession.errorDomain,
                code: -22,
                userInfo: [NSLocalizedDescriptionKey: "ChronosMemory.load requires a non-empty stateDir"]
            )
        }
        let out = try session.loadGeneration(stateDir: dir, allowRollback: allowRollback)
        lock.lock()
        nextGenerationId = max(nextGenerationId, out.generationId + 1)
        hasUncommittedWrites = false
        lock.unlock()
        return out
    }

    /// Resolves sovereign vault `ownerKey` for Apple platforms without ever storing keys inside `stateDir`.
    /// Returns `nil` when C core should resolve via `CHRONOS_MASTER_KEY`, ephemeral RAM CSPRNG, or `~/.chronos/keys`.
    public static func resolveOrPersistOwnerKey(explicitKey: String?, stateDir: String?) throws -> String? {
        if let explicitKey = explicitKey, !explicitKey.isEmpty {
            return explicitKey
        }
        let env = ProcessInfo.processInfo.environment
        if let masterKey = env["CHRONOS_MASTER_KEY"], !masterKey.isEmpty {
            return nil
        }
        guard let dir = stateDir, !dir.isEmpty else {
            return nil
        }

        let dirURL = URL(fileURLWithPath: dir, isDirectory: true)
        let legacyKeyURL = dirURL.appendingPathComponent(".chronos_owner_key")
        let vaultFileURL = dirURL.appendingPathComponent("vault.json")
        let fm = FileManager.default
        let localKsDir = resolveLocalKeystoreDirectory()

        if !isDataProtectionKeychainEntitled() {
            // Unsigned CLI / `swift test` / `swift run` / explicit CHRONOS_KEYSTORE_DIR:
            // migrate legacy `.chronos_owner_key` if present, then let C core handle `vault.json` + `~/.chronos/keys`.
            if fm.fileExists(atPath: legacyKeyURL.path) {
                try migrateLegacyOwnerKeyToLocalKeystore(
                    legacyKeyURL: legacyKeyURL,
                    vaultFileURL: vaultFileURL,
                    stateDirURL: dirURL,
                    keystoreDir: localKsDir
                )
            }
            return nil
        }

        // Entitled iOS / watchOS / signed macOS `.app` Data Protection Keychain flow (zero legacy GUI keychain popups)
        if fm.fileExists(atPath: legacyKeyURL.path) {
            let legacyKey = (try? String(contentsOf: legacyKeyURL, encoding: .utf8))?
                .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            if !legacyKey.isEmpty {
                let vid: String
                if fm.fileExists(atPath: vaultFileURL.path) {
                    vid = try readVaultIdFromFile(vaultFileURL)
                } else {
                    vid = "vlt_" + generateRandomHex32()
                }
                let kcStatus = saveKeychainSecret(account: vid, secret: legacyKey)
                if kcStatus == errSecMissingEntitlement {
                    try migrateLegacyOwnerKeyToLocalKeystore(
                        legacyKeyURL: legacyKeyURL,
                        vaultFileURL: vaultFileURL,
                        stateDirURL: dirURL,
                        keystoreDir: localKsDir
                    )
                    return nil
                } else if kcStatus == errSecSuccess {
                    if !fm.fileExists(atPath: vaultFileURL.path) {
                        try fm.createDirectory(at: dirURL, withIntermediateDirectories: true)
                        _ = try publishVaultJsonAtomically(stateDirURL: dirURL, vaultId: vid, allowReplace: false)
                    }
                    zeroWipeAndUnlinkFile(legacyKeyURL)
                    return legacyKey
                } else {
                    throw makeVaultError(
                        code: -403,
                        message: "Failed to migrate legacy .chronos_owner_key to Data Protection Keychain (OSStatus=\(kcStatus))"
                    )
                }
            } else {
                zeroWipeAndUnlinkFile(legacyKeyURL)
            }
        }

        if fm.fileExists(atPath: vaultFileURL.path) {
            let vid = try readVaultIdFromFile(vaultFileURL)
            switch readKeychainSecret(account: vid) {
            case .found(let secret):
                return secret
            case .missingEntitlement:
                return nil
            case .notFound:
                let localSlot = localKsDir.appendingPathComponent("\(vid).key")
                if fm.fileExists(atPath: localSlot.path) {
                    return nil
                }
                throw makeVaultError(code: -403, message: missingVaultKeyMessage(vaultId: vid))
            case .failure(let status):
                throw makeVaultError(
                    code: -403,
                    message: "Data Protection Keychain lookup failed for '\(vid)' (OSStatus=\(status))"
                )
            }
        }

        if hasExistingGenerationalFiles(in: dir) {
            throw makeVaultError(code: -403, message: missingVaultKeyMessage(vaultId: "unindexed_state_dir"))
        }

        let candVid = "vlt_" + generateRandomHex32()
        let candKey = generateRandomHexKey()
        let addStatus = saveKeychainSecret(account: candVid, secret: candKey)
        if addStatus == errSecMissingEntitlement {
            return nil
        }
        guard addStatus == errSecSuccess else {
            throw makeVaultError(
                code: -403,
                message: "Data Protection Keychain write failed for '\(candVid)' (OSStatus=\(addStatus))"
            )
        }

        do {
            try fm.createDirectory(at: dirURL, withIntermediateDirectories: true)
            let raced = try publishVaultJsonAtomically(stateDirURL: dirURL, vaultId: candVid, allowReplace: false)
            if !raced {
                return candKey
            }
        } catch {
            deleteKeychainSecret(account: candVid)
            throw error
        }

        // Lost concurrent `vault.json` creation race: clean up unused Keychain slot and read winner
        deleteKeychainSecret(account: candVid)
        let winnerVid = try readVaultIdFromFile(vaultFileURL)
        switch readKeychainSecret(account: winnerVid) {
        case .found(let winnerKey):
            return winnerKey
        case .missingEntitlement:
            return nil
        case .notFound:
            let localSlot = localKsDir.appendingPathComponent("\(winnerVid).key")
            if fm.fileExists(atPath: localSlot.path) {
                return nil
            }
            throw makeVaultError(code: -403, message: missingVaultKeyMessage(vaultId: winnerVid))
        case .failure(let status):
            throw makeVaultError(
                code: -403,
                message: "Data Protection Keychain race lookup failed for '\(winnerVid)' (OSStatus=\(status))"
            )
        }
    }

    public static func promoteLocalKeystoreKeyToKeychainIfEntitled(stateDir: String) {
        let env = ProcessInfo.processInfo.environment
        if !(env["CHRONOS_MASTER_KEY"] ?? "").isEmpty || !isDataProtectionKeychainEntitled() {
            return
        }
        let dirURL = URL(fileURLWithPath: stateDir, isDirectory: true)
        let vaultURL = dirURL.appendingPathComponent("vault.json")
        guard let vid = try? readVaultIdFromFile(vaultURL) else {
            return
        }
        if case .found = readKeychainSecret(account: vid) {
            return
        }
        let localSlot = resolveLocalKeystoreDirectory().appendingPathComponent("\(vid).key")
        guard let rawKey = try? String(contentsOf: localSlot, encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines),
              !rawKey.isEmpty else {
            return
        }
        if saveKeychainSecret(account: vid, secret: rawKey) == errSecSuccess {
            zeroWipeAndUnlinkFile(localSlot)
        }
    }

    public static func hasPersistedGeneration(in stateDir: String) -> Bool {
        let fm = FileManager.default
        guard let entries = try? fm.contentsOfDirectory(atPath: stateDir) else {
            return false
        }
        return entries.contains { name in
            name == "generation_manifest.json"
                || name == "generation_manifest.prev.json"
                || name == "generation_manifest.json.prev"
                || name.hasPrefix("gen_")
                || name.hasSuffix(".v9hx")
        }
    }

    private static func hasExistingGenerationalFiles(in stateDir: String) -> Bool {
        let fm = FileManager.default
        guard let entries = try? fm.contentsOfDirectory(atPath: stateDir) else {
            return false
        }
        return entries.contains { name in
            if name == "generation_manifest.json"
                || name == "generation_manifest.prev.json"
                || name == "generation_manifest.json.prev"
                || name.hasPrefix("gen_")
                || name.hasSuffix(".v9hx") {
                return true
            }
            if name.hasSuffix(".safetensors") && (
                name.hasPrefix("hot_state.gen_")
                || name.hasPrefix("cold_replay.gen_")
                || name.hasPrefix("v9_hot_gen_")
                || name.hasPrefix("v9_cold_gen_")
            ) {
                return true
            }
            return false
        }
    }

    private static func missingVaultKeyMessage(vaultId: String) -> String {
        "Vault key for '\(vaultId)' not found in local keystore (raw state_dir copy or ephemeral container detected). " +
        "Migrate across machines/devices with export_bundle / import_bundle, or set CHRONOS_MASTER_KEY."
    }

    private static func makeVaultError(code: Int, message: String) -> NSError {
        NSError(
            domain: ChronosLearnSession.errorDomain,
            code: code,
            userInfo: [NSLocalizedDescriptionKey: message]
        )
    }

    private static func resolveLocalKeystoreDirectory() -> URL {
        let env = ProcessInfo.processInfo.environment
        if let raw = env["CHRONOS_KEYSTORE_DIR"], !raw.isEmpty {
            return URL(fileURLWithPath: (raw as NSString).expandingTildeInPath, isDirectory: true)
        }
        let home = env["HOME"].flatMap { !$0.isEmpty ? $0 : nil } ?? NSHomeDirectory()
        return URL(fileURLWithPath: home, isDirectory: true)
            .appendingPathComponent(".chronos/keys", isDirectory: true)
    }

    private static func isValidVaultId(_ vid: String) -> Bool {
        guard vid.count == 36, vid.hasPrefix("vlt_") else {
            return false
        }
        for b in vid.utf8.dropFirst(4) {
            let isDigit = (b >= 0x30 && b <= 0x39)
            let isLowerHex = (b >= 0x61 && b <= 0x66)
            if !isDigit && !isLowerHex {
                return false
            }
        }
        return true
    }

    private static func readVaultIdFromFile(_ vaultFileURL: URL) throws -> String {
        let data: Data
        do {
            data = try Data(contentsOf: vaultFileURL)
        } catch {
            throw makeVaultError(code: -403, message: "Failed to read state_dir/vault.json")
        }
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let schema = obj["schema"] as? String,
              schema == vaultSchema,
              let vid = obj["vault_id"] as? String,
              isValidVaultId(vid) else {
            throw makeVaultError(code: -403, message: "Malformed state_dir/vault.json schema or vault_id")
        }
        return vid
    }

    /// Atomically publishes `state_dir/vault.json`. Returns `true` if `vault.json` already existed (`EEXIST` race).
    private static func publishVaultJsonAtomically(
        stateDirURL: URL,
        vaultId: String,
        allowReplace: Bool
    ) throws -> Bool {
        let payload = "{\n  \"schema\": \"\(vaultSchema)\",\n  \"vault_id\": \"\(vaultId)\"\n}\n"
        let dstPath = stateDirURL.appendingPathComponent("vault.json").path
        let tmpPath = stateDirURL.appendingPathComponent(".vault.json.tmp.\(ProcessInfo.processInfo.processIdentifier).\(generateRandomHex32())").path

        let fd = Darwin.open(tmpPath, O_CREAT | O_EXCL | O_WRONLY, 0o644)
        guard fd >= 0 else {
            throw makeVaultError(code: -5, message: "Failed to create temporary vault.json file")
        }
        let writeOk: Bool = payload.utf8CString.withUnsafeBufferPointer { buf in
            let byteCount = max(0, buf.count - 1)
            guard let base = buf.baseAddress else { return false }
            var written = 0
            while written < byteCount {
                let n = Darwin.write(fd, base.advanced(by: written), byteCount - written)
                if n < 0 {
                    if errno == EINTR { continue }
                    return false
                }
                if n == 0 { return false }
                written += n
            }
            return Darwin.fsync(fd) == 0
        }
        _ = Darwin.close(fd)
        if !writeOk {
            _ = Darwin.unlink(tmpPath)
            throw makeVaultError(code: -5, message: "Failed to write temporary vault.json file")
        }

        if allowReplace {
            if Darwin.rename(tmpPath, dstPath) != 0 {
                _ = Darwin.unlink(tmpPath)
                throw makeVaultError(code: -5, message: "Failed to replace state_dir/vault.json")
            }
            return false
        }

        if Darwin.link(tmpPath, dstPath) == 0 {
            _ = Darwin.unlink(tmpPath)
            return false
        }
        let linkErr = errno
        _ = Darwin.unlink(tmpPath)
        if linkErr == EEXIST {
            return true
        }
        throw makeVaultError(code: -5, message: "Failed to publish state_dir/vault.json (errno=\(linkErr))")
    }

    private static func writeLocalKeystoreKey(
        keystoreDir: URL,
        vaultId: String,
        secret: String,
        allowReplace: Bool
    ) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: keystoreDir, withIntermediateDirectories: true)
        let parentDir = keystoreDir.deletingLastPathComponent()
        if parentDir.lastPathComponent == ".chronos" {
            _ = Darwin.chmod(parentDir.path, 0o700)
        }
        _ = Darwin.chmod(keystoreDir.path, 0o700)

        let dstPath = keystoreDir.appendingPathComponent("\(vaultId).key").path
        let tmpPath = keystoreDir.appendingPathComponent(".\(vaultId).key.tmp.\(ProcessInfo.processInfo.processIdentifier).\(generateRandomHex32())").path
        let fd = Darwin.open(tmpPath, O_CREAT | O_EXCL | O_WRONLY, 0o600)
        guard fd >= 0 else {
            throw makeVaultError(code: -5, message: "Failed to create temporary keystore key file")
        }
        _ = Darwin.fchmod(fd, 0o600)
        let writeOk: Bool = secret.utf8CString.withUnsafeBufferPointer { buf in
            let byteCount = max(0, buf.count - 1)
            guard let base = buf.baseAddress else { return false }
            var written = 0
            while written < byteCount {
                let n = Darwin.write(fd, base.advanced(by: written), byteCount - written)
                if n < 0 {
                    if errno == EINTR { continue }
                    return false
                }
                if n == 0 { return false }
                written += n
            }
            return Darwin.fsync(fd) == 0
        }
        _ = Darwin.close(fd)
        if !writeOk {
            zeroWipeAndUnlinkFile(URL(fileURLWithPath: tmpPath))
            throw makeVaultError(code: -5, message: "Failed to flush keystore key file")
        }

        if allowReplace {
            if Darwin.rename(tmpPath, dstPath) != 0 {
                zeroWipeAndUnlinkFile(URL(fileURLWithPath: tmpPath))
                throw makeVaultError(code: -5, message: "Failed to update keystore key file")
            }
            return
        }

        if Darwin.link(tmpPath, dstPath) == 0 {
            _ = Darwin.unlink(tmpPath)
            return
        }
        let linkErr = errno
        zeroWipeAndUnlinkFile(URL(fileURLWithPath: tmpPath))
        if linkErr == EEXIST {
            return
        }
        throw makeVaultError(code: -5, message: "Failed to publish keystore key file (errno=\(linkErr))")
    }

    private static func migrateLegacyOwnerKeyToLocalKeystore(
        legacyKeyURL: URL,
        vaultFileURL: URL,
        stateDirURL: URL,
        keystoreDir: URL
    ) throws {
        let fm = FileManager.default
        let legacyKey = (try? String(contentsOf: legacyKeyURL, encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard !legacyKey.isEmpty else {
            zeroWipeAndUnlinkFile(legacyKeyURL)
            return
        }
        let vid: String
        let hadVaultJson = fm.fileExists(atPath: vaultFileURL.path)
        if hadVaultJson {
            vid = try readVaultIdFromFile(vaultFileURL)
        } else {
            vid = "vlt_" + generateRandomHex32()
        }
        try writeLocalKeystoreKey(keystoreDir: keystoreDir, vaultId: vid, secret: legacyKey, allowReplace: false)
        if !hadVaultJson {
            try fm.createDirectory(at: stateDirURL, withIntermediateDirectories: true)
            let raced = try publishVaultJsonAtomically(stateDirURL: stateDirURL, vaultId: vid, allowReplace: false)
            if raced {
                zeroWipeAndUnlinkFile(keystoreDir.appendingPathComponent("\(vid).key"))
                let winnerVid = try readVaultIdFromFile(vaultFileURL)
                try writeLocalKeystoreKey(keystoreDir: keystoreDir, vaultId: winnerVid, secret: legacyKey, allowReplace: false)
            }
        }
        zeroWipeAndUnlinkFile(legacyKeyURL)
    }

    private enum KeychainReadResult {
        case found(String)
        case notFound
        case missingEntitlement
        case failure(OSStatus)
    }

    private static func isDataProtectionKeychainEntitled() -> Bool {
        guard Bundle.main.bundleIdentifier != nil else {
            return false
        }
        let env = ProcessInfo.processInfo.environment
        if let ksOverride = env["CHRONOS_KEYSTORE_DIR"], !ksOverride.isEmpty {
            return false
        }
        let probeQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: "__chronos_dp_keychain_entitlement_probe__",
            kSecUseDataProtectionKeychain as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
            kSecReturnAttributes as String: false,
        ]
        let status = SecItemCopyMatching(probeQuery as CFDictionary, nil)
        return status == errSecSuccess || status == errSecItemNotFound
    }

    private static func readKeychainSecret(account: String) -> KeychainReadResult {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: account,
            kSecUseDataProtectionKeychain as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
            kSecReturnData as String: true,
        ]
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        if status == errSecMissingEntitlement {
            return .missingEntitlement
        }
        if status == errSecItemNotFound {
            return .notFound
        }
        guard status == errSecSuccess else {
            return .failure(status)
        }
        guard let data = item as? Data,
              let secret = String(data: data, encoding: .utf8)?
                .trimmingCharacters(in: .whitespacesAndNewlines),
              !secret.isEmpty else {
            return .failure(errSecDecode)
        }
        return .found(secret)
    }

    private static func saveKeychainSecret(account: String, secret: String) -> OSStatus {
        let secretData = Data(secret.utf8)
        let addQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: account,
            kSecUseDataProtectionKeychain as String: true,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
            kSecValueData as String: secretData,
        ]
        let status = SecItemAdd(addQuery as CFDictionary, nil)
        if status == errSecDuplicateItem {
            let matchQuery: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: keychainService,
                kSecAttrAccount as String: account,
                kSecUseDataProtectionKeychain as String: true,
            ]
            let attrsToUpdate: [String: Any] = [
                kSecValueData as String: secretData,
                kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
            ]
            return SecItemUpdate(matchQuery as CFDictionary, attrsToUpdate as CFDictionary)
        }
        return status
    }

    private static func deleteKeychainSecret(account: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: account,
            kSecUseDataProtectionKeychain as String: true,
        ]
        _ = SecItemDelete(query as CFDictionary)
    }

    private static func zeroWipeAndUnlinkFile(_ url: URL) {
        let path = url.path
        let fd = Darwin.open(path, O_WRONLY)
        if fd >= 0 {
            var st = Darwin.stat()
            if Darwin.fstat(fd, &st) == 0 && st.st_size > 0 {
                let wipeLen = Int(min(Int64(65536), Int64(st.st_size)))
                let zeros = [UInt8](repeating: 0, count: wipeLen)
                _ = zeros.withUnsafeBufferPointer { buf in
                    Darwin.write(fd, buf.baseAddress, buf.count)
                }
                _ = Darwin.fsync(fd)
            }
            _ = Darwin.close(fd)
        }
        _ = Darwin.unlink(path)
    }

    private static func zeroWipeAndRemoveDirectory(_ dirURL: URL) {
        let fm = FileManager.default
        if let enumerator = fm.enumerator(at: dirURL, includingPropertiesForKeys: [.isRegularFileKey]) {
            for case let fileURL as URL in enumerator {
                if (try? fileURL.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true {
                    zeroWipeAndUnlinkFile(fileURL)
                }
            }
        }
        try? fm.removeItem(at: dirURL)
    }

    private static func generateRandomHex32() -> String {
        var rng = SystemRandomNumberGenerator()
        let w0 = rng.next()
        let w1 = rng.next()
        return String(format: "%016llx%016llx", w0, w1)
    }

    private static func generateRandomHexKey() -> String {
        var rng = SystemRandomNumberGenerator()
        let w0 = rng.next()
        let w1 = rng.next()
        let w2 = rng.next()
        let w3 = rng.next()
        return String(format: "%016llx%016llx%016llx%016llx", w0, w1, w2, w3)
    }
}
