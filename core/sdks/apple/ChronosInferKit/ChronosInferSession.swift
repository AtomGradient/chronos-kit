// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if os(macOS) || os(iOS)

#if canImport(ChronosInferC)
import ChronosInferC
#endif
import Foundation
import Metal

public struct ChronosInferInfo: Sendable, Equatable {
    public let hardwareFamily: Int32
    public let activeBackend: Int32
    public let colockEnforcementMode: Int32
    public let modelFamily: Int32
    public let hiddenSize: Int32
    public let numLayers: Int32
    public let vocabSize: Int32
    public let maxSeqTokens: Int32
    public let hasV9rkBridge: Bool
    public let gpuBackendActive: Bool
    public let v9rkBytes: UInt64
    public let peakRssBytes: UInt64
    public let backendName: String
    public let deviceName: String
    public let modelFingerprintSHA256: String
}

public struct ChronosInferOutput: Sendable, Equatable {
    public let text: String
    public let promptTokens: Int32
    public let generatedTokens: Int32
    public let memoHit: Bool
    public let prefillMs: Double
    public let decodeMs: Double
    public let totalMs: Double
    public let decodeTokensPerSec: Double
    public let peakRssBytes: UInt64
    public let finishReason: String
    public let backendName: String
    public let deviceName: String
}

/// Single-pass dual-stream hidden-state capture `(e0, hm)` for `Plane A2` `.v9rk` coupling (`N4.0A` / `N4.0B` / `Wave 4.07`).
public struct ChronosDualHiddenCapture: Sendable, Equatable {
    public let hiddenSize: Int32
    public let tokenCount: Int32
    public let e0: [Float]
    public let hm: [Float]
    public let packedLearnNTok: Int32
    public let isSequence: Bool
    public let retainedSplitState: Bool

    public init(
        hiddenSize: Int32,
        tokenCount: Int32,
        e0: [Float],
        hm: [Float],
        packedLearnNTok: Int32 = 1,
        isSequence: Bool = false,
        retainedSplitState: Bool = false
    ) {
        self.hiddenSize = hiddenSize
        self.tokenCount = tokenCount
        self.e0 = e0
        self.hm = hm
        self.packedLearnNTok = packedLearnNTok
        self.isSequence = isSequence
        self.retainedSplitState = retainedSplitState
    }
}

internal final class ChronosTokenStreamBridge {
    let handler: (Int32, Int32, String) -> Bool

    init(handler: @escaping (Int32, Int32, String) -> Bool) {
        self.handler = handler
    }
}

internal let chronosInferStreamTrampoline: EdgeInferTokenStreamCallback = { stepIndex, tokenId, piecePtr, userData in
    guard let userData = userData else { return 0 }
    let bridge = Unmanaged<ChronosTokenStreamBridge>.fromOpaque(userData).takeUnretainedValue()
    let piece = piecePtr.map { String(cString: $0) } ?? ""
    return bridge.handler(stepIndex, tokenId, piece) ? 0 : 1
}

/// Standalone Apple Swift Inference SDK (`ChronosInferKit`, `macOS` / `iOS`) wrapping `libchronos_infer`.
/// Runs unlocked by default (`CHRONOS_INFER_COLOCK_COMPAT = 0`) with zero continual-learning `H/C` coupling.
public final class ChronosInferSession: @unchecked Sendable {
    public static let errorDomain = "ChronosInferKit.SessionError"

    public static var abiVersion: UInt32 {
        chronos_infer_abi_version()
    }

    public static var defaultColockMode: Int32 {
        chronos_infer_default_colock_mode()
    }

    public static var hardwareFamily: String {
        let code = chronos_infer_detect_hardware_family()
        guard let cstr = chronos_infer_hardware_family_name(code) else {
            return "unknown"
        }
        return String(cString: cstr)
    }

