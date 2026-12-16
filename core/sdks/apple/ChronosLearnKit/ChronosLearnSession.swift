// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if canImport(ChronosLearnC)
import ChronosLearnC
#endif
import Foundation

/// Configuration-only capacity preset for `ChronosLearnSession`.
/// Tier values are strictly decoupled from binary `V9HX` / `V9CX` / `.v9rk` schemas.
public enum ChronosLearnTier: Int32, Sendable {
    case standard = 0
    case pro = 1
    case max = 2
}

/// Source authority classification for experience ingestion (`chronos_learn.h`).
public enum ChronosLearnSource: Int32, Sendable {
    case ownerExplicit = 0
    case passiveObserve = 1
    case externalUntrusted = 2
    case pendingTelemetry = 3
}

/// Readout routing scope across Hot `H` and Cold `C` (`chronos_learn.h`).
public enum ChronosLearnRoutingMode: Int32, Sendable {
    case hotOnly = 0
    case auto = 1
    case coldAllowed = 2
    case eventHistory = 3
}

/// Epistemic capsule serialization format (`chronos_learn.h` `v2`).
public enum ChronosLearnCapsuleFormat: Int32, Sendable {
    case compactXml = 0
    case standardMarkdown = 1
    case flatPlainTopK = 2
    case structuredAntiBleed = 3
}

/// Observation temporal/structural class (`chronos_learn.h` `v2`).
public enum ChronosLearnObservationKind: Int32, Sendable {
    case stateHead = 0
    case episodicEvent = 1
    case boundedWindow = 2
}

/// Spatial visibility / occlusion scope (`chronos_learn.h` `v2`).
public enum ChronosLearnSpatialScope: Int32, Sendable {
    case unspecified = 0
    case localFov = 1
    case domainWide = 2
}

/// Action/telemetry outcome receipt state (`chronos_learn.h` `v2`).
public enum ChronosLearnOutcomeStatus: Int32, Sendable {
    case unspecified = 0
    case succeeded = 1
    case failed = 2
    case pendingTelemetry = 3
    case conflicted = 4
    case noOp = 5
}

public enum ChronosLearnPurgeScope: Int32, Sendable {
    case auto = 0
    case singleEvent = 1
    case retractClaim = 2
    case subject = 3
}

/// Federated routing provenance domain (`world` vs `self`, `chronos_learn.h` `v2`).
public enum ChronosLearnFederatedOrigin: Int32, Sendable {
    case world = 0
    case `self` = 1

    public static let selfDomain: ChronosLearnFederatedOrigin = .self
}

/// Archival and cold-reinterpretation policy (`chronos_learn.h` `v2`).
public enum ChronosLearnArchivalPolicy: Int32, Sendable {
    case `default` = 0
    case awaitSemanticInterp = 1
    case reinterpretColdClue = 2
    case legacyEventOid = 3
}

public struct ChronosLearnTierInfo: Sendable, Equatable {
    public let tier: ChronosLearnTier
    public let dModel: Int32
    public let dRaw: Int32
    public let maxHotSlots: Int32
    public let defaultColdMaxRecords: Int32
    public let binarySchemaCoupled: Bool
    public let hotBundleMaxBytes: UInt64
    public let defaultColdMaxBytes: UInt64
    public let tierName: String
    public let placeholderProfile: String
}

public struct ChronosLearnInfo: Sendable, Equatable {
    public let dRaw: Int32
    public let dModel: Int32
    public let maxHotSlots: Int32
    public let activeSlotCount: Int32
    public let coldRecordCount: Int32
    public let coldNeuralTraceCount: Int32
    public let hindsightEpisodicCount: Int32
    public let hindsightCapsuleCount: Int32
    public let hasV9rkBridge: Bool
    public let v9rkDem: Int32
    public let currentGenerationId: Int32
    public let hotBundleSchemaVersion: Int32
    public let coldBundleSchemaVersion: Int32
    public let autonomousMicroSwrEnabled: Bool
    public let hotBundleMaxBytes: UInt64
    public let maxColdBytes: UInt64
    public let hindsightMainPathInvocations: UInt64
    public let hindsightMainPathHits: UInt64
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

public struct ChronosLearnIngestOutcome: Sendable, Equatable {
    public let relationToPrior: Int32
    public let activeSlotCount: Int32
    public let coldRecordCount: Int32
    public let autonomousSwrTriggered: Bool
    public let originEventId: String
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

public struct ChronosLearnReadoutOutcome: Sendable, Equatable {
    public let capsule: String
    public let routedSlotCount: Int32
    public let epistemicSingleObservation: Bool
    public let transientCoexistence: Bool
    public let rehydratedNeuralTraceCount: Int32
    public let capsuleSha256: String
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

public struct ChronosLearnPersistenceOutcome: Sendable, Equatable {
    public let generationId: Int32
    public let hotSchemaVersion: Int32
    public let rolledBack: Bool
    public let hotBytes: UInt64
    public let coldBytes: UInt64
    public let hotSha256: String
    public let coldSha256: String
}

public struct ChronosLearnReplayOutcome: Sendable, Equatable {
    public let reinterpretedColdCount: Int32
    public let consolidatedSlotCount: Int32
    public let phaseLevel: Int32
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

/// Paged `V9CX` `v2` (`16 KiB` per-page cipher + `24 B` resident directory + `pread` LRU) telemetry.
public struct ChronosLearnColdPagingStats: Sendable, Equatable {
    public let pagedEnabled: Bool
    public let pagedMounted: Bool
    public let totalPages: Int32
    public let residentDirEntries: Int32
    public let lruCachedPages: Int32
    public let maxLruPages: Int32
    public let residentDirRamBytes: UInt64
    public let lruCacheRamBytes: UInt64
    public let preadPageDecrypts: UInt64
    public let lruCacheHits: UInt64
    public let sublinearPagesSkipped: UInt64
    public let dirtyPageRewrites: UInt64
    public let fullColdRecordsUnpacked: UInt64
}

/// Full-capability `v2` experience record supporting `LOCAL_FOV`, `spatialLocus`, bitemporal validity windows,
/// continuous dual-stream hidden states `(e0Hidden, hmHidden)`, and action/telemetry `outcomeStatus`.
public struct ExperienceV2: Sendable, Equatable {
    public var source: String
    public var sourceKind: ChronosLearnSource
    public var observedAtUtc: String
    public var topic: String
    public var text: String
    public var observationKind: ChronosLearnObservationKind
    public var spatialScope: ChronosLearnSpatialScope
    public var spatialLocus: String?
    public var sensitivity: Int32
    public var validTtlSec: Int32
    public var outcomeStatus: ChronosLearnOutcomeStatus
    public var archivalPolicy: ChronosLearnArchivalPolicy
    public var epistemicPrecision: Float
    public var ingestedAtUtc: String?
    public var eventStartUtc: String?
    public var eventEndUtc: String?
    public var modality: String?
    public var stateFingerprint: String?
    public var episodeId: String?
    public var fragmentIdx: UInt32
    public var byteSpanStart: UInt32
    public var byteSpanEnd: UInt32
    public var receiptSource: String?
    public var dHidden: Int32
    public var nTok: Int32
    public var e0Hidden: [Float]?
    public var hmHidden: [Float]?

    public init(
        source: String,
        sourceKind: ChronosLearnSource = .ownerExplicit,
        observedAtUtc: String,
        topic: String,
        text: String,
        observationKind: ChronosLearnObservationKind = .stateHead,
        spatialScope: ChronosLearnSpatialScope = .unspecified,
        spatialLocus: String? = nil,
        sensitivity: Int32 = 0,
        validTtlSec: Int32 = 0,
        outcomeStatus: ChronosLearnOutcomeStatus = .unspecified,
        archivalPolicy: ChronosLearnArchivalPolicy = .default,
        epistemicPrecision: Float = 1.0,
        ingestedAtUtc: String? = nil,
        eventStartUtc: String? = nil,
        eventEndUtc: String? = nil,
        modality: String? = nil,
        stateFingerprint: String? = nil,
        episodeId: String? = nil,
        fragmentIdx: UInt32 = 0,
        byteSpanStart: UInt32 = 0,
        byteSpanEnd: UInt32 = 0,
        receiptSource: String? = nil,
        dHidden: Int32 = 0,
        nTok: Int32 = 0,
        e0Hidden: [Float]? = nil,
        hmHidden: [Float]? = nil
    ) {
        self.source = source
        self.sourceKind = sourceKind
        self.observedAtUtc = observedAtUtc
        self.topic = topic
        self.text = text
        self.observationKind = observationKind
        self.spatialScope = spatialScope
        self.spatialLocus = spatialLocus
        self.sensitivity = sensitivity
        self.validTtlSec = validTtlSec
        self.outcomeStatus = outcomeStatus
        self.archivalPolicy = archivalPolicy
        self.epistemicPrecision = epistemicPrecision
        self.ingestedAtUtc = ingestedAtUtc
        self.eventStartUtc = eventStartUtc
        self.eventEndUtc = eventEndUtc
        self.modality = modality
        self.stateFingerprint = stateFingerprint
        self.episodeId = episodeId
        self.fragmentIdx = fragmentIdx
        self.byteSpanStart = byteSpanStart
        self.byteSpanEnd = byteSpanEnd
        self.receiptSource = receiptSource
        self.dHidden = dHidden
        self.nTok = nTok
        self.e0Hidden = e0Hidden
        self.hmHidden = hmHidden
    }
}

public typealias ChronosLearnExperience = ExperienceV2

/// Structured per-slot metadata returned by `routeReadoutV2` and `routeFederated`.
public struct ChronosLearnRoutedSlot: Sendable, Equatable {
    public let score: Float
    public let mSlow: Float
    public let step: Int32
    public let confirmCount: Int32
    public let independentSupportCount: Int32
    public let interpretationRevision: Int32
    public let fromCold: Bool
    public let isTransientException: Bool
    public let epistemicTier: Int32
    public let sourceKind: Int32
    public let toolKind: Int32
    public let federatedOrigin: ChronosLearnFederatedOrigin
    public let observationKind: Int32
    public let outcomeStatus: Int32
    public let eventStartUtcMs: Int64
    public let eventEndUtcMs: Int64
    public let originEventId: String
    public let validStart: String
    public let validEnd: String
    public let knownAt: String
}

/// Query options for `routeReadoutV2` and `routeFederated`.
public struct ChronosLearnRouteOptions: Sendable, Equatable {
    public var routeMode: ChronosLearnRoutingMode
    public var maxSlots: Int32
    public var neighborHops: Int32
    public var validAtIso: String?
    public var knownAtIso: String?
    public var priorToolCall: String?
    public var toolObservation: String?
    public var dHidden: Int32
    public var queryNTok: Int32
    public var queryModalityKind: Int32
    public var queryE0Hidden: [Float]?
    public var queryHmHidden: [Float]?

