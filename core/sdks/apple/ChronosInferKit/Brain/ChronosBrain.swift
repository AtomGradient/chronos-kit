// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if os(macOS) || os(iOS)

@_exported import ChronosInferKit
@_exported import ChronosLearnKit
import Foundation

public struct ChronosBrainAnswer: Sendable, Equatable {
    public let text: String
    public let capsule: String
    public let routedSlotCount: Int32
    public let zeroGateActive: Bool
    public let capsuleFormat: Int32
    public let dualHiddenTapped: Bool
    public let dualHiddenCallCount: UInt64
    public let slots: [ChronosLearnRoutedSlot]
    public let inferOutput: ChronosInferOutput
    public let planeDegraded: Bool
    public let planeDegradedReason: String
    public let splitPrefillUsed: Bool

    public init(
        text: String,
        capsule: String,
        routedSlotCount: Int32,
        zeroGateActive: Bool,
        capsuleFormat: Int32,
        dualHiddenTapped: Bool,
        dualHiddenCallCount: UInt64,
        slots: [ChronosLearnRoutedSlot],
        inferOutput: ChronosInferOutput,
        planeDegraded: Bool = false,
        planeDegradedReason: String = "",
        splitPrefillUsed: Bool = false
    ) {
        self.text = text
        self.capsule = capsule
        self.routedSlotCount = routedSlotCount
        self.zeroGateActive = zeroGateActive
        self.capsuleFormat = capsuleFormat
        self.dualHiddenTapped = dualHiddenTapped
        self.dualHiddenCallCount = dualHiddenCallCount
        self.slots = slots
        self.inferOutput = inferOutput
        self.planeDegraded = planeDegraded
        self.planeDegradedReason = planeDegradedReason
        self.splitPrefillUsed = splitPrefillUsed
    }
}

/// 5-Line Unified Continual-Learning + On-Device Inference Facade (`M5`, `macOS` / `iOS`).
///
/// Pairs `ChronosLearnSession` (`capsuleFormat = .structuredAntiBleed = 3`) with `ChronosInferSession`,
/// genuinely tapping `(e0, hm)` dual-stream hidden states via `captureDualHidden` (`chronos_infer_session_capture_dual_hidden_f32`)
/// and projecting through `.v9rk` into `Z_256` during `remember(...)` and `ask(...)`:
/// ```swift
/// let brain = try ChronosBrain.fromPretrained("AtomGradient/Qwen3.5-Chronos-0.8B-4bit")
/// try brain.remember("Vault calibration code for Lab-7 freezer is 8419.")
/// let ans = try brain.ask("What is the Lab-7 freezer code?")
/// let json = try brain.introspect()
/// try brain.purge(topic: "general")
/// ```
public final class ChronosBrain: @unchecked Sendable {
    public let learn: ChronosLearnSession
    public let infer: ChronosInferSession
    public private(set) var vlm: ChronosVLMSession?
    public private(set) var asr: ChronosASRSession?
    public let stateDir: String?
    public let capsuleFormat: ChronosLearnCapsuleFormat
    public let enableSplitPrefill: Bool
    public let targetLayer: Int32

    private let lock = NSRecursiveLock()
    private var nextGenerationId: Int32 = 1
    private var hasUncommittedWrites: Bool = false
    private var lastPlaneDegraded: Bool = false
    private var lastPlaneDegradedReason: String = ""
    private let autoSave: Bool
    private let ownsSessions: Bool
    private var ownsVLM: Bool = false
    private var ownsASR: Bool = false