    /// One-line offline-first auto-cache loader (`M5` `fromPretrained`) resolving `.local/staging/models/` or local cache.
    public static func fromPretrained(
        _ modelId: String = ChronosModelLoader.defaultLLMModelId,
        attachV9rk: Bool = true,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        maxSeqTokens: Int32 = 2048,
        maxMemoEntries: Int32 = 16,
        preferMetal: Bool = true,
        colockRequired: Bool = false
    ) throws -> ChronosInferSession {
        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: modelId,
            stagingDir: stagingDir,
            cacheDir: cacheDir
        )
        return try ChronosInferSession(
            modelPath: resolved.weightsPath,
            v9rkPath: attachV9rk ? resolved.v9rkPath : nil,
            maxSeqTokens: maxSeqTokens,
            maxMemoEntries: maxMemoEntries,
            preferMetal: preferMetal,
            colockRequired: colockRequired
        )
    }

    private let lock = NSRecursiveLock()
    private var session: OpaquePointer?
    private var isClosed: Bool = false
    public let metalDeviceName: String

    public init(
        modelPath: String,
        v9rkPath: String? = nil,
        maxSeqTokens: Int32 = 2048,
        maxMemoEntries: Int32 = 16,
        preferMetal: Bool = true,
        colockRequired: Bool = false
    ) throws {
        if let dev = MTLCreateSystemDefaultDevice() {
            self.metalDeviceName = dev.name
        } else {
            self.metalDeviceName = "Apple-CPU-SIMD"
        }

        var cfg = ChronosInferConfig()
        _ = chronos_infer_config_init_default(&cfg)
        cfg.max_seq_tokens = maxSeqTokens
        cfg.max_rehydrate_memo_entries = maxMemoEntries
        cfg.backend_preference = preferMetal
            ? Int32(CHRONOS_INFER_BACKEND_AUTO.rawValue)
            : Int32(CHRONOS_INFER_BACKEND_CPU_SIMD.rawValue)
        cfg.colock_enforcement_mode = colockRequired
            ? Int32(CHRONOS_INFER_COLOCK_REQUIRED.rawValue)
            : Int32(CHRONOS_INFER_COLOCK_COMPAT.rawValue)

        var rawSession: OpaquePointer?
        let rc: Int32 = modelPath.withCString { modelCStr in
            cfg.model_path_utf8 = modelCStr
            if let v9rkPath = v9rkPath, !v9rkPath.isEmpty {
                return v9rkPath.withCString { v9rkCStr in
                    cfg.v9rk_path_optional_utf8 = v9rkCStr
                    return chronos_infer_session_create(&cfg, &rawSession)
                }
            } else {
                cfg.v9rk_path_optional_utf8 = nil
                return chronos_infer_session_create(&cfg, &rawSession)
            }
        }
        if rc != 0 || rawSession == nil {
            let detail = chronos_infer_last_error().map { String(cString: $0) } ?? "chronos_infer_session_create failed"
            throw NSError(
                domain: Self.errorDomain,
                code: Int(rc == 0 ? -2 : rc),
                userInfo: [NSLocalizedDescriptionKey: "\(detail) (rc=\(rc))"]
            )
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
                userInfo: [NSLocalizedDescriptionKey: "ChronosInferSession is closed"]
            )
        }
        guard let s = session else {
            throw NSError(
                domain: Self.errorDomain,
                code: -1,
                userInfo: [NSLocalizedDescriptionKey: "Null ChronosInferSession handle"]
            )
        }
        return s
    }

    public func close() {
        cancel()
        lock.lock()
        defer { lock.unlock() }
        if !isClosed {
            isClosed = true
            if let s = session {
                chronos_infer_session_destroy(s)
                session = nil
            }
        }
    }

    public func cancel() {
        lock.lock()
        let s = session
        lock.unlock()
        if let s = s {
            chronos_infer_session_request_cancel(s)
        }
    }

    public func reset(clearMemo: Bool = false) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = chronos_infer_session_reset(s, clearMemo ? 1 : 0)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_reset failed")
        }
    }

    /// Validates and attaches a `.v9rk` coordinate bridge (`magic == 0x4B523956`, SHA-256 tail, `d_em == hidden_size`).
    @discardableResult
    public func attachV9rk(path: String) throws -> (dEm: Int32, dModel: Int32) {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var dEm: Int32 = 0
        var dModel: Int32 = 0
        let rc = path.withCString { pCStr in
            chronos_infer_session_attach_v9rk(s, pCStr, &dEm, &dModel)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_attach_v9rk failed")
        }
        return (dEm, dModel)
    }

    public func configureSampling(
        temperature: Float = 0.0,
        topP: Float = 1.0,
        topK: Int32 = 0,
        repeatPenalty: Float = 1.0,
        seed: UInt64? = nil,
        disableThinking: Bool? = nil
    ) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var scfg = ChronosInferSamplingConfig()
        _ = chronos_infer_sampling_init_default(&scfg)
        scfg.temperature = temperature
        scfg.top_p = topP
        scfg.top_k = topK
        scfg.repeat_penalty = repeatPenalty
        scfg.disable_thinking = disableThinking.map { $0 ? 1 : -1 } ?? 0
        if let seed = seed {
            scfg.has_seed = 1
            scfg.seed = seed
        } else {
            scfg.has_seed = 0
            scfg.seed = 0
        }
        let rc = chronos_infer_session_configure_sampling(s, &scfg)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_configure_sampling failed")
        }
    }

    public func info() throws -> ChronosInferInfo {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var raw = ChronosInferSessionInfo()
        raw.struct_size = UInt32(MemoryLayout<ChronosInferSessionInfo>.stride)
        raw.contract_version = CHRONOS_INFER_ABI_VERSION
        let rc = chronos_infer_session_get_info(s, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_get_info failed")
        }
        let backend = withUnsafePointer(to: &raw.backend_name.0) { String(cString: $0) }
        let device = withUnsafePointer(to: &raw.device_name.0) { String(cString: $0) }
        let fp = withUnsafePointer(to: &raw.model_fingerprint_sha256.0) { String(cString: $0) }
        return ChronosInferInfo(
            hardwareFamily: raw.hardware_family,
            activeBackend: raw.active_backend,
            colockEnforcementMode: raw.colock_enforcement_mode,
            modelFamily: raw.model_family,
            hiddenSize: raw.hidden_size,
            numLayers: raw.num_layers,
            vocabSize: raw.vocab_size,
            maxSeqTokens: raw.max_seq_tokens,
            hasV9rkBridge: raw.has_v9rk_bridge != 0,
            gpuBackendActive: raw.gpu_backend_active != 0,
            v9rkBytes: raw.v9rk_bytes,
            peakRssBytes: raw.peak_rss_bytes,
            backendName: backend,
            deviceName: device,
            modelFingerprintSHA256: fp
        )
    }

    /// Cumulative invocation count of `chronos_infer_session_capture_dual_hidden_f32` on this session.
    public var dualHiddenCallCount: UInt64 {
        lock.lock()
        defer { lock.unlock() }
        guard !isClosed, let s = session else { return 0 }
        return chronos_infer_session_get_dual_hidden_call_count(s)
    }

    /// Single-pass stateless dual-stream hidden state tap `(e0, hm)` (`chronos_infer_session_capture_dual_hidden_f32`).
    /// Captures layer-0 mean-pooled `e0` and `targetLayer` (`< 0` selects default `~7/8` depth) final-token `hm`.
    public func captureDualHidden(
        text: String,
        targetLayer: Int32 = -1
    ) throws -> ChronosDualHiddenCapture {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var rawInfo = ChronosInferSessionInfo()
        rawInfo.struct_size = UInt32(MemoryLayout<ChronosInferSessionInfo>.stride)
        rawInfo.contract_version = CHRONOS_INFER_ABI_VERSION
        let infoRc = chronos_infer_session_get_info(s, &rawInfo)
        if infoRc != 0 {
            throw Self.makeError(rc: infoRc, fallback: "chronos_infer_session_get_info failed")
        }
        let cap = Int(max(256, rawInfo.hidden_size))
        var e0Buf = [Float](repeating: 0.0, count: cap)
        var hmBuf = [Float](repeating: 0.0, count: cap)
        var tokenCount: Int32 = 0

        let rc = text.withCString { textCStr in
            e0Buf.withUnsafeMutableBufferPointer { e0Ptr in
                hmBuf.withUnsafeMutableBufferPointer { hmPtr in
                    chronos_infer_session_capture_dual_hidden_f32(
                        s,
                        textCStr,
                        targetLayer,
                        e0Ptr.baseAddress,
                        hmPtr.baseAddress,
                        Int32(cap),
                        &tokenCount
                    )
                }
            }
        }
        if rc <= 0 {
            throw Self.makeError(
                rc: rc == 0 ? -1 : rc,
                fallback: "chronos_infer_session_capture_dual_hidden_f32 failed"
            )
        }
        let dim = Int(rc)
        return ChronosDualHiddenCapture(
            hiddenSize: rc,
            tokenCount: tokenCount,
            e0: Array(e0Buf.prefix(dim)),
            hm: Array(hmBuf.prefix(dim)),
            packedLearnNTok: 1,
            isSequence: false,
            retainedSplitState: false
        )
    }

    /// Single-forward `[T x H]` sequence dual-hidden tap (`P1` / `P3` Split-Prefill / `P4` causal NLL).
    /// Rearranges only the `T`-element NLL/hash trailers in-place for zero-copy `ChronosLearn` consumption.
    public func captureDualHiddenSequence(
        text: String,
        targetLayer: Int32 = -1,
        includeNll: Bool = true,
        includeHashes: Bool = true,
        retainState: Bool = false,
        splitQuestion: Bool = false,
        maxSeqTokens: Int32 = 512
    ) throws -> ChronosDualHiddenCapture {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var rawInfo = ChronosInferSessionInfo()
        rawInfo.struct_size = UInt32(MemoryLayout<ChronosInferSessionInfo>.stride)
        rawInfo.contract_version = CHRONOS_INFER_ABI_VERSION
        let infoRc = chronos_infer_session_get_info(s, &rawInfo)
        if infoRc != 0 {
            throw Self.makeError(rc: infoRc, fallback: "chronos_infer_session_get_info failed")
        }
        let hiddenSize = Int(rawInfo.hidden_size)
        guard hiddenSize > 0 else {
            throw Self.makeError(rc: -22, fallback: "Invalid session hidden_size")
        }

        let layerMask = Int32(CHRONOS_INFER_TAP_LAYER_MASK.rawValue)
        let defaultLayer = Int32(CHRONOS_INFER_TAP_DEFAULT_LAYER.rawValue)
        let layerBits = targetLayer < 0 ? defaultLayer : (targetLayer & layerMask)
        var flags = layerBits | Int32(CHRONOS_INFER_TAP_SEQ_FLAG.rawValue)
        if retainState {
            flags |= Int32(CHRONOS_INFER_TAP_RETAIN_STATE_FLAG.rawValue)
        }
        if includeNll {
            flags |= Int32(CHRONOS_INFER_TAP_NLL_FLAG.rawValue)
        }
        if includeHashes {
            flags |= Int32(CHRONOS_INFER_TAP_HASH_FLAG.rawValue)
        }
        if splitQuestion {
            flags |= Int32(CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG.rawValue)
        }

        let capTok = max(8, min(513, Int(maxSeqTokens) + 1))
        let e0Cap = capTok * hiddenSize + (includeNll ? capTok : 0) + (includeHashes ? 2 * capTok : 0)
        let hmCap = capTok * hiddenSize + (includeNll ? capTok : 0)
        var e0Buf = [Float](repeating: 0.0, count: e0Cap)
        var hmBuf = [Float](repeating: 0.0, count: hmCap)
        var tokenCount: Int32 = 0

        let rc = text.withCString { textCStr in
            e0Buf.withUnsafeMutableBufferPointer { e0Ptr in
                hmBuf.withUnsafeMutableBufferPointer { hmPtr in
                    chronos_infer_session_capture_dual_hidden_f32(
                        s,
                        textCStr,
                        flags,
                        e0Ptr.baseAddress,
                        hmPtr.baseAddress,
                        Int32(e0Cap),
                        &tokenCount
                    )
                }
            }
        }
        if rc <= 0 {
            throw Self.makeError(
                rc: rc == 0 ? -1 : rc,
                fallback: "chronos_infer_session_capture_dual_hidden_f32(sequence) failed"
            )
        }

        let dim = Int(rc)
        let nTok = max(1, Int(tokenCount))
        let thFloats = nTok * dim
        var trailerOff = thFloats
        if includeNll {
            for i in 0..<nTok {
                hmBuf[thFloats + i] = e0Buf[trailerOff + i]
            }
            trailerOff += nTok
        }
        if includeHashes && trailerOff != thFloats {
            let hashFloats = 2 * nTok
            for i in 0..<hashFloats {
                e0Buf[thFloats + i] = e0Buf[trailerOff + i]
            }
        }
        let e0FinalLen = thFloats + (includeHashes ? 2 * nTok : 0)
        let hmFinalLen = thFloats + (includeNll ? nTok : 0)
        if e0Buf.count > e0FinalLen {
            e0Buf.removeSubrange(e0FinalLen..<e0Buf.count)
        }
        if hmBuf.count > hmFinalLen {
            hmBuf.removeSubrange(hmFinalLen..<hmBuf.count)
        }
        let packedNTok = Int32(nTok)
            | (includeNll ? Int32(0x04000000) : 0)
            | (includeHashes ? Int32(0x08000000) : 0)
        return ChronosDualHiddenCapture(
            hiddenSize: rc,
            tokenCount: Int32(nTok),
            e0: e0Buf,
            hm: hmBuf,
            packedLearnNTok: packedNTok,
            isSequence: true,
            retainedSplitState: retainState
        )
    }

    /// Renders the model-family-dispatched chat/capsule prompt (`Gemma-4` turn tags vs `Qwen3.5/3.8` ChatML).
    public func formatCapsulePrompt(
        question: String,
        routedCapsule: String? = nil,
        initialCapacity: Int = 8192
    ) throws -> String {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        var cap = max(256, initialCapacity)
        let capsuleStr = routedCapsule ?? ""
        while cap <= 1024 * 1024 {
            var buf = [CChar](repeating: 0, count: cap)
            let rc: Int32 = question.withCString { qCStr in
                capsuleStr.withCString { capCStr in
                    let capArg: UnsafePointer<CChar>? = routedCapsule == nil ? nil : capCStr
                    return chronos_infer_session_format_capsule_prompt(s, capArg, qCStr, &buf, cap)
                }
            }
            if rc >= 0 {
                return String(cString: buf)
            }
            if rc == -28 {
                cap *= 2
                continue
            }
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_format_capsule_prompt failed")
        }
        throw Self.makeError(rc: -28, fallback: "chronos_infer_session_format_capsule_prompt exceeded 1 MiB cap")
    }

    public func generate(
        prompt: String,
        maxNewTokens: Int32 = 512,
        outputCapacity: Int = 65536,
        onToken: ((Int32, Int32, String) -> Bool)? = nil
    ) throws -> ChronosInferOutput {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let cap = max(256, outputCapacity)
        var outBuf = [CChar](repeating: 0, count: cap)
        var res = ChronosInferResult()
        res.struct_size = UInt32(MemoryLayout<ChronosInferResult>.stride)
        res.contract_version = CHRONOS_INFER_ABI_VERSION

        let bridge = onToken.map { ChronosTokenStreamBridge(handler: $0) }
        let rc: Int32 = prompt.withCString { promptCStr in
            if let bridge = bridge {
                return withExtendedLifetime(bridge) {
                    let ud = Unmanaged.passUnretained(bridge).toOpaque()
                    return chronos_infer_session_generate(
                        s, promptCStr, maxNewTokens, chronosInferStreamTrampoline, ud, &outBuf, cap, &res
                    )
                }
            } else {
                return chronos_infer_session_generate(
                    s, promptCStr, maxNewTokens, nil, nil, &outBuf, cap, &res
                )
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_generate failed")
        }
        return Self.buildOutput(outBuf: outBuf, res: &res)
    }

    public func answer(
        question: String,
        routedCapsule: String? = nil,
        maxNewTokens: Int32 = 512,
        allowMemoReuse: Bool = true,
        outputCapacity: Int = 65536,
        onToken: ((Int32, Int32, String) -> Bool)? = nil
    ) throws -> ChronosInferOutput {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let cap = max(256, outputCapacity)
        var outBuf = [CChar](repeating: 0, count: cap)
        var res = ChronosInferResult()
        res.struct_size = UInt32(MemoryLayout<ChronosInferResult>.stride)
        res.contract_version = CHRONOS_INFER_ABI_VERSION

        let bridge = onToken.map { ChronosTokenStreamBridge(handler: $0) }
        let capsuleStr = routedCapsule ?? ""
        let rc: Int32 = question.withCString { qCStr in
            capsuleStr.withCString { capCStr in
                let capArg: UnsafePointer<CChar>? = routedCapsule == nil ? nil : capCStr
                if let bridge = bridge {
                    return withExtendedLifetime(bridge) {
                        let ud = Unmanaged.passUnretained(bridge).toOpaque()
                        return chronos_infer_session_answer_with_capsule(
                            s, capArg, qCStr, maxNewTokens, allowMemoReuse ? 1 : 0,
                            chronosInferStreamTrampoline, ud, &outBuf, cap, &res
                        )
                    }
                } else {
                    return chronos_infer_session_answer_with_capsule(
                        s, capArg, qCStr, maxNewTokens, allowMemoReuse ? 1 : 0,
                        nil, nil, &outBuf, cap, &res
                    )
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_session_answer_with_capsule failed")
        }
        return Self.buildOutput(outBuf: outBuf, res: &res)
    }

    public func encode(_ text: String, maxTokens: Int32 = 4096) throws -> [Int32] {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let cap = Int(max(1, maxTokens))
        var toks = [Int32](repeating: 0, count: cap)
        let n = text.withCString { cstr in
            chronos_infer_encode_text(s, cstr, &toks, Int32(cap))
        }
        if n < 0 {
            throw Self.makeError(rc: n, fallback: "chronos_infer_encode_text failed")
        }
        return Array(toks.prefix(Int(n)))
    }

    public func decode(_ tokenIds: [Int32], maxBytes: Int32 = 16384) throws -> String {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let cap = Int(max(16, maxBytes))
        var buf = [CChar](repeating: 0, count: cap)
        let rc = tokenIds.withUnsafeBufferPointer { ptr in
            chronos_infer_decode_tokens(s, ptr.baseAddress, Int32(tokenIds.count), &buf, Int32(cap))
        }
        if rc < 0 {
            throw Self.makeError(rc: rc, fallback: "chronos_infer_decode_tokens failed")
        }
        return String(cString: buf)
    }

    private static func makeError(rc: Int32, fallback: String) -> NSError {
        let detail = chronos_infer_last_error().map { String(cString: $0) } ?? fallback
        return NSError(
            domain: errorDomain,
            code: Int(rc == 0 ? -1 : rc),
            userInfo: [NSLocalizedDescriptionKey: "\(detail) (rc=\(rc))"]
        )
    }

    private static func buildOutput(outBuf: [CChar], res: inout ChronosInferResult) -> ChronosInferOutput {
        let fin = withUnsafePointer(to: &res.finish_reason.0) { String(cString: $0) }
        let backend = withUnsafePointer(to: &res.backend_name.0) { String(cString: $0) }
        let device = withUnsafePointer(to: &res.device_name.0) { String(cString: $0) }
        return ChronosInferOutput(
            text: String(cString: outBuf),
            promptTokens: res.prompt_tokens,
            generatedTokens: res.generated_tokens,
            memoHit: res.memo_hit != 0,
            prefillMs: res.prefill_ms,
            decodeMs: res.decode_ms,
            totalMs: res.total_ms,
            decodeTokensPerSec: res.decode_tokens_per_sec,
            peakRssBytes: res.peak_rss_bytes,
            finishReason: fin,
            backendName: backend,
            deviceName: device
        )
    }
}

#endif