    public init(
        routeMode: ChronosLearnRoutingMode = .auto,
        maxSlots: Int32 = 4,
        neighborHops: Int32 = 1,
        validAtIso: String? = nil,
        knownAtIso: String? = nil,
        priorToolCall: String? = nil,
        toolObservation: String? = nil,
        dHidden: Int32 = 0,
        queryNTok: Int32 = 0,
        queryModalityKind: Int32 = 0,
        queryE0Hidden: [Float]? = nil,
        queryHmHidden: [Float]? = nil
    ) {
        self.routeMode = routeMode
        self.maxSlots = maxSlots
        self.neighborHops = neighborHops
        self.validAtIso = validAtIso
        self.knownAtIso = knownAtIso
        self.priorToolCall = priorToolCall
        self.toolObservation = toolObservation
        self.dHidden = dHidden
        self.queryNTok = queryNTok
        self.queryModalityKind = queryModalityKind
        self.queryE0Hidden = queryE0Hidden
        self.queryHmHidden = queryHmHidden
    }
}

public struct ChronosLearnReadoutV2Outcome: Sendable, Equatable {
    public let capsule: String
    public let cleanChat: String
    public let slots: [ChronosLearnRoutedSlot]
    public let routedSlotCount: Int32
    public let epistemicSingleObservation: Bool
    public let transientCoexistence: Bool
    public let rehydratedNeuralTraceCount: Int32
    public let capsuleSha256: String
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

public struct ChronosLearnFederatedOutcome: Sendable, Equatable {
    public let capsule: String
    public let slots: [ChronosLearnRoutedSlot]
    public let routedSlotCount: Int32
    public let worldSlotCount: Int32
    public let selfSlotCount: Int32
    public let selfOverrideActive: Bool
    public let capsuleSha256: String
    public let worldHotDigest: String
    public let worldColdDigest: String
    public let selfHotDigest: String
    public let selfColdDigest: String
}

/// Physical Right-to-be-Forgotten (`purgeRecords`) predicate & re-encryption request.
public struct ChronosLearnPurgeRequest: Sendable, Equatable {
    public var scope: ChronosLearnPurgeScope
    public var originEventId: String?
    public var topicExact: String?
    public var sourceExact: String?
    public var observedStartUtcMs: Int64
    public var observedEndUtcMs: Int64
    public var recordTombstones: Bool
    public var pruneUnleasedOldGenerations: Bool
    public var stateDir: String?

    public init(
        scope: ChronosLearnPurgeScope = .auto,
        originEventId: String? = nil,
        topicExact: String? = nil,
        sourceExact: String? = nil,
        observedStartUtcMs: Int64 = -1,
        observedEndUtcMs: Int64 = -1,
        recordTombstones: Bool = true,
        pruneUnleasedOldGenerations: Bool = true,
        stateDir: String? = nil
    ) {
        self.scope = scope
        self.originEventId = originEventId
        self.topicExact = topicExact
        self.sourceExact = sourceExact
        self.observedStartUtcMs = observedStartUtcMs
        self.observedEndUtcMs = observedEndUtcMs
        self.recordTombstones = recordTombstones
        self.pruneUnleasedOldGenerations = pruneUnleasedOldGenerations
        self.stateDir = stateDir
    }
}

public struct ChronosLearnPurgeOutcome: Sendable, Equatable {
    public let purgedHotSlots: Int32
    public let purgedPendingSlots: Int32
    public let purgedColdRecords: Int32
    public let purgedHindsightRecords: Int32
    public let purgedOmegaRecords: Int32
    public let dirtyColdPagesRewritten: Int32
    public let tombstonesRecorded: Int32
    public let committedGenerationId: Int32
    public let oldGenerationFilesUnlinked: Int32
    public let hotBytes: UInt64
    public let coldBytes: UInt64
    public let hotSha256: String
    public let coldSha256: String
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

/// Candidate `Plane A1` item passed to `replayReembed` for lazy upgrade into `Plane A2`.
public struct ChronosLearnReembedItem: Sendable, Equatable {
    public let originEventId: String
    public let source: String
    public let topic: String
    public let text: String
}

public struct ChronosLearnReembedOutcome: Sendable, Equatable {
    public let upgradedHotCount: Int32
    public let upgradedColdCount: Int32
    public let remainingPlaneA1Count: Int32
    public let reinterpretedColdCount: Int32
    public let consolidatedSlotCount: Int32
    public let dirtyColdPagesRewritten: Int32
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

public struct ChronosLearnMergeOutcome: Sendable, Equatable {
    public let mergedGenerationId: Int32
    public let activeSlotCount: Int32
    public let coldRecordCount: Int32
    public let dedupedEventCount: Int32
    public let tombstoneSuppressedCount: Int32
    public let hotBytes: UInt64
    public let coldBytes: UInt64
    public let hotSha256: String
    public let coldSha256: String
    public let hotCognitiveDigest: String
    public let coldRecordsDigest: String
}

/// 8-byte sub-span structural metadata (`ChronosSpanMetaV1` in `chronos_learn.h` `v3`).
public struct ChronosSpanMeta: Sendable, Equatable {
    public var roleOpProto: UInt8
    public var parentSpanIdx: UInt8
    public var salienceQ8: UInt8
    public var spanFlags: UInt8
    public var byteOrBoxStart: UInt16
    public var byteOrBoxEnd: UInt16

    public init(
        roleOpProto: UInt8 = 0,
        parentSpanIdx: UInt8 = 0xFF,
        salienceQ8: UInt8 = 255,
        spanFlags: UInt8 = 0,
        byteOrBoxStart: UInt16 = 0,
        byteOrBoxEnd: UInt16 = 0
    ) {
        self.roleOpProto = roleOpProto
        self.parentSpanIdx = parentSpanIdx
        self.salienceQ8 = salienceQ8
        self.spanFlags = spanFlags
        self.byteOrBoxStart = byteOrBoxStart
        self.byteOrBoxEnd = byteOrBoxEnd
    }
}

/// Candidate slot passed to the out-of-lock Tier-2 pure-latent arbiter callback (`v3`).
public struct ChronosLearnArbiterCandidate: Sendable, Equatable {
    public let originEventId: String
    public let activeSpanCount: Int32
    public let activeSubspanMask: UInt16
    public let originalSpanCount: UInt16
    public let sourceKind: Int32
    public let epistemicPrecision: Float
    public let hEpistemicTier1: Float
    public let deltaValidMs: Int64
    public let spanMeta: [ChronosSpanMeta]
    public let spansZ128: [Float]
}

/// Per-candidate adjudication returned by the Tier-2 pure-latent arbiter callback (`v3`).
public struct ChronosLearnArbiterDecision: Sendable, Equatable {
    public var arbiterClass: Int32
    public var srcMask: UInt16
    public var dstMask: UInt16
    public var calibratedConfidence: Float
    public var generatedTokens: Int32
    public var arbiterModelFp64: UInt64

    public init(
        arbiterClass: Int32,
        srcMask: UInt16 = 0,
        dstMask: UInt16 = 0,
        calibratedConfidence: Float = 0.0,
        generatedTokens: Int32 = 0,
        arbiterModelFp64: UInt64 = 0
    ) {
        self.arbiterClass = arbiterClass
        self.srcMask = srcMask
        self.dstMask = dstMask
        self.calibratedConfidence = calibratedConfidence
        self.generatedTokens = generatedTokens
        self.arbiterModelFp64 = arbiterModelFp64
    }
}

/// Entry from the read-only `U_ask`-sorted `UNRESOLVED_CONFLICT_EDGE` / `EIG` active inquiry queue (`v3`).
public struct ChronosLearnUnresolvedConflict: Sendable, Equatable {
    public let arbiterTier: Int32
    public let srcMask: UInt16
    public let dstMask: UInt16
    public let eig: Float
    public let taskValue: Float
    public let disturbCost: Float
    public let netUtilityUAsk: Float
    public let priorEntropy: Float
    public let calibratedConfidence: Float
    public let tValidEffMs: Int64
    public let tKnownEdgeMs: Int64
    public let srcOriginEventId: String
    public let dstOriginEventId: String
}

/// Wave 4.09 multi-span epistemic fast-kernel & Tier-2 pure-latent arbiter telemetry (`v3`).
public struct ChronosLearnEpistemicTelemetry: Sendable, Equatable {
    public let hasV9ekFastKernel: Bool
    public let tier2Deferred: Bool
    public let v9ekBytes: UInt64
    public let tauAmbig: Float
    public let lastMaxHEpistemic: Float
    public let slotSpanCount: Int32
    public let slotActiveSubspanMask: UInt16
    public let slotSpanMeta: [ChronosSpanMeta]
    public let slotSpansZ128: [Float]
    public let tier1FastKernelInvocations: UInt64
    public let tier2LatentArbiterInvocations: UInt64
    public let tier2DeferredCount: UInt64
    public let tier2GeneratedTextTokens: UInt64
    public let partialSpanSupersedeEdges: UInt64
    public let hardContradictEdges: UInt64
    public let scopedExceptionEdges: UInt64
    public let unresolvedConflictEdges: UInt64
    public let capsuleSubspanRedactionsApplied: UInt64
    public let externalUntrustedTier2SyncTriggers: UInt64
    public let externalUntrustedOverwriteLeaks: UInt64
}

@inline(__always)
private func cStructSize<T>(_ type: T.Type) -> UInt32 {
    UInt32(MemoryLayout<T>.stride)
}

@inline(__always)
private func decodeFixedCCharTuple<T>(_ value: T) -> String {
    withUnsafeBytes(of: value) { rawBuf in
        let ptr = rawBuf.bindMemory(to: UInt8.self)
        let len = ptr.firstIndex(of: 0) ?? ptr.count
        return String(decoding: ptr.prefix(len), as: UTF8.self)
    }
}

@inline(__always)
private func decodeRoutedSlotV2(_ raw: ChronosLearnRoutedSlotV2) -> ChronosLearnRoutedSlot {
    ChronosLearnRoutedSlot(
        score: raw.score,
        mSlow: raw.m_slow,
        step: raw.step,
        confirmCount: raw.confirm_count,
        independentSupportCount: raw.independent_support_count,
        interpretationRevision: raw.interpretation_revision,
        fromCold: raw.from_cold != 0,
        isTransientException: raw.is_transient_exception != 0,
        epistemicTier: raw.epistemic_tier,
        sourceKind: raw.source_kind,
        toolKind: raw.tool_kind,
        federatedOrigin: ChronosLearnFederatedOrigin(rawValue: raw.federated_origin) ?? .world,
        observationKind: raw.observation_kind,
        outcomeStatus: raw.outcome_status,
        eventStartUtcMs: raw.event_start_utc_ms,
        eventEndUtcMs: raw.event_end_utc_ms,
        originEventId: decodeFixedCCharTuple(raw.origin_event_id),
        validStart: decodeFixedCCharTuple(raw.valid_start),
        validEnd: decodeFixedCCharTuple(raw.valid_end),
        knownAt: decodeFixedCCharTuple(raw.known_at)
    )
}

@inline(__always)
private func withOptionalCString<R>(_ value: String?, _ body: (UnsafePointer<CChar>?) throws -> R) rethrows -> R {
    if let value = value, !value.isEmpty {
        return try value.withCString { try body($0) }
    }
    return try body(nil)
}

@inline(__always)
private func withOptionalFloatPointer<R>(_ array: [Float]?, _ body: (UnsafePointer<Float>?) throws -> R) rethrows -> R {
    if let array = array, !array.isEmpty {
        return try array.withUnsafeBufferPointer { try body($0.baseAddress) }
    }
    return try body(nil)
}

private final class LearnReembedBridge {
    let handler: ([ChronosLearnReembedItem], Int32) throws -> (e0: [Float], hm: [Float])
    var caughtError: Error?