    public static func fromPretrained(
        _ modelId: String = ChronosModelLoader.defaultLLMModelId,
        stateDir: String? = nil,
        ownerKey: String? = nil,
        tier: ChronosLearnTier = .standard,
        capsuleFormat: ChronosLearnCapsuleFormat = .structuredAntiBleed,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        maxSeqTokens: Int32 = 2048,
        preferMetal: Bool = true,
        autoSave: Bool = false,
        enableSplitPrefill: Bool = true,
        targetLayer: Int32 = -1
    ) throws -> ChronosBrain {
        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: modelId,
            stagingDir: stagingDir,
            cacheDir: cacheDir
        )
        return try ChronosBrain(
            modelPath: resolved.weightsPath,
            v9rkPath: resolved.v9rkPath,
            stateDir: stateDir,
            ownerKey: ownerKey,
            tier: tier,
            capsuleFormat: capsuleFormat,
            maxSeqTokens: maxSeqTokens,
            preferMetal: preferMetal,
            autoSave: autoSave,
            enableSplitPrefill: enableSplitPrefill,
            targetLayer: targetLayer
        )
    }

    public init(
        modelPath: String,
        v9rkPath: String? = nil,
        stateDir: String? = nil,
        ownerKey: String? = nil,
        tier: ChronosLearnTier = .standard,
        capsuleFormat: ChronosLearnCapsuleFormat = .structuredAntiBleed,
        maxSeqTokens: Int32 = 2048,
        preferMetal: Bool = true,
        autoSave: Bool = false,
        enableSplitPrefill: Bool = true,
        targetLayer: Int32 = -1
    ) throws {
        let discoveredV9rk: String? = {
            if let explicit = v9rkPath, !explicit.isEmpty {
                return explicit
            }
            let fm = FileManager.default
            let url = URL(fileURLWithPath: modelPath)
            var isDir: ObjCBool = false
            let dirURL = (fm.fileExists(atPath: url.path, isDirectory: &isDir) && isDir.boolValue)
                ? url
                : url.deletingLastPathComponent()
            let candidate = dirURL.appendingPathComponent(ChronosModelLoader.defaultV9rkFilename)
            return fm.fileExists(atPath: candidate.path) ? candidate.path : nil
        }()

        let resolvedOwnerKey = try ChronosMemory.resolveOrPersistOwnerKey(explicitKey: ownerKey, stateDir: stateDir)
        let inferSession = try ChronosInferSession(
            modelPath: modelPath,
            v9rkPath: discoveredV9rk,
            maxSeqTokens: maxSeqTokens,
            preferMetal: preferMetal
        )
        do {
            let learnSession = try ChronosLearnSession(
                ownerKey: resolvedOwnerKey,
                tier: tier,
                stateDir: stateDir,
                v9rkPath: discoveredV9rk
            )
            do {
                try learnSession.configureColdPaging(enabled: true, maxLruPages: 32, resetCounters: false)
                try learnSession.setCapsuleFormat(capsuleFormat)
                var nextGen: Int32 = 1
                if let dir = stateDir, !dir.isEmpty, ChronosMemory.hasPersistedGeneration(in: dir) {
                    let loaded = try learnSession.loadGeneration(stateDir: dir, allowRollback: true)
                    nextGen = max(1, loaded.generationId + 1)
                }
                self.learn = learnSession
                self.infer = inferSession
                self.stateDir = stateDir
                self.capsuleFormat = capsuleFormat
                self.enableSplitPrefill = enableSplitPrefill
                self.targetLayer = targetLayer
                self.autoSave = autoSave
                self.nextGenerationId = nextGen
                self.hasUncommittedWrites = false
                self.ownsSessions = true
            } catch {
                learnSession.close()
                throw error
            }
        } catch {
            inferSession.close()
            throw error
        }
    }

    public init(
        learn: ChronosLearnSession,
        infer: ChronosInferSession,
        stateDir: String? = nil,
        capsuleFormat: ChronosLearnCapsuleFormat = .structuredAntiBleed,
        autoSave: Bool = false,
        ownsSessions: Bool = false,
        enableSplitPrefill: Bool = true,
        targetLayer: Int32 = -1
    ) throws {
        try learn.setCapsuleFormat(capsuleFormat)
        self.learn = learn
        self.infer = infer
        self.stateDir = stateDir
        self.capsuleFormat = capsuleFormat
        self.enableSplitPrefill = enableSplitPrefill
        self.targetLayer = targetLayer
        self.autoSave = autoSave
        self.ownsSessions = ownsSessions
    }

    deinit {
        if ownsSessions {
            close()
        }
    }

    public func close() {
        if ownsVLM {
            vlm?.destroy()
        }
        if ownsASR {
            asr?.destroy()
        }
        vlm = nil
        asr = nil
        ownsVLM = false
        ownsASR = false
        infer.close()
        learn.close()
    }

    public func attachVLM(
        _ vlmSession: ChronosVLMSession,
        visionV9rkPath: String? = nil,
        ownsVLM: Bool = false
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let resolvedBridge = visionV9rkPath ?? vlmSession.v9rkPath
        if let bridge = resolvedBridge, !bridge.isEmpty {
            try vlmSession.attachV9rk(path: bridge)
            try learn.loadV9rkBridge(path: bridge)
        }
        if self.ownsVLM, let prev = self.vlm, prev !== vlmSession {
            prev.destroy()
        }
        self.vlm = vlmSession
        self.ownsVLM = ownsVLM
    }

    public func attachASR(
        _ asrSession: ChronosASRSession,
        audioV9rkPath: String? = nil,
        ownsASR: Bool = false
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let resolvedBridge = audioV9rkPath ?? asrSession.v9rkPath
        if let bridge = resolvedBridge, !bridge.isEmpty {
            try asrSession.attachV9rk(path: bridge)
            try learn.loadV9rkBridge(path: bridge)
        }
        if self.ownsASR, let prev = self.asr, prev !== asrSession {
            prev.destroy()
        }
        self.asr = asrSession
        self.ownsASR = ownsASR
    }

    public var dualHiddenCallCount: UInt64 {
        infer.dualHiddenCallCount
    }

    public var planeDegraded: Bool {
        lock.lock()
        defer { lock.unlock() }
        return lastPlaneDegraded
    }

    public var planeDegradedReason: String {
        lock.lock()
        defer { lock.unlock() }
        return lastPlaneDegradedReason
    }

    private func tryCaptureDualHiddenSequence(
        _ text: String,
        includeNll: Bool,
        includeHashes: Bool,
        retainState: Bool,
        splitQuestion: Bool
    ) throws -> (tap: ChronosDualHiddenCapture?, degraded: Bool, reason: String) {
        let lInfo = try learn.info()
        if !lInfo.hasV9rkBridge {
            lock.lock()
            lastPlaneDegraded = true
            lastPlaneDegradedReason = "v9rk_bridge_not_loaded"
            lock.unlock()
            return (nil, true, "v9rk_bridge_not_loaded")
        }
        let iInfo = try infer.info()
        if iInfo.hiddenSize <= 0 || lInfo.v9rkDem != iInfo.hiddenSize {
            lock.lock()
            lastPlaneDegraded = true
            lastPlaneDegradedReason = "v9rk_dem_mismatch"
            lock.unlock()
            return (nil, true, "v9rk_dem_mismatch")
        }
        do {
            let tap = try infer.captureDualHiddenSequence(
                text: text,
                targetLayer: targetLayer,
                includeNll: includeNll,
                includeHashes: includeHashes,
                retainState: retainState,
                splitQuestion: splitQuestion
            )
            lock.lock()
            lastPlaneDegraded = false
            lastPlaneDegradedReason = ""
            lock.unlock()
            return (tap, false, "")
        } catch let err as NSError where err.code == -95 {
            lock.lock()
            lastPlaneDegraded = true
            lastPlaneDegradedReason = "backend_unsupported_rc_-95"
            lock.unlock()
            return (nil, true, "backend_unsupported_rc_-95")
        }
    }

    /// Captures `[T x H]` sequence `(e0, hm)` + causal NLL + hashes via `infer.captureDualHiddenSequence`
    /// when `.v9rk` is active and ingests the experience into `learn` (`Plane A2`).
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
        let captured = try tryCaptureDualHiddenSequence(
            text,
            includeNll: true,
            includeHashes: true,
            retainState: false,
            splitQuestion: false
        )
        let tap = captured.tap

        let outcome = try learn.ingestExperienceV2(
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
                modality: modality,
                dHidden: tap?.hiddenSize ?? 0,
                nTok: tap?.packedLearnNTok ?? 0,
                e0Hidden: tap?.e0,
                hmHidden: tap?.hm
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

    /// Directly taps native VLM vision-encoder continuous hidden states (`v9_vlm_capture_visual_hidden_f32`)
    /// into `Z_256` (`Plane A2`) without UTF-8 caption bottleneck (`decodeText == false` generates `0` tokens).
    @discardableResult
    public func rememberVisual(
        imagePath: String,
        decodeText: Bool = false,
        prompt: String = "Describe this image concisely.",
        maxNewTokens: Int32 = 96,
        topic: String = "visual_observation",
        source: String = "vlm_sensor",
        sourceKind: ChronosLearnSource = .passiveObserve,
        observedAtUtc: String = "NOW",
        observationKind: ChronosLearnObservationKind = .stateHead,
        spatialScope: ChronosLearnSpatialScope = .localFov,
        spatialLocus: String? = nil,
        sensitivity: Int32 = 0,
        validTtlSec: Int32 = 0,
        epistemicPrecision: Float = 1.0,
        modality: String = "vlm"
    ) throws -> ChronosLearnIngestOutcome {
        guard let vlmSession = self.vlm else {
            throw NSError(
                domain: ChronosVLMSession.errorDomain,
                code: -22,
                userInfo: [NSLocalizedDescriptionKey: "No ChronosVLMSession attached to ChronosBrain"]
            )
        }
        let tap = try vlmSession.captureVisualHidden(imagePath: imagePath)
        let captionText: String
        if decodeText {
            captionText = try vlmSession.describe(
                imagePath: imagePath,
                prompt: prompt,
                maxNewTokens: maxNewTokens
            ).text
        } else {
            captionText = ""
        }
        lock.lock()
        lastPlaneDegraded = false
        lastPlaneDegradedReason = ""
        lock.unlock()
        let outcome = try learn.ingestExperienceV2(
            ExperienceV2(
                source: source,
                sourceKind: sourceKind,
                observedAtUtc: observedAtUtc,
                topic: topic,
                text: captionText,
                observationKind: observationKind,
                spatialScope: spatialScope,
                spatialLocus: spatialLocus,
                sensitivity: sensitivity,
                validTtlSec: validTtlSec,
                epistemicPrecision: epistemicPrecision,
                modality: modality,
                dHidden: tap.hiddenSize,
                nTok: tap.visualTokens,
                e0Hidden: tap.e0SpatialAux,
                hmHidden: tap.hmVisual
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

    /// Directly taps native ASR audio-encoder continuous hidden states (`v9_asr_capture_audio_hidden_f32`)
    /// into `Z_256` (`Plane A2`) preserving acoustic/prosody semantics (`decodeText == false` generates `0` tokens).
    @discardableResult
    public func rememberAudio(
        pcmSamples: [Float],
        sampleRateHz: Int32 = 16000,
        decodeText: Bool = false,
        language: String? = nil,
        maxNewTokens: Int32 = 256,
        topic: String = "spoken_utterance",
        source: String = "asr_microphone",
        sourceKind: ChronosLearnSource = .passiveObserve,
        observedAtUtc: String = "NOW",
        observationKind: ChronosLearnObservationKind = .episodicEvent,
        spatialScope: ChronosLearnSpatialScope = .localFov,
        spatialLocus: String? = nil,
        sensitivity: Int32 = 0,
        validTtlSec: Int32 = 0,
        epistemicPrecision: Float = 1.0,
        modality: String = "asr"
    ) throws -> ChronosLearnIngestOutcome {
        guard let asrSession = self.asr else {
            throw NSError(
                domain: ChronosASRSession.errorDomain,
                code: -22,
                userInfo: [NSLocalizedDescriptionKey: "No ChronosASRSession attached to ChronosBrain"]
            )
        }
        let tap = try asrSession.captureAudioHidden(
            pcmSamples: pcmSamples,
            sampleRateHz: sampleRateHz,
            language: language
        )
        let transcriptText: String
        if decodeText {
            transcriptText = try asrSession.transcribe(
                pcmSamples: pcmSamples,
                sampleRateHz: sampleRateHz,
                maxNewTokens: maxNewTokens,
                language: language
            ).text
        } else {
            transcriptText = ""
        }
        lock.lock()
        lastPlaneDegraded = false
        lastPlaneDegradedReason = ""
        lock.unlock()
        let outcome = try learn.ingestExperienceV2(
            ExperienceV2(
                source: source,
                sourceKind: sourceKind,
                observedAtUtc: observedAtUtc,
                topic: topic,
                text: transcriptText,
                observationKind: observationKind,
                spatialScope: spatialScope,
                spatialLocus: spatialLocus,
                sensitivity: sensitivity,
                validTtlSec: validTtlSec,
                epistemicPrecision: epistemicPrecision,
                modality: modality,
                dHidden: tap.hiddenSize,
                nTok: tap.encodedFrames,
                e0Hidden: tap.e0Spectral,
                hmHidden: tap.hmAudio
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

    /// Single-forward `prefill_to_tap` Split-Prefill query routing + decoding:
    ///   - `ZERO_GATE` (`routedSlotCount == 0`): resumes directly from retained Prefill state (`D_KL == 0`).
    ///   - Non-empty hit (`routedSlotCount > 0`): grounds anti-bleed `capsuleFormat = 3` context cleanly.
    public func ask(
        _ query: String,
        maxNewTokens: Int32 = 512,
        validAtIso: String? = nil,
        knownAtIso: String? = nil,
        routeMode: ChronosLearnRoutingMode = .auto,
        maxSlots: Int32 = 4,
        allowMemoReuse: Bool = true,
        onToken: ((Int32, Int32, String) -> Bool)? = nil
    ) throws -> ChronosBrainAnswer {
        let wantSplit = enableSplitPrefill && allowMemoReuse
        let captured = try tryCaptureDualHiddenSequence(
            query,
            includeNll: false,
            includeHashes: true,
            retainState: wantSplit,
            splitQuestion: wantSplit
        )
        let tap = captured.tap

        let routed: ChronosLearnReadoutV2Outcome
        do {
            routed = try learn.routeReadoutV2(
                query: query,
                options: ChronosLearnRouteOptions(
                    routeMode: routeMode,
                    maxSlots: maxSlots,
                    neighborHops: 1,
                    validAtIso: validAtIso,
                    knownAtIso: knownAtIso,
                    dHidden: tap?.hiddenSize ?? 0,
                    queryNTok: tap?.packedLearnNTok ?? 0,
                    queryE0Hidden: tap?.e0,
                    queryHmHidden: tap?.hm
                ),
                includeCleanChat: false,
                maxSlotsOut: max(4, maxSlots)
            )
        } catch {
            if tap?.retainedSplitState == true {
                try? infer.reset(clearMemo: false)
            }
            throw error
        }

        let zeroGate = (routed.routedSlotCount == 0)
        let activeCapsule: String? = zeroGate ? nil : routed.capsule
        let inferOut = try infer.answer(
            question: query,
            routedCapsule: activeCapsule,
            maxNewTokens: maxNewTokens,
            allowMemoReuse: allowMemoReuse,
            onToken: onToken
        )
        let splitUsed = zeroGate && (tap?.retainedSplitState == true) && inferOut.memoHit
        return ChronosBrainAnswer(
            text: inferOut.text,
            capsule: activeCapsule ?? "",
            routedSlotCount: routed.routedSlotCount,
            zeroGateActive: zeroGate,
            capsuleFormat: capsuleFormat.rawValue,
            dualHiddenTapped: tap != nil,
            dualHiddenCallCount: infer.dualHiddenCallCount,
            slots: routed.slots,
            inferOutput: inferOut,
            planeDegraded: captured.degraded,
            planeDegradedReason: captured.reason,
            splitPrefillUsed: splitUsed
        )
    }

    public func introspect(
        sourceFilter: String? = nil,
        includeCold: Bool = true,
        limit: Int32 = 32,
        offset: Int32 = 0
    ) throws -> String {
        try learn.introspect(
            sourceFilter: sourceFilter,
            includeCold: includeCold,
            limit: limit,
            offset: offset
        )
    }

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
        let out = try learn.purgeRecords(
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
                userInfo: [NSLocalizedDescriptionKey: "ChronosBrain.save requires a non-empty stateDir"]
            )
        }
        lock.lock()
        let genId = generationId ?? nextGenerationId
        lock.unlock()
        let out = try learn.saveGeneration(stateDir: dir, generationId: genId)
        ChronosMemory.promoteLocalKeystoreKeyToKeychainIfEntitled(stateDir: dir)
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
                userInfo: [NSLocalizedDescriptionKey: "ChronosBrain.load requires a non-empty stateDir"]
            )
        }
        let out = try learn.loadGeneration(stateDir: dir, allowRollback: allowRollback)
        lock.lock()
        nextGenerationId = max(nextGenerationId, out.generationId + 1)
        hasUncommittedWrites = false
        lock.unlock()
        return out
    }

    /// Gets or creates this device's sovereign `X25519` public key token (`chrpk1_<43-char-base64url>`).
    public static func devicePublicKey(keystoreDir: URL? = nil) throws -> String {
        try ChronosMemory.devicePublicKey(keystoreDir: keystoreDir)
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
                return hasUncommittedWrites && ChronosMemory.hasPersistedGeneration(in: dir)
            }()
            if shouldFlush {
                _ = try save(stateDir: dir)
            }
        }
        try learn.exportBundle(
            stateDir: activeDir,
            to: bundleURL.path,
            passphrase: passphrase,
            recipientDevicePubkey: peerPubkey
        )
        if activeDir != nil {
            let committedGen = (try? learn.info().currentGenerationId) ?? 0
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
        try ChronosMemory.importBundle(
            from: bundleURL,
            stateDir: stateDir,
            passphrase: passphrase,
            keystoreDir: keystoreDir
        )
    }
}

#endif