    init(handler: @escaping ([ChronosLearnReembedItem], Int32) throws -> (e0: [Float], hm: [Float])) {
        self.handler = handler
    }
}

private let chronosLearnReembedTrampoline: ChronosLearnReembedCallbackV2Fn = {
    userCtx, count, oidsPtr, sourcesPtr, topicsPtr, textsPtr, dVec, e0Out, hmOut in
    guard let userCtx = userCtx,
          let e0Out = e0Out,
          let hmOut = hmOut,
          count > 0,
          dVec > 0 else {
        return -22
    }
    let bridge = Unmanaged<LearnReembedBridge>.fromOpaque(userCtx).takeUnretainedValue()
    let itemCount = Int(count)
    let dim = Int(dVec)
    var items: [ChronosLearnReembedItem] = []
    items.reserveCapacity(itemCount)
    for idx in 0..<itemCount {
        let oid = oidsPtr?[idx].map { String(cString: $0) } ?? ""
        let src = sourcesPtr?[idx].map { String(cString: $0) } ?? ""
        let top = topicsPtr?[idx].map { String(cString: $0) } ?? ""
        let txt = textsPtr?[idx].map { String(cString: $0) } ?? ""
        items.append(ChronosLearnReembedItem(originEventId: oid, source: src, topic: top, text: txt))
    }
    do {
        let vectors = try bridge.handler(items, dVec)
        let expected = itemCount * dim
        guard vectors.e0.count == expected && vectors.hm.count == expected else {
            bridge.caughtError = NSError(
                domain: ChronosLearnSession.errorDomain,
                code: -22,
                userInfo: [
                    NSLocalizedDescriptionKey:
                        "replayReembed callback must return e0 and hm arrays of count \(expected) (got e0=\(vectors.e0.count), hm=\(vectors.hm.count))"
                ]
            )
            return -22
        }
        vectors.e0.withUnsafeBufferPointer { buf in
            if let base = buf.baseAddress {
                e0Out.update(from: base, count: expected)
            }
        }
        vectors.hm.withUnsafeBufferPointer { buf in
            if let base = buf.baseAddress {
                hmOut.update(from: base, count: expected)
            }
        }
        return 0
    } catch {
        bridge.caughtError = error
        return -22
    }
}

private final class LearnLatentArbiterBridge {
    typealias ArbiterHandler = @Sendable (
        [ChronosLearnArbiterCandidate],
        Int32,
        Int32,
        Float,
        [ChronosSpanMeta],
        [Float]
    ) -> (rc: Int32, decisions: [ChronosLearnArbiterDecision])
    typealias EvictHandler = @Sendable (String) -> Void

    let arbiter: ArbiterHandler?
    let evict: EvictHandler?

    init(arbiter: ArbiterHandler?, evict: EvictHandler?) {
        self.arbiter = arbiter
        self.evict = evict
    }
}

private let chronosLearnLatentArbiterTrampoline: ChronosLearnLatentArbiterCallbackV3Fn = {
    userCtx, candCount, candsPtr, newSpanCount, newSrcKind, newPrec, newMetaPtr, newSpansPtr, decisionsOut in
    guard let userCtx = userCtx,
          let candsPtr = candsPtr,
          let newMetaPtr = newMetaPtr,
          let newSpansPtr = newSpansPtr,
          let decisionsOut = decisionsOut,
          candCount > 0,
          candCount <= CHRONOS_LEARN_MAX_ARBITER_CANDIDATES_V3,
          newSpanCount > 0,
          newSpanCount <= CHRONOS_LEARN_MAX_SPANS_V3 else {
        return -22
    }
    let bridge = Unmanaged<LearnLatentArbiterBridge>.fromOpaque(userCtx).takeUnretainedValue()
    guard let handler = bridge.arbiter else {
        return 1
    }
    let mCnt = Int(candCount)
    var cands: [ChronosLearnArbiterCandidate] = []
    cands.reserveCapacity(mCnt)
    for idx in 0..<mCnt {
        let raw = candsPtr[idx]
        let km = max(1, min(Int(raw.active_span_count), Int(CHRONOS_LEARN_MAX_SPANS_V3)))
        let metas: [ChronosSpanMeta] = withUnsafeBytes(of: raw.span_meta) { rawBuf in
            let ptr = rawBuf.bindMemory(to: ChronosSpanMetaV1.self)
            var arr: [ChronosSpanMeta] = []
            arr.reserveCapacity(km)
            for j in 0..<km {
                let mj = ptr[j]
                arr.append(
                    ChronosSpanMeta(
                        roleOpProto: mj.role_op_proto,
                        parentSpanIdx: mj.parent_span_idx,
                        salienceQ8: mj.salience_q8,
                        spanFlags: mj.span_flags,
                        byteOrBoxStart: mj.byte_or_box_start,
                        byteOrBoxEnd: mj.byte_or_box_end
                    )
                )
            }
            return arr
        }
        let spans: [Float] = withUnsafeBytes(of: raw.spans_z128) { rawBuf in
            let ptr = rawBuf.bindMemory(to: Float.self)
            return Array(ptr.prefix(km * Int(CHRONOS_LEARN_SPAN_DIM_V3)))
        }
        cands.append(
            ChronosLearnArbiterCandidate(
                originEventId: decodeFixedCCharTuple(raw.origin_event_id),
                activeSpanCount: Int32(km),
                activeSubspanMask: raw.active_subspan_mask,
                originalSpanCount: raw.original_span_count,
                sourceKind: raw.source_kind,
                epistemicPrecision: raw.epistemic_precision,
                hEpistemicTier1: raw.h_epistemic_tier1,
                deltaValidMs: raw.delta_valid_ms,
                spanMeta: metas,
                spansZ128: spans
            )
        )
    }
    let nk = Int(newSpanCount)
    var newMetas: [ChronosSpanMeta] = []
    newMetas.reserveCapacity(nk)
    for k in 0..<nk {
        let mk = newMetaPtr[k]
        newMetas.append(
            ChronosSpanMeta(
                roleOpProto: mk.role_op_proto,
                parentSpanIdx: mk.parent_span_idx,
                salienceQ8: mk.salience_q8,
                spanFlags: mk.span_flags,
                byteOrBoxStart: mk.byte_or_box_start,
                byteOrBoxEnd: mk.byte_or_box_end
            )
        )
    }
    let newSpans = Array(UnsafeBufferPointer(start: newSpansPtr, count: nk * Int(CHRONOS_LEARN_SPAN_DIM_V3)))
    let res = handler(cands, newSpanCount, newSrcKind, newPrec, newMetas, newSpans)
    if res.rc != 0 {
        return res.rc
    }
    guard res.decisions.count >= mCnt else {
        return -22
    }
    for idx in 0..<mCnt {
        let d = res.decisions[idx]
        decisionsOut[idx] = ChronosLearnArbiterDecisionV3(
            arbiter_class: d.arbiterClass,
            src_mask: d.srcMask,
            dst_mask: d.dstMask,
            calibrated_confidence: d.calibratedConfidence,
            generated_tokens: d.generatedTokens,
            arbiter_model_fp64: d.arbiterModelFp64
        )
    }
    return 0
}

private let chronosLearnFastStateEvictTrampoline: ChronosLearnFastStateEvictCallbackV3Fn = {
    userCtx, oidCStr in
    guard let userCtx = userCtx else { return }
    let bridge = Unmanaged<LearnLatentArbiterBridge>.fromOpaque(userCtx).takeUnretainedValue()
    let oid = oidCStr.map { String(cString: $0) } ?? ""
    bridge.evict?(oid)
}

/// Standalone Apple Swift Continual-Learning SDK (`ChronosLearnKit`, `macOS` / `iOS` / `watchOS`)
/// wrapping `libchronos_learn` (`H/C` cognition, `自省/回放/自指`, `V9CX` paged cold storage & causal hindsight,
/// `.v9rk` role-decoupled coupling, `world × self` federated routing, RTBF `purge`, `Plane A1 -> A2` lazy re-embed,
/// and zero-knowledge `retained_branch` merge).
public final class ChronosLearnSession: @unchecked Sendable {
    public typealias Experience = ExperienceV2

    public static let errorDomain = "ChronosLearnKit.SessionError"

    public static var abiVersion: UInt32 {
        chronos_learn_abi_version()
    }

    public static var abiV2Version: UInt32 {
        CHRONOS_LEARN_ABI_V2_VERSION
    }

    public static var abiV3Version: UInt32 {
        CHRONOS_LEARN_ABI_V3_VERSION
    }

    public static let hotBundleSchemaVersion: Int32 = Int32(CHRONOS_LEARN_HOT_BUNDLE_SCHEMA_VERSION)
    public static let coldBundleSchemaVersion: Int32 = Int32(CHRONOS_LEARN_COLD_BUNDLE_SCHEMA_VERSION)

    public static func resolveTierProfile(_ tier: ChronosLearnTier = .standard) throws -> ChronosLearnTierInfo {
        var prof = ChronosLearnTierProfile()
        prof.struct_size = cStructSize(ChronosLearnTierProfile.self)
        prof.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc = chronos_learn_resolve_tier_profile(tier.rawValue, &prof)
        if rc != 0 {
            throw makeError(rc: rc, fallback: "chronos_learn_resolve_tier_profile failed")
        }
        return ChronosLearnTierInfo(
            tier: ChronosLearnTier(rawValue: prof.tier_kind) ?? tier,
            dModel: prof.d_model,
            dRaw: prof.d_raw,
            maxHotSlots: prof.max_hot_slots,
            defaultColdMaxRecords: prof.default_cold_max_records,
            binarySchemaCoupled: prof.binary_schema_coupled != 0,
            hotBundleMaxBytes: prof.hot_bundle_max_bytes,
            defaultColdMaxBytes: prof.default_cold_max_bytes,
            tierName: decodeFixedCCharTuple(prof.tier_name),
            placeholderProfile: decodeFixedCCharTuple(prof.placeholder_profile)
        )
    }

    public static func verifyOutboundWireJson(_ wireJson: String) throws {
        let rc = wireJson.withCString { cstr in
            chronos_learn_zk_verify_outbound_wire_json(cstr)
        }
        if rc != 0 {
            throw makeError(rc: rc, fallback: "chronos_learn_zk_verify_outbound_wire_json rejected payload")
        }
    }

    /// Gets or creates this device's sovereign `X25519` public identity token (`chrpk1_<43-char-base64url>`).
    public static func devicePublicKey(keystoreDir: String? = nil) throws -> String {
        var buf = [CChar](repeating: 0, count: 128)
        let rc: Int32 = withOptionalCString(keystoreDir) { ksCStr in
            buf.withUnsafeMutableBufferPointer { bPtr in
                chronos_learn_device_get_or_create_pubkey(ksCStr, bPtr.baseAddress, bPtr.count)
            }
        }
        if rc != 0 {
            throw makeError(rc: rc, fallback: "chronos_learn_device_get_or_create_pubkey failed")
        }
        return String(cString: buf)
    }

    /// Unwraps and installs a zero-raw-key portable bundle (`passphrase_pbkdf2_v1` or `device_x25519_v1`)
    /// into `targetStateDir` and the local keystore.
    @discardableResult
    public static func importBundle(
        from bundlePath: String,
        to targetStateDir: String,
        passphrase: String? = nil,
        keystoreDir: String? = nil
    ) throws -> ChronosLearnPersistenceOutcome {
        var rec = ChronosLearnPersistenceReceipt()
        rec.struct_size = cStructSize(ChronosLearnPersistenceReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc: Int32 = bundlePath.withCString { bCStr in
            targetStateDir.withCString { dstCStr in
                withOptionalCString(passphrase) { passCStr in
                    withOptionalCString(keystoreDir) { ksCStr in
                        chronos_learn_import_portable_bundle(bCStr, dstCStr, passCStr, ksCStr, &rec)
                    }
                }
            }
        }
        if rc != 0 {
            throw makeError(rc: rc, fallback: "chronos_learn_import_portable_bundle failed")
        }
        return ChronosLearnPersistenceOutcome(
            generationId: rec.generation_id,
            hotSchemaVersion: rec.hot_schema_version,
            rolledBack: rec.rolled_back != 0,
            hotBytes: rec.hot_bytes,
            coldBytes: rec.cold_bytes,
            hotSha256: decodeFixedCCharTuple(rec.hot_sha256),
            coldSha256: decodeFixedCCharTuple(rec.cold_sha256)
        )
    }

    fileprivate static func makeError(rc: Int32, fallback: String) -> NSError {
        let detail = chronos_learn_last_error().map { String(cString: $0) } ?? fallback
        return NSError(
            domain: errorDomain,
            code: Int(rc == 0 ? -1 : rc),
            userInfo: [NSLocalizedDescriptionKey: "\(detail) (rc=\(rc))"]
        )
    }

    private static func validateDualHiddenBuffers(
        e0: [Float]?,
        hm: [Float]?,
        dHidden: Int32,
        nTok: Int32,
        context: String
    ) throws {
        if e0 == nil && hm == nil {
            return
        }
        guard let e0 = e0, let hm = hm else {
            throw NSError(
                domain: errorDomain,
                code: -22,
                userInfo: [NSLocalizedDescriptionKey: "\(context): e0 and hm hidden buffers must both be provided or both nil"]
            )
        }
        let rawTok = Int(nTok & 0x0000FFFF)
        let hasNll = (nTok & 0x04000000) != 0
        let hasHash = (nTok & 0x08000000) != 0
        let hasBytespan = (nTok & 0x10000000) != 0
        guard dHidden > 0 && rawTok > 0 && rawTok <= 2048 else {
            throw NSError(
                domain: errorDomain,
                code: -22,
                userInfo: [NSLocalizedDescriptionKey: "\(context): invalid dHidden=\(dHidden) or nTok=\(nTok)"]
            )
        }
        let baseFloats = Int(dHidden) * rawTok
        let expectedE0 = baseFloats + (hasHash ? (2 * rawTok) : 0) + (hasBytespan ? rawTok : 0)
        let expectedHm = baseFloats + (hasNll ? rawTok : 0)
        guard e0.count >= expectedE0 && hm.count >= expectedHm else {
            throw NSError(
                domain: errorDomain,
                code: -22,
                userInfo: [
                    NSLocalizedDescriptionKey:
                        "\(context): hidden buffers shorter than required (e0>=\(expectedE0), hm>=\(expectedHm)); got e0=\(e0.count), hm=\(hm.count)"
                ]
            )
        }
    }

    private let lock = NSRecursiveLock()
    private var session: OpaquePointer?
    private var isClosed: Bool = false
    private var arbiterBridge: Unmanaged<LearnLatentArbiterBridge>?

    public init(
        ownerKey: String? = nil,
        projectionKey: String? = nil,
        sketchKey: String? = nil,
        tier: ChronosLearnTier = .standard,
        dRaw: Int32 = 0,
        dModel: Int32 = 0,
        maxHotSlots: Int32 = 0,
        maxColdRecords: Int32 = 0,
        maxColdBytes: UInt64 = 0,
        enableAwakeMicroSwr: Bool = true,
        stateDir: String? = nil,
        v9rkPath: String? = nil
    ) throws {
        var cfg = ChronosLearnConfig()
        _ = chronos_learn_config_init_default(&cfg)
        cfg.tier_kind = tier.rawValue
        cfg.d_raw = dRaw
        cfg.d_model = dModel
        cfg.max_hot_slots = maxHotSlots
        cfg.max_cold_records = maxColdRecords
        cfg.max_cold_bytes = maxColdBytes
        cfg.enable_awake_micro_swr = enableAwakeMicroSwr ? 1 : 0

        var rawSession: OpaquePointer?
        let rc: Int32 = withOptionalCString(ownerKey) { okCStr in
            withOptionalCString(projectionKey) { pkCStr in
                withOptionalCString(sketchKey) { skCStr in
                    withOptionalCString(stateDir) { sdCStr in
                        withOptionalCString(v9rkPath) { vCStr in
                            cfg.owner_key_utf8 = okCStr
                            cfg.projection_key_utf8 = pkCStr
                            cfg.sketch_key_utf8 = skCStr
                            cfg.state_dir_optional_utf8 = sdCStr
                            cfg.v9rk_path_optional_utf8 = vCStr
                            return chronos_learn_session_create(&cfg, &rawSession)
                        }
                    }
                }
            }
        }
        if rc != 0 || rawSession == nil {
            throw Self.makeError(rc: rc == 0 ? -2 : rc, fallback: "chronos_learn_session_create failed")
        }
        self.session = rawSession
    }

    deinit {
        close()
    }

    private func requireSessionLocked() throws -> OpaquePointer {
        if isClosed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosLearnSession is closed"]
            )
        }
        guard let s = session else {
            throw NSError(
                domain: Self.errorDomain,
                code: -1,
                userInfo: [NSLocalizedDescriptionKey: "Null ChronosLearnSession handle"]
            )
        }
        return s
    }

    public func close() {
        lock.lock()
        defer { lock.unlock() }
        if !isClosed {
            isClosed = true
            if let s = session {
                _ = chronos_learn_set_latent_arbiter_callback_v3(s, nil, nil, nil, 0.42)
                chronos_learn_session_destroy(s)
                session = nil
            }
            if let retained = arbiterBridge {
                retained.release()
                arbiterBridge = nil
            }
        }
    }

    public func info() throws -> ChronosLearnInfo {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var raw = ChronosLearnSessionInfo()
        raw.struct_size = cStructSize(ChronosLearnSessionInfo.self)
        raw.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc = chronos_learn_session_get_info(s, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_session_get_info failed")
        }
        return ChronosLearnInfo(
            dRaw: raw.d_raw,
            dModel: raw.d_model,
            maxHotSlots: raw.max_hot_slots,
            activeSlotCount: raw.active_slot_count,
            coldRecordCount: raw.cold_record_count,
            coldNeuralTraceCount: raw.cold_neural_trace_count,
            hindsightEpisodicCount: raw.hindsight_episodic_count,
            hindsightCapsuleCount: raw.hindsight_capsule_count,
            hasV9rkBridge: raw.has_v9rk_bridge != 0,
            v9rkDem: raw.v9rk_d_em,
            currentGenerationId: raw.current_generation_id,
            hotBundleSchemaVersion: raw.hot_bundle_schema_version,
            coldBundleSchemaVersion: raw.cold_bundle_schema_version,
            autonomousMicroSwrEnabled: raw.autonomous_micro_swr_enabled != 0,
            hotBundleMaxBytes: raw.hot_bundle_max_bytes,
            maxColdBytes: raw.max_cold_bytes,
            hindsightMainPathInvocations: raw.hindsight_main_path_invocations,
            hindsightMainPathHits: raw.hindsight_main_path_hits,
            hotCognitiveDigest: decodeFixedCCharTuple(raw.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(raw.cold_records_digest)
        )
    }

    public func ingestObservation(
        source: String,
        sourceKind: Int32 = 0,
        timestampUtcIso: String,
        topic: String,
        text: String
    ) throws -> ChronosLearnIngestOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var rec = ChronosLearnIngestReceipt()
        rec.struct_size = cStructSize(ChronosLearnIngestReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc = source.withCString { srcCStr in
            timestampUtcIso.withCString { tsCStr in
                topic.withCString { topCStr in
                    text.withCString { txtCStr in
                        chronos_learn_ingest_observation(s, srcCStr, sourceKind, tsCStr, topCStr, txtCStr, &rec)
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_ingest_observation failed")
        }
        return ChronosLearnIngestOutcome(
            relationToPrior: rec.relation_to_prior,
            activeSlotCount: rec.active_slot_count,
            coldRecordCount: rec.cold_record_count,
            autonomousSwrTriggered: rec.autonomous_swr_triggered != 0,
            originEventId: decodeFixedCCharTuple(rec.origin_event_id),
            hotCognitiveDigest: decodeFixedCCharTuple(rec.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(rec.cold_records_digest)
        )
    }

    public func routeReadout(
        query: String,
        routeMode: Int32 = 1,
        validAtIso: String? = nil,
        knownAtIso: String? = nil,
        maxSlots: Int32 = 4,
        maxCapsuleBytes: Int = 32768
    ) throws -> ChronosLearnReadoutOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let cap = max(256, maxCapsuleBytes)
        var buf = [CChar](repeating: 0, count: cap)
        var res = ChronosLearnReadoutResult()
        res.struct_size = cStructSize(ChronosLearnReadoutResult.self)
        res.contract_version = CHRONOS_LEARN_ABI_VERSION

        let vStr = validAtIso ?? ""
        let kStr = knownAtIso ?? ""
        let rc = query.withCString { qCStr in
            vStr.withCString { vCStr in
                kStr.withCString { kCStr in
                    buf.withUnsafeMutableBufferPointer { bPtr in
                        chronos_learn_route_readout(
                            s,
                            qCStr,
                            routeMode,
                            vStr.isEmpty ? nil : vCStr,
                            kStr.isEmpty ? nil : kCStr,
                            maxSlots,
                            bPtr.baseAddress,
                            bPtr.count,
                            &res
                        )
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_route_readout failed")
        }
        return ChronosLearnReadoutOutcome(
            capsule: String(cString: buf),
            routedSlotCount: res.routed_slot_count,
            epistemicSingleObservation: res.epistemic_single_observation != 0,
            transientCoexistence: res.transient_coexistence != 0,
            rehydratedNeuralTraceCount: res.rehydrated_neural_trace_count,
            capsuleSha256: decodeFixedCCharTuple(res.capsule_sha256),
            hotCognitiveDigest: decodeFixedCCharTuple(res.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(res.cold_records_digest)
        )
    }

    public func introspect(
        sourceFilter: String? = nil,
        includeCold: Bool = true,
        limit: Int32 = 32,
        offset: Int32 = 0,
        maxJsonBytes: Int = 65536
    ) throws -> String {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var buf = [CChar](repeating: 0, count: max(1024, maxJsonBytes))
        let fStr = sourceFilter ?? ""
        let rc = fStr.withCString { fCStr in
            buf.withUnsafeMutableBufferPointer { bPtr in
                chronos_learn_introspect(
                    s,
                    fStr.isEmpty ? nil : fCStr,
                    includeCold ? 1 : 0,
                    limit,
                    offset,
                    bPtr.baseAddress,
                    bPtr.count
                )
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_introspect failed")
        }
        return String(cString: buf)
    }

    public func replay(
        clue: String? = nil,
        nowUtcIso: String,
        phaseLevel: Int32 = 1
    ) throws -> ChronosLearnReplayOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var rec = ChronosLearnReplayReceipt()
        rec.struct_size = cStructSize(ChronosLearnReplayReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        let cStr = clue ?? ""
        let rc = cStr.withCString { clueCStr in
            nowUtcIso.withCString { nowCStr in
                chronos_learn_replay(s, cStr.isEmpty ? nil : clueCStr, nowCStr, phaseLevel, &rec)
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_replay failed")
        }
        return ChronosLearnReplayOutcome(
            reinterpretedColdCount: rec.reinterpreted_cold_count,
            consolidatedSlotCount: rec.consolidated_slot_count,
            phaseLevel: rec.phase_level,
            hotCognitiveDigest: decodeFixedCCharTuple(rec.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(rec.cold_records_digest)
        )
    }

    public func setSelfInvariant(
        entityKey: String,
        holderKey: String,
        quantity: Float,
        confidence: Float
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = entityKey.withCString { eCStr in
            holderKey.withCString { hCStr in
                chronos_learn_self_set_invariant(s, eCStr, hCStr, quantity, confidence)
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_self_set_invariant failed")
        }
    }

    public func querySelfInvariant(entityKey: String) throws -> String {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var buf = [CChar](repeating: 0, count: 1024)
        let rc = entityKey.withCString { eCStr in
            buf.withUnsafeMutableBufferPointer { bPtr in
                chronos_learn_self_query_invariant(s, eCStr, bPtr.baseAddress, bPtr.count)
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_self_query_invariant failed")
        }
        return String(cString: buf)
    }

    public func syncInteroception(
        nowUtcIso: String,
        thermalLoad: Float,
        memoryPressure: Float,
        batteryLevel: Float
    ) throws -> Int32 {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var updated: Int32 = 0
        let rc = nowUtcIso.withCString { nowCStr in
            chronos_learn_self_sync_interoception(s, nowCStr, thermalLoad, memoryPressure, batteryLevel, &updated)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_self_sync_interoception failed")
        }
        return updated
    }

    public func setSelfIntent(
        intentId: String,
        triggerCondition: String,
        actionSummary: String,
        nowUtcIso: String,
        horizonMinutes: Double
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = intentId.withCString { idCStr in
            triggerCondition.withCString { trigCStr in
                actionSummary.withCString { actCStr in
                    nowUtcIso.withCString { nowCStr in
                        chronos_learn_self_set_intent(s, idCStr, trigCStr, actCStr, nowCStr, horizonMinutes)
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_self_set_intent failed")
        }
    }

    public func observeHindsightTransition(
        prevSpans: [String],
        action: String,
        nextSpans: [String],
        stepIdx: Int32,
        timestampUtcIso: String? = nil,
        locus: String? = nil
    ) throws -> (progressing: Bool, capsuleCount: Int32) {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let prevData = prevSpans.map { Array($0.utf8CString) }
        let nextData = nextSpans.map { Array($0.utf8CString) }
        var prevPtrs = [UnsafePointer<CChar>?](repeating: nil, count: prevData.count)
        var nextPtrs = [UnsafePointer<CChar>?](repeating: nil, count: nextData.count)

        var progressing: Int32 = 0
        var capCount: Int32 = 0
        let tsStr = timestampUtcIso ?? ""
        let locStr = locus ?? ""

        for i in 0..<prevData.count {
            prevData[i].withUnsafeBufferPointer { prevPtrs[i] = $0.baseAddress }
        }
        for i in 0..<nextData.count {
            nextData[i].withUnsafeBufferPointer { nextPtrs[i] = $0.baseAddress }
        }

        let rc = withExtendedLifetime((prevData, nextData)) {
            action.withCString { actCStr in
                tsStr.withCString { tsCStr in
                    locStr.withCString { locCStr in
                        prevPtrs.withUnsafeBufferPointer { pBuf in
                            nextPtrs.withUnsafeBufferPointer { nBuf in
                                chronos_learn_hindsight_observe_transition(
                                    s,
                                    pBuf.baseAddress,
                                    Int32(prevData.count),
                                    actCStr,
                                    nBuf.baseAddress,
                                    Int32(nextData.count),
                                    stepIdx,
                                    tsStr.isEmpty ? nil : tsCStr,
                                    locStr.isEmpty ? nil : locCStr,
                                    &progressing,
                                    &capCount
                                )
                            }
                        }
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_hindsight_observe_transition failed")
        }
        return (progressing != 0, capCount)
    }

    public func loadV9rkBridge(path: String) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = path.withCString { pCStr in
            chronos_learn_load_v9rk_bridge(s, pCStr)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_load_v9rk_bridge failed")
        }
    }

    public func saveV9rkBridge(path: String) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = path.withCString { pCStr in
            chronos_learn_save_v9rk_bridge(s, pCStr)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_save_v9rk_bridge failed")
        }
    }

    public func saveGeneration(stateDir: String, generationId: Int32) throws -> ChronosLearnPersistenceOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var rec = ChronosLearnPersistenceReceipt()
        rec.struct_size = cStructSize(ChronosLearnPersistenceReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc = stateDir.withCString { dCStr in
            chronos_learn_save_generation(s, dCStr, generationId, &rec)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_save_generation failed")
        }
        return ChronosLearnPersistenceOutcome(
            generationId: rec.generation_id,
            hotSchemaVersion: rec.hot_schema_version,
            rolledBack: rec.rolled_back != 0,
            hotBytes: rec.hot_bytes,
            coldBytes: rec.cold_bytes,
            hotSha256: decodeFixedCCharTuple(rec.hot_sha256),
            coldSha256: decodeFixedCCharTuple(rec.cold_sha256)
        )
    }

    public func loadGeneration(stateDir: String, allowRollback: Bool = true) throws -> ChronosLearnPersistenceOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var rec = ChronosLearnPersistenceReceipt()
        rec.struct_size = cStructSize(ChronosLearnPersistenceReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc = stateDir.withCString { dCStr in
            chronos_learn_load_generation(s, dCStr, allowRollback ? 1 : 0, &rec)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_load_generation failed")
        }
        return ChronosLearnPersistenceOutcome(
            generationId: rec.generation_id,
            hotSchemaVersion: rec.hot_schema_version,
            rolledBack: rec.rolled_back != 0,
            hotBytes: rec.hot_bytes,
            coldBytes: rec.cold_bytes,
            hotSha256: decodeFixedCCharTuple(rec.hot_sha256),
            coldSha256: decodeFixedCCharTuple(rec.cold_sha256)
        )
    }

    public func exportZkRelayEnvelope(
        stateDir: String,
        spaceId: String? = nil,
        deviceId: String? = nil,
        maxEnvelopeBytes: Int = 24 * 1024 * 1024
    ) throws -> String {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var buf = [CChar](repeating: 0, count: max(65536, maxEnvelopeBytes))
        let spcStr = spaceId ?? ""
        let devStr = deviceId ?? ""
        let rc = stateDir.withCString { dCStr in
            spcStr.withCString { spcCStr in
                devStr.withCString { devCStr in
                    buf.withUnsafeMutableBufferPointer { bPtr in
                        chronos_learn_zk_export_relay_envelope(
                            s,
                            dCStr,
                            spcStr.isEmpty ? nil : spcCStr,
                            devStr.isEmpty ? nil : devCStr,
                            bPtr.baseAddress,
                            bPtr.count
                        )
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_zk_export_relay_envelope failed")
        }
        return String(cString: buf)
    }

    public func restoreZkRelayEnvelope(
        envelopeJson: String,
        targetStateDir: String,
        installMode: Int32 = 0
    ) throws -> ChronosLearnPersistenceOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var rec = ChronosLearnPersistenceReceipt()
        rec.struct_size = cStructSize(ChronosLearnPersistenceReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_VERSION
        let rc = envelopeJson.withCString { envCStr in
            targetStateDir.withCString { dstCStr in
                chronos_learn_zk_restore_relay_envelope(s, envCStr, dstCStr, installMode, &rec)
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_zk_restore_relay_envelope failed")
        }
        return ChronosLearnPersistenceOutcome(
            generationId: rec.generation_id,
            hotSchemaVersion: rec.hot_schema_version,
            rolledBack: rec.rolled_back != 0,
            hotBytes: rec.hot_bytes,
            coldBytes: rec.cold_bytes,
            hotSha256: decodeFixedCCharTuple(rec.hot_sha256),
            coldSha256: decodeFixedCCharTuple(rec.cold_sha256)
        )
    }

    /// Exports encrypted `H/C` cognition and AEAD-wrapped `owner_key` into a single portable bundle file
    /// (`passphrase` or `recipientDevicePubkey`, zero raw-key exposure).
    public func exportBundle(
        stateDir: String? = nil,
        to bundlePath: String,
        passphrase: String? = nil,
        recipientDevicePubkey: String? = nil
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc: Int32 = withOptionalCString(stateDir) { sdCStr in
            bundlePath.withCString { outCStr in
                withOptionalCString(passphrase) { passCStr in
                    withOptionalCString(recipientDevicePubkey) { peerCStr in
                        chronos_learn_export_portable_bundle(s, sdCStr, outCStr, passCStr, peerCStr)
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_export_portable_bundle failed")
        }
    }

    // =========================================================================
    // Wave 3.6 Additive `v2` System Closure Surface (100% v1 Backward-Compatible)
    // =========================================================================

    /// Configures the epistemic capsule formatter (`structuredAntiBleed = 3` eliminates small-model cross-entity bleed).
    public func setCapsuleFormat(_ format: ChronosLearnCapsuleFormat = .structuredAntiBleed) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = chronos_learn_set_capsule_format_v2(s, format.rawValue)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_set_capsule_format_v2 failed")
        }
    }

    /// Enables or updates `V9CX` `v2` `16 KiB` page-addressable `pread` cold storage and bounded LRU cache.
    public func configureColdPaging(
        enabled: Bool = true,
        maxLruPages: Int32 = 32,
        resetCounters: Bool = false
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = chronos_learn_configure_cold_paging_v2(
            s,
            enabled ? 1 : 0,
            maxLruPages,
            resetCounters ? 1 : 0
        )
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_configure_cold_paging_v2 failed")
        }
    }

    /// Reads resident `24 B` cold directory RAM, `pread` LRU cache usage, and sublinear page-skip counters.
    public func getColdPagingStats() throws -> ChronosLearnColdPagingStats {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var raw = ChronosLearnColdPagingStatsV2()
        raw.struct_size = cStructSize(ChronosLearnColdPagingStatsV2.self)
        raw.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        let rc = chronos_learn_get_cold_paging_stats_v2(s, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_get_cold_paging_stats_v2 failed")
        }
        return ChronosLearnColdPagingStats(
            pagedEnabled: raw.paged_enabled != 0,
            pagedMounted: raw.paged_mounted != 0,
            totalPages: raw.total_pages,
            residentDirEntries: raw.resident_dir_entries,
            lruCachedPages: raw.lru_cached_pages,
            maxLruPages: raw.max_lru_pages,
            residentDirRamBytes: raw.resident_dir_ram_bytes,
            lruCacheRamBytes: raw.lru_cache_ram_bytes,
            preadPageDecrypts: raw.pread_page_decrypts,
            lruCacheHits: raw.lru_cache_hits,
            sublinearPagesSkipped: raw.sublinear_pages_skipped,
            dirtyPageRewrites: raw.dirty_page_rewrites,
            fullColdRecordsUnpacked: raw.full_cold_records_unpacked
        )
    }

    /// Ingests a full-capability `ExperienceV2` (`LOCAL_FOV`, `spatialLocus`, bitemporal windows, continuous `(e0, hm)`, `outcomeStatus`).
    public func ingestExperience(_ experience: ExperienceV2) throws -> ChronosLearnIngestOutcome {
        try Self.validateDualHiddenBuffers(
            e0: experience.e0Hidden,
            hm: experience.hmHidden,
            dHidden: experience.dHidden,
            nTok: experience.nTok,
            context: "ingestExperience"
        )
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var rec = ChronosLearnIngestReceipt()
        rec.struct_size = cStructSize(ChronosLearnIngestReceipt.self)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        // Resolve the Swift convenience default once, before the core assigns an event ID.
        // User-supplied timestamps retain their original offset and precision.
        let observedAtUtc: String
        if experience.observedAtUtc == "NOW" {
            let formatter = ISO8601DateFormatter()
            formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            observedAtUtc = formatter.string(from: Date())
        } else {
            observedAtUtc = experience.observedAtUtc
        }

        let rc: Int32 = experience.source.withCString { srcCStr in
            observedAtUtc.withCString { obsCStr in
                experience.topic.withCString { topCStr in
                    experience.text.withCString { txtCStr in
                        withOptionalCString(experience.ingestedAtUtc) { ingCStr in
                            withOptionalCString(experience.eventStartUtc) { startCStr in
                                withOptionalCString(experience.eventEndUtc) { endCStr in
                                    withOptionalCString(experience.spatialLocus) { locCStr in
                                        withOptionalCString(experience.modality) { modCStr in
                                            withOptionalCString(experience.stateFingerprint) { fpCStr in
                                                withOptionalFloatPointer(experience.e0Hidden) { e0Ptr in
                                                    withOptionalFloatPointer(experience.hmHidden) { hmPtr in
                                                        var raw = ChronosLearnExperienceV2()
                                                        raw.struct_size = cStructSize(ChronosLearnExperienceV2.self)
                                                        raw.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
                                                        raw.source_kind = experience.sourceKind.rawValue
                                                        raw.observation_kind = experience.observationKind.rawValue
                                                        raw.spatial_scope = experience.spatialScope.rawValue
                                                        raw.sensitivity = experience.sensitivity
                                                        raw.valid_ttl_sec = experience.validTtlSec
                                                        raw.outcome_status = experience.outcomeStatus.rawValue
                                                        raw.archival_policy = experience.archivalPolicy.rawValue
                                                        raw.d_hidden = (e0Ptr != nil && hmPtr != nil) ? experience.dHidden : 0
                                                        raw.n_tok = (e0Ptr != nil && hmPtr != nil) ? experience.nTok : 0
                                                        raw.epistemic_precision = experience.epistemicPrecision
                                                        raw.source_utf8 = srcCStr
                                                        raw.observed_at_utc_utf8 = obsCStr
                                                        raw.ingested_at_utc_optional_utf8 = ingCStr
                                                        raw.event_start_utc_optional_utf8 = startCStr
                                                        raw.event_end_utc_optional_utf8 = endCStr
                                                        raw.spatial_locus_optional_utf8 = locCStr
                                                        raw.modality_optional_utf8 = modCStr
                                                        raw.state_fingerprint_optional_utf8 = fpCStr
                                                        raw.topic_utf8 = topCStr
                                                        raw.text_utf8 = txtCStr
                                                        raw.e0_hidden_optional = e0Ptr
                                                        raw.hm_hidden_optional = hmPtr
                                                        raw.fragment_idx = experience.fragmentIdx
                                                        raw.byte_span_start = experience.byteSpanStart
                                                        raw.byte_span_end = experience.byteSpanEnd
                                                        return withOptionalCString(experience.episodeId) { episode in
                                                            withOptionalCString(experience.receiptSource) { reporter in
                                                                raw.episode_id_optional_utf8 = episode
                                                                raw.receipt_source_optional_utf8 = reporter
                                                                return chronos_learn_ingest_experience_v2(s, &raw, &rec)
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_ingest_experience_v2 failed")
        }
        return ChronosLearnIngestOutcome(
            relationToPrior: rec.relation_to_prior,
            activeSlotCount: rec.active_slot_count,
            coldRecordCount: rec.cold_record_count,
            autonomousSwrTriggered: rec.autonomous_swr_triggered != 0,
            originEventId: decodeFixedCCharTuple(rec.origin_event_id),
            hotCognitiveDigest: decodeFixedCCharTuple(rec.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(rec.cold_records_digest)
        )
    }

    public func ingestExperienceV2(_ experience: ExperienceV2) throws -> ChronosLearnIngestOutcome {
        try ingestExperience(experience)
    }

    /// Routes query against Hot `H` / paged Cold `C` via `chronos_learn_route_readout_v2`, returning capsule, clean chat, and per-slot provenance.
    public func routeReadoutV2(
        query: String,
        options: ChronosLearnRouteOptions = ChronosLearnRouteOptions(),
        maxCapsuleBytes: Int = 32768,
        includeCleanChat: Bool = false,
        maxSlotsOut: Int32 = 8
    ) throws -> ChronosLearnReadoutV2Outcome {
        try Self.validateDualHiddenBuffers(
            e0: options.queryE0Hidden,
            hm: options.queryHmHidden,
            dHidden: options.dHidden,
            nTok: options.queryNTok,
            context: "routeReadoutV2"
        )
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        let capBytes = max(256, maxCapsuleBytes)
        var capBuf = [CChar](repeating: 0, count: capBytes)
        var cleanBuf = [CChar](repeating: 0, count: includeCleanChat ? capBytes : 0)
        let slotsCap = max(Int32(0), maxSlotsOut)
        var slotProto = ChronosLearnRoutedSlotV2()
        slotProto.struct_size = cStructSize(ChronosLearnRoutedSlotV2.self)
        slotProto.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        var rawSlots = [ChronosLearnRoutedSlotV2](repeating: slotProto, count: Int(slotsCap))

        var res = ChronosLearnReadoutResult()
        res.struct_size = cStructSize(ChronosLearnReadoutResult.self)
        res.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        let rc: Int32 = query.withCString { qCStr in
            withOptionalCString(options.validAtIso) { vCStr in
                withOptionalCString(options.knownAtIso) { kCStr in
                    withOptionalCString(options.priorToolCall) { ptCStr in
                        withOptionalCString(options.toolObservation) { toCStr in
                            withOptionalFloatPointer(options.queryE0Hidden) { qe0Ptr in
                                withOptionalFloatPointer(options.queryHmHidden) { qhmPtr in
                                    var rawOpts = ChronosLearnRouteOptionsV2()
                                    rawOpts.struct_size = cStructSize(ChronosLearnRouteOptionsV2.self)
                                    rawOpts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
                                    rawOpts.route_mode = options.routeMode.rawValue
                                    rawOpts.max_slots = options.maxSlots
                                    rawOpts.neighbor_hops = options.neighborHops
                                    rawOpts.d_hidden = (qe0Ptr != nil && qhmPtr != nil) ? options.dHidden : 0
                                    rawOpts.query_n_tok = (qe0Ptr != nil && qhmPtr != nil) ? options.queryNTok : 0
                                    rawOpts.reserved0 = (qe0Ptr != nil && qhmPtr != nil) ? options.queryModalityKind : 0
                                    rawOpts.valid_at_iso_optional_utf8 = vCStr
                                    rawOpts.known_at_iso_optional_utf8 = kCStr
                                    rawOpts.prior_tool_call_optional_utf8 = ptCStr
                                    rawOpts.tool_observation_optional_utf8 = toCStr
                                    rawOpts.query_e0_hidden_optional = qe0Ptr
                                    rawOpts.query_hm_hidden_optional = qhmPtr

                                    return capBuf.withUnsafeMutableBufferPointer { capPtr in
                                        cleanBuf.withUnsafeMutableBufferPointer { cleanPtr in
                                            rawSlots.withUnsafeMutableBufferPointer { slotsPtr in
                                                chronos_learn_route_readout_v2(
                                                    s,
                                                    qCStr,
                                                    &rawOpts,
                                                    capPtr.baseAddress,
                                                    capPtr.count,
                                                    includeCleanChat ? cleanPtr.baseAddress : nil,
                                                    includeCleanChat ? cleanPtr.count : 0,
                                                    slotsCap > 0 ? slotsPtr.baseAddress : nil,
                                                    slotsCap,
                                                    &res
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_route_readout_v2 failed")
        }
        let returnedCount = Int(min(slotsCap, max(0, res.routed_slot_count)))
        let decodedSlots = rawSlots.prefix(returnedCount).map(decodeRoutedSlotV2)
        return ChronosLearnReadoutV2Outcome(
            capsule: String(cString: capBuf),
            cleanChat: includeCleanChat ? String(cString: cleanBuf) : "",
            slots: decodedSlots,
            routedSlotCount: res.routed_slot_count,
            epistemicSingleObservation: res.epistemic_single_observation != 0,
            transientCoexistence: res.transient_coexistence != 0,
            rehydratedNeuralTraceCount: res.rehydrated_neural_trace_count,
            capsuleSha256: decodeFixedCCharTuple(res.capsule_sha256),
            hotCognitiveDigest: decodeFixedCCharTuple(res.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(res.cold_records_digest)
        )
    }

    /// Federated `world × self` ($\Omega \times \Sigma_i$) routing across distinct owner-keyed `ChronosLearnSession` handles.
    public static func routeFederated(
        worldSession: ChronosLearnSession?,
        selfSession: ChronosLearnSession?,
        query: String,
        options: ChronosLearnRouteOptions = ChronosLearnRouteOptions(),
        maxCapsuleBytes: Int = 32768,
        maxSlotsOut: Int32 = 8
    ) throws -> ChronosLearnFederatedOutcome {
        guard worldSession != nil || selfSession != nil else {
            throw NSError(
                domain: errorDomain,
                code: -1,
                userInfo: [NSLocalizedDescriptionKey: "routeFederated requires at least one of worldSession or selfSession"]
            )
        }
        try validateDualHiddenBuffers(
            e0: options.queryE0Hidden,
            hm: options.queryHmHidden,
            dHidden: options.dHidden,
            nTok: options.queryNTok,
            context: "routeFederated"
        )

        var locksToRelease: [NSRecursiveLock] = []
        if let w = worldSession, let s = selfSession {
            if w === s {
                w.lock.lock()
                locksToRelease = [w.lock]
            } else if ObjectIdentifier(w) < ObjectIdentifier(s) {
                w.lock.lock()
                s.lock.lock()
                locksToRelease = [s.lock, w.lock]
            } else {
                s.lock.lock()
                w.lock.lock()
                locksToRelease = [w.lock, s.lock]
            }
        } else if let w = worldSession {
            w.lock.lock()
            locksToRelease = [w.lock]
        } else if let s = selfSession {
            s.lock.lock()
            locksToRelease = [s.lock]
        }
        defer {
            for lk in locksToRelease {
                lk.unlock()
            }
        }

        let wPtr = try worldSession?.requireSessionLocked()
        let sPtr = try selfSession?.requireSessionLocked()

        let capBytes = max(256, maxCapsuleBytes)
        var capBuf = [CChar](repeating: 0, count: capBytes)
        let slotsCap = max(Int32(0), maxSlotsOut)
        var slotProto = ChronosLearnRoutedSlotV2()
        slotProto.struct_size = cStructSize(ChronosLearnRoutedSlotV2.self)
        slotProto.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
        var rawSlots = [ChronosLearnRoutedSlotV2](repeating: slotProto, count: Int(slotsCap))

        var res = ChronosLearnFederatedResultV2()
        res.struct_size = cStructSize(ChronosLearnFederatedResultV2.self)
        res.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        let rc: Int32 = query.withCString { qCStr in
            withOptionalCString(options.validAtIso) { vCStr in
                withOptionalCString(options.knownAtIso) { kCStr in
                    withOptionalCString(options.priorToolCall) { ptCStr in
                        withOptionalCString(options.toolObservation) { toCStr in
                            withOptionalFloatPointer(options.queryE0Hidden) { qe0Ptr in
                                withOptionalFloatPointer(options.queryHmHidden) { qhmPtr in
                                    var rawOpts = ChronosLearnRouteOptionsV2()
                                    rawOpts.struct_size = cStructSize(ChronosLearnRouteOptionsV2.self)
                                    rawOpts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
                                    rawOpts.route_mode = options.routeMode.rawValue
                                    rawOpts.max_slots = options.maxSlots
                                    rawOpts.neighbor_hops = options.neighborHops
                                    rawOpts.d_hidden = (qe0Ptr != nil && qhmPtr != nil) ? options.dHidden : 0
                                    rawOpts.query_n_tok = (qe0Ptr != nil && qhmPtr != nil) ? options.queryNTok : 0
                                    rawOpts.reserved0 = (qe0Ptr != nil && qhmPtr != nil) ? options.queryModalityKind : 0
                                    rawOpts.valid_at_iso_optional_utf8 = vCStr
                                    rawOpts.known_at_iso_optional_utf8 = kCStr
                                    rawOpts.prior_tool_call_optional_utf8 = ptCStr
                                    rawOpts.tool_observation_optional_utf8 = toCStr
                                    rawOpts.query_e0_hidden_optional = qe0Ptr
                                    rawOpts.query_hm_hidden_optional = qhmPtr

                                    return capBuf.withUnsafeMutableBufferPointer { capPtr in
                                        rawSlots.withUnsafeMutableBufferPointer { slotsPtr in
                                            chronos_learn_route_federated_v2(
                                                wPtr,
                                                sPtr,
                                                qCStr,
                                                &rawOpts,
                                                capPtr.baseAddress,
                                                capPtr.count,
                                                slotsCap > 0 ? slotsPtr.baseAddress : nil,
                                                slotsCap,
                                                &res
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if rc != 0 {
            throw makeError(rc: rc, fallback: "chronos_learn_route_federated_v2 failed")
        }
        let returnedCount = Int(min(slotsCap, max(0, res.routed_slot_count)))
        let decodedSlots = rawSlots.prefix(returnedCount).map(decodeRoutedSlotV2)
        return ChronosLearnFederatedOutcome(
            capsule: String(cString: capBuf),
            slots: decodedSlots,
            routedSlotCount: res.routed_slot_count,
            worldSlotCount: res.world_slot_count,
            selfSlotCount: res.self_slot_count,
            selfOverrideActive: res.self_override_active != 0,
            capsuleSha256: decodeFixedCCharTuple(res.capsule_sha256),
            worldHotDigest: decodeFixedCCharTuple(res.world_hot_digest),
            worldColdDigest: decodeFixedCCharTuple(res.world_cold_digest),
            selfHotDigest: decodeFixedCCharTuple(res.self_hot_digest),
            selfColdDigest: decodeFixedCCharTuple(res.self_cold_digest)
        )
    }

    /// Instance convenience treating `self` as `worldSession` and pairing with `selfSession`.
    public func routeFederated(
        selfSession: ChronosLearnSession?,
        query: String,
        options: ChronosLearnRouteOptions = ChronosLearnRouteOptions(),
        maxCapsuleBytes: Int = 32768,
        maxSlotsOut: Int32 = 8
    ) throws -> ChronosLearnFederatedOutcome {
        try Self.routeFederated(
            worldSession: self,
            selfSession: selfSession,
            query: query,
            options: options,
            maxCapsuleBytes: maxCapsuleBytes,
            maxSlotsOut: maxSlotsOut
        )
    }

    /// Executes Right-to-be-Forgotten (`purge`) across `H + C + V9CH + HSMM + omega`, recording `32 B` HMAC tombstones
    /// and optionally re-encrypting a fresh generation in `request.stateDir`.
    public func purgeRecords(_ request: ChronosLearnPurgeRequest) throws -> ChronosLearnPurgeOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var rec = ChronosLearnPurgeReceiptV2()
        rec.struct_size = cStructSize(ChronosLearnPurgeReceiptV2.self)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        let rc: Int32 = withOptionalCString(request.originEventId) { oidCStr in
            withOptionalCString(request.topicExact) { topCStr in
                withOptionalCString(request.sourceExact) { srcCStr in
                    withOptionalCString(request.stateDir) { dirCStr in
                        var raw = ChronosLearnPurgeRequestV2()
                        raw.struct_size = cStructSize(ChronosLearnPurgeRequestV2.self)
                        raw.contract_version = CHRONOS_LEARN_ABI_V2_VERSION
                        raw.scope = request.scope.rawValue
                        raw.observed_start_utc_ms = request.observedStartUtcMs
                        raw.observed_end_utc_ms = request.observedEndUtcMs
                        raw.record_tombstones = request.recordTombstones ? 1 : 0
                        raw.prune_unleased_old_generations = request.pruneUnleasedOldGenerations ? 1 : 0
                        raw.origin_event_id_optional_utf8 = oidCStr
                        raw.topic_exact_optional_utf8 = topCStr
                        raw.source_exact_optional_utf8 = srcCStr
                        raw.state_dir_optional_utf8 = dirCStr
                        return chronos_learn_purge_records_v2(s, &raw, &rec)
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_purge_records_v2 failed")
        }
        return ChronosLearnPurgeOutcome(
            purgedHotSlots: rec.purged_hot_slots,
            purgedPendingSlots: rec.purged_pending_slots,
            purgedColdRecords: rec.purged_cold_records,
            purgedHindsightRecords: rec.purged_hindsight_records,
            purgedOmegaRecords: rec.purged_omega_records,
            dirtyColdPagesRewritten: rec.dirty_cold_pages_rewritten,
            tombstonesRecorded: rec.tombstones_recorded,
            committedGenerationId: rec.committed_generation_id,
            oldGenerationFilesUnlinked: rec.old_generation_files_unlinked,
            hotBytes: rec.hot_bytes,
            coldBytes: rec.cold_bytes,
            hotSha256: decodeFixedCCharTuple(rec.hot_sha256),
            coldSha256: decodeFixedCCharTuple(rec.cold_sha256),
            hotCognitiveDigest: decodeFixedCCharTuple(rec.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(rec.cold_records_digest)
        )
    }

    public func purgeRecords(
        scope: ChronosLearnPurgeScope = .auto,
        originEventId: String? = nil,
        topicExact: String? = nil,
        sourceExact: String? = nil,
        observedStartUtcMs: Int64 = -1,
        observedEndUtcMs: Int64 = -1,
        recordTombstones: Bool = true,
        pruneUnleasedOldGenerations: Bool = true,
        stateDir: String? = nil
    ) throws -> ChronosLearnPurgeOutcome {
        try purgeRecords(
            ChronosLearnPurgeRequest(
                scope: scope,
                originEventId: originEventId,
                topicExact: topicExact,
                sourceExact: sourceExact,
                observedStartUtcMs: observedStartUtcMs,
                observedEndUtcMs: observedEndUtcMs,
                recordTombstones: recordTombstones,
                pruneUnleasedOldGenerations: pruneUnleasedOldGenerations,
                stateDir: stateDir
            )
        )
    }

    /// Bounded idle lazy re-embedding (`Plane A1` wearable lex-hash -> `Plane A2` `.v9rk` / neural coordinates)
    /// preserving `100%` of `originEventId`, bitemporal validity windows, `m_slow`, and lineage metadata.
    public func replayReembed(
        maxReembedRecords: Int32 = 24,
        callbackDVec: Int32,
        clue: String? = nil,
        nowUtcIso: String? = nil,
        idlePhaseLevel: Int32 = 1,
        encoder: ([ChronosLearnReembedItem], Int32) throws -> (e0: [Float], hm: [Float])
    ) throws -> ChronosLearnReembedOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var rec = ChronosLearnReembedReceiptV2()
        rec.struct_size = cStructSize(ChronosLearnReembedReceiptV2.self)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        var thrownCallbackError: Error?
        let rc: Int32 = withoutActuallyEscaping(encoder) { escapingEncoder in
            let bridge = LearnReembedBridge(handler: escapingEncoder)
            let opaqueCtx = Unmanaged.passUnretained(bridge).toOpaque()
            let callRc = withOptionalCString(clue) { clueCStr in
                withOptionalCString(nowUtcIso) { nowCStr in
                    chronos_learn_replay_reembed_v2(
                        s,
                        maxReembedRecords,
                        callbackDVec,
                        chronosLearnReembedTrampoline,
                        opaqueCtx,
                        clueCStr,
                        nowCStr,
                        idlePhaseLevel,
                        &rec
                    )
                }
            }
            thrownCallbackError = bridge.caughtError
            return callRc
        }
        if let err = thrownCallbackError {
            throw err
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_replay_reembed_v2 failed")
        }
        return ChronosLearnReembedOutcome(
            upgradedHotCount: rec.upgraded_hot_count,
            upgradedColdCount: rec.upgraded_cold_count,
            remainingPlaneA1Count: rec.remaining_plane_a1_count,
            reinterpretedColdCount: rec.reinterpreted_cold_count,
            consolidatedSlotCount: rec.consolidated_slot_count,
            dirtyColdPagesRewritten: rec.dirty_cold_pages_rewritten,
            hotCognitiveDigest: decodeFixedCCharTuple(rec.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(rec.cold_records_digest)
        )
    }

    /// Client-side commutative & associative 2FA merge of two diverged generational directories (`head` and `retained_branch`)
    /// with `32 B` HMAC tombstone anti-resurrection (`0` server keys, `0` server plaintext).
    public func mergeRetainedBranch(
        headStateDir: String,
        branchStateDir: String,
        targetMergedStateDir: String
    ) throws -> ChronosLearnMergeOutcome {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var rec = ChronosLearnMergeReceiptV2()
        rec.struct_size = cStructSize(ChronosLearnMergeReceiptV2.self)
        rec.contract_version = CHRONOS_LEARN_ABI_V2_VERSION

        let rc: Int32 = headStateDir.withCString { headCStr in
            branchStateDir.withCString { branchCStr in
                targetMergedStateDir.withCString { dstCStr in
                    chronos_learn_zk_merge_retained_branch_v2(s, headCStr, branchCStr, dstCStr, &rec)
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_zk_merge_retained_branch_v2 failed")
        }
        return ChronosLearnMergeOutcome(
            mergedGenerationId: rec.merged_generation_id,
            activeSlotCount: rec.active_slot_count,
            coldRecordCount: rec.cold_record_count,
            dedupedEventCount: rec.deduped_event_count,
            tombstoneSuppressedCount: rec.tombstone_suppressed_count,
            hotBytes: rec.hot_bytes,
            coldBytes: rec.cold_bytes,
            hotSha256: decodeFixedCCharTuple(rec.hot_sha256),
            coldSha256: decodeFixedCCharTuple(rec.cold_sha256),
            hotCognitiveDigest: decodeFixedCCharTuple(rec.hot_cognitive_digest),
            coldRecordsDigest: decodeFixedCCharTuple(rec.cold_records_digest)
        )
    }

    /// Loads and SHA-256-authenticates a read-only `chronos_epistemic_fast_kernel.v9ek` (`0x4B453956`, `1–8 MiB`) Tier-1 fast kernel.
    public func loadV9ekFastKernel(path: String) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = path.withCString { cstr in
            chronos_learn_load_v9ek_fast_kernel_v3(s, cstr)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_load_v9ek_fast_kernel_v3 failed")
        }
    }

    /// Registers out-of-lock Tier-2 pure-latent arbiter and `PURGE` fast-state eviction hooks (`v3`).
    public func setLatentArbiterCallback(
        tauAmbig: Float = 0.42,
        arbiter: (@Sendable (
            [ChronosLearnArbiterCandidate],
            Int32,
            Int32,
            Float,
            [ChronosSpanMeta],
            [Float]
        ) -> (rc: Int32, decisions: [ChronosLearnArbiterDecision]))? = nil,
        onPurgeEvictFastState: (@Sendable (String) -> Void)? = nil
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let prevBridge = arbiterBridge
        let newUnmanaged: Unmanaged<LearnLatentArbiterBridge>?
        let cArb: ChronosLearnLatentArbiterCallbackV3Fn?
        let cEvict: ChronosLearnFastStateEvictCallbackV3Fn?
        let ctxPtr: UnsafeMutableRawPointer?
        if arbiter != nil || onPurgeEvictFastState != nil {
            let box = LearnLatentArbiterBridge(arbiter: arbiter, evict: onPurgeEvictFastState)
            let retained = Unmanaged.passRetained(box)
            newUnmanaged = retained
            ctxPtr = retained.toOpaque()
            cArb = arbiter != nil ? chronosLearnLatentArbiterTrampoline : nil
            cEvict = onPurgeEvictFastState != nil ? chronosLearnFastStateEvictTrampoline : nil
        } else {
            newUnmanaged = nil
            ctxPtr = nil
            cArb = nil
            cEvict = nil
        }
        let rc = chronos_learn_set_latent_arbiter_callback_v3(s, cArb, cEvict, ctxPtr, tauAmbig)
        if rc != 0 {
            newUnmanaged?.release()
            throw Self.makeError(rc: rc, fallback: "chronos_learn_set_latent_arbiter_callback_v3 failed")
        }
        arbiterBridge = newUnmanaged
        prevBridge?.release()
    }

    /// Queries the read-only `U_ask`-sorted `UNRESOLVED_CONFLICT_EDGE` / `EIG` active inquiry queue (`v3`).
    public func queryUnresolvedConflicts(
        nowUtcMs: Int64 = -1,
        disturbLambda: Float = 0.08,
        limit: Int32 = 32,
        offset: Int32 = 0
    ) throws -> (total: Int32, items: [ChronosLearnUnresolvedConflict]) {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let cap = Int(max(1, min(limit, 512)))
        var rawItems = [ChronosLearnUnresolvedConflictV3](repeating: ChronosLearnUnresolvedConflictV3(), count: cap)
        var total: Int32 = 0
        let rc = rawItems.withUnsafeMutableBufferPointer { bufPtr in
            chronos_learn_query_unresolved_conflicts_v3(
                s,
                nowUtcMs,
                disturbLambda,
                limit,
                offset,
                bufPtr.baseAddress,
                Int32(bufPtr.count),
                &total
            )
        }
        if rc < 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_query_unresolved_conflicts_v3 failed")
        }
        let n = min(cap, Int(rc))
        var out: [ChronosLearnUnresolvedConflict] = []
        out.reserveCapacity(n)
        for i in 0..<n {
            let r = rawItems[i]
            out.append(
                ChronosLearnUnresolvedConflict(
                    arbiterTier: r.arbiter_tier,
                    srcMask: r.src_mask,
                    dstMask: r.dst_mask,
                    eig: r.eig,
                    taskValue: r.task_value,
                    disturbCost: r.disturb_cost,
                    netUtilityUAsk: r.net_utility_u_ask,
                    priorEntropy: r.prior_entropy,
                    calibratedConfidence: r.calibrated_confidence,
                    tValidEffMs: r.t_valid_eff_ms,
                    tKnownEdgeMs: r.t_known_edge_ms,
                    srcOriginEventId: decodeFixedCCharTuple(r.src_origin_event_id),
                    dstOriginEventId: decodeFixedCCharTuple(r.dst_origin_event_id)
                )
            )
        }
        return (total, out)
    }

    /// Reads Wave 4.09 Tier-1 / Tier-2 multi-span epistemic telemetry and optional per-slot sub-span active mask (`v3`).
    public func epistemicTelemetry(originEventId: String? = nil) throws -> ChronosLearnEpistemicTelemetry {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var raw = ChronosLearnEpistemicTelemetryV3()
        raw.struct_size = cStructSize(ChronosLearnEpistemicTelemetryV3.self)
        raw.contract_version = CHRONOS_LEARN_ABI_V3_VERSION
        let maxSpans = Int(CHRONOS_LEARN_MAX_SPANS_V3)
        let spanDim = Int(CHRONOS_LEARN_SPAN_DIM_V3)
        let wantSlot = !(originEventId ?? "").isEmpty
        var rawMeta = [ChronosSpanMetaV1](repeating: ChronosSpanMetaV1(), count: wantSlot ? maxSpans : 1)
        var rawSpans = [Float](repeating: 0.0, count: wantSlot ? (maxSpans * spanDim) : 1)
        var activeMask: UInt16 = 0
        let rc: Int32 = withOptionalCString(originEventId) { oidCStr in
            if wantSlot {
                return rawMeta.withUnsafeMutableBufferPointer { mPtr in
                    rawSpans.withUnsafeMutableBufferPointer { sPtr in
                        chronos_learn_get_epistemic_telemetry_v3(
                            s,
                            oidCStr,
                            &raw,
                            mPtr.baseAddress,
                            sPtr.baseAddress,
                            Int32(maxSpans),
                            &activeMask
                        )
                    }
                }
            }
            return chronos_learn_get_epistemic_telemetry_v3(s, nil, &raw, nil, nil, 0, nil)
        }
        if rc < 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_learn_get_epistemic_telemetry_v3 failed")
        }
        let kSlot = wantSlot ? min(maxSpans, max(0, Int(rc))) : 0
        var metas: [ChronosSpanMeta] = []
        metas.reserveCapacity(kSlot)
        for i in 0..<kSlot {
            let m = rawMeta[i]
            metas.append(
                ChronosSpanMeta(
                    roleOpProto: m.role_op_proto,
                    parentSpanIdx: m.parent_span_idx,
                    salienceQ8: m.salience_q8,
                    spanFlags: m.span_flags,
                    byteOrBoxStart: m.byte_or_box_start,
                    byteOrBoxEnd: m.byte_or_box_end
                )
            )
        }
        let spansSlice = kSlot > 0 ? Array(rawSpans.prefix(kSlot * spanDim)) : []
        return ChronosLearnEpistemicTelemetry(
            hasV9ekFastKernel: raw.has_v9ek_fast_kernel != 0,
            tier2Deferred: raw.tier2_deferred != 0,
            v9ekBytes: raw.v9ek_bytes,
            tauAmbig: raw.tau_ambig,
            lastMaxHEpistemic: raw.last_max_h_epistemic,
            slotSpanCount: Int32(kSlot),
            slotActiveSubspanMask: activeMask,
            slotSpanMeta: metas,
            slotSpansZ128: spansSlice,
            tier1FastKernelInvocations: raw.tier1_fast_kernel_invocations,
            tier2LatentArbiterInvocations: raw.tier2_latent_arbiter_invocations,
            tier2DeferredCount: raw.tier2_deferred_count,
            tier2GeneratedTextTokens: raw.tier2_generated_text_tokens,
            partialSpanSupersedeEdges: raw.partial_span_supersede_edges,
            hardContradictEdges: raw.hard_contradict_edges,
            scopedExceptionEdges: raw.scoped_exception_edges,
            unresolvedConflictEdges: raw.unresolved_conflict_edges,
            capsuleSubspanRedactionsApplied: raw.capsule_subspan_redactions_applied,
            externalUntrustedTier2SyncTriggers: raw.external_untrusted_tier2_sync_triggers,
            externalUntrustedOverwriteLeaks: raw.external_untrusted_overwrite_leaks
        )
    }
}
