// SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if os(macOS) || os(iOS)

#if canImport(ChronosInferC)
import ChronosInferC
#endif
import Foundation

@inline(__always)
private func decodeFixedCStringTuple<T>(_ tupleValue: T) -> String {
    withUnsafeBytes(of: tupleValue) { rawBuf in
        let ptr = rawBuf.bindMemory(to: UInt8.self)
        let len = ptr.firstIndex(of: 0) ?? ptr.count
        return String(decoding: ptr.prefix(len), as: UTF8.self)
    }
}

@inline(__always)
private func withOptionalCStringArg<R>(_ str: String?, _ body: (UnsafePointer<CChar>?) throws -> R) rethrows -> R {
    if let str = str, !str.isEmpty {
        return try str.withCString { try body($0) }
    }
    return try body(nil)
}

// =============================================================================
// MARK: - VLM (`ChronosVLMSession` -> `v9_apple_vlm_*` + `v9_vlm_*`)
// =============================================================================

public struct ChronosVLMCapabilities: Sendable, Equatable {
    public let patchSize: Int32
    public let spatialMergeSize: Int32
    public let temporalPatchSize: Int32
    public let minPixels: Int32
    public let maxPixels: Int32
    public let maxNewTokens: Int32
    public let visionHiddenSize: Int32
    public let outHiddenSize: Int32
    public let tokenIdsAvailable: Bool
    public let streamingText: Bool
    public let backend: String
    public let modelFamily: String
    public let executionDevice: String
    public let modelIdentity: String
}

public struct ChronosVLMVisionCacheStats: Sendable, Equatable {
    public let hits: UInt64
    public let misses: UInt64
    public let evictions: UInt64
    public let currentEntries: Int
    public let currentBytes: Int
    public let maxEntries: Int
    public let maxBytes: Int
}

public struct ChronosVLMOutput: Sendable, Equatable {
    public let text: String
    public let inputWidth: Int32
    public let inputHeight: Int32
    public let resizedWidth: Int32
    public let resizedHeight: Int32
    public let numPatches: Int32
    public let unprunedVisualTokens: Int32
    public let visualTokens: Int32
    public let visionCacheHit: Bool
    public let promptTokens: Int32
    public let generatedTokens: Int32
    public let stopTokenId: Int64
    public let finishReason: String
    public let elapsedMs: Double
    public let preprocessMs: Double
    public let visionEncodeMs: Double
    public let prefillMs: Double
    public let decodeMs: Double
    public let graphInferCalls: UInt64
}

public struct ChronosVLMHiddenCapture: Sendable, Equatable {
    public let e0SpatialAux: [Float]
    public let hmVisual: [Float]
    public let patchSketchHashes: [UInt64]
    public let visualTokens: Int32
    public let hiddenSize: Int32
    public let gridT: Int32
    public let gridH: Int32
    public let gridW: Int32
    public let visionCacheHit: Bool
    public let preprocessMs: Double
    public let visionEncodeMs: Double
}

/// Apple Metal Vision-Language Model Session (`ChronosInferKit`, `macOS` / `iOS`) wrapping `v9_apple_vlm_*` & `v9_vlm_*`.
public final class ChronosVLMSession: @unchecked Sendable {
    public static let errorDomain = "ChronosInferKit.VLMSessionError"

    public static func fromPretrained(
        _ modelId: String = ChronosModelLoader.defaultVLMModelId,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        device: String = "METAL",
        maxNewTokens: Int32 = 128,
        minPixels: Int32 = 65536,
        maxPixels: Int32 = 1048576
    ) throws -> ChronosVLMSession {
        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: modelId,
            stagingDir: stagingDir,
            cacheDir: cacheDir
        )
        return try ChronosVLMSession(
            modelDir: resolved.modelDir,
            device: device,
            maxNewTokens: maxNewTokens,
            minPixels: minPixels,
            maxPixels: maxPixels
        )
    }

    private let lock = NSRecursiveLock()
    private var asset: OpaquePointer?
    private var session: OpaquePointer?
    private var isDestroyed: Bool = false
    public let modelDir: String
    public private(set) var v9rkPath: String?

    public init(
        modelDir: String,
        device: String = "METAL",
        maxNewTokens: Int32 = 128,
        minPixels: Int32 = 65536,
        maxPixels: Int32 = 1048576,
        v9rkPath: String? = nil
    ) throws {
        var cfg = V9AppleVlmConfig()
        v9_apple_vlm_config_init(&cfg)
        cfg.max_new_tokens = maxNewTokens
        cfg.min_pixels = minPixels
        cfg.max_pixels = maxPixels

        let rawAsset: OpaquePointer? = modelDir.withCString { dirCStr in
            device.withCString { devCStr in
                cfg.model_dir_utf8 = dirCStr
                cfg.device_utf8 = devCStr
                return v9_apple_vlm_asset_create(&cfg)
            }
        }
        guard let rawAsset = rawAsset else {
            let detail = v9_vlm_last_error().map { String(cString: $0) } ?? "v9_apple_vlm_asset_create failed"
            throw NSError(domain: Self.errorDomain, code: -2, userInfo: [NSLocalizedDescriptionKey: detail])
        }
        guard let rawSession = v9_vlm_session_create(rawAsset) else {
            v9_vlm_asset_release(rawAsset)
            let detail = v9_vlm_last_error().map { String(cString: $0) } ?? "v9_vlm_session_create failed"
            throw NSError(domain: Self.errorDomain, code: -2, userInfo: [NSLocalizedDescriptionKey: detail])
        }
        self.asset = rawAsset
        self.session = rawSession
        self.modelDir = modelDir
        let candidateV9rk: String? = {
            if let explicit = v9rkPath, !explicit.isEmpty { return explicit }
            let autoURL = URL(fileURLWithPath: modelDir).appendingPathComponent("chronos_coupling_vision.v9rk")
            return FileManager.default.fileExists(atPath: autoURL.path) ? autoURL.path : nil
        }()
        if let vPath = candidateV9rk {
            do {
                try self.attachV9rk(path: vPath)
            } catch {
                if v9rkPath != nil {
                    self.destroy()
                    throw error
                }
            }
        }
    }

    deinit {
        destroy()
    }

    public func destroy() {
        cancel()
        lock.lock()
        defer { lock.unlock() }
        if !isDestroyed {
            isDestroyed = true
            if let s = session {
                _ = v9_vlm_session_close(s)
                v9_vlm_session_destroy(s)
                session = nil
            }
            if let a = asset {
                v9_vlm_asset_release(a)
                asset = nil
            }
        }
    }

    public func close() throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = v9_vlm_session_close(s)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_session_close failed")
        }
    }

    public func reopen() throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = v9_vlm_session_reopen(s)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_session_reopen failed")
        }
    }

    public func cancel() {
        lock.lock()
        let s = session
        lock.unlock()
        if let s = s {
            v9_vlm_session_request_cancel(s)
        }
    }

    public func capabilities() throws -> ChronosVLMCapabilities {
        lock.lock()
        defer { lock.unlock() }
        let a = try requireAssetLocked()
        var raw = V9VlmCapabilities()
        raw.struct_size = MemoryLayout<V9VlmCapabilities>.stride
        let rc = v9_vlm_asset_get_capabilities(a, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_asset_get_capabilities failed")
        }
        return ChronosVLMCapabilities(
            patchSize: raw.patch_size,
            spatialMergeSize: raw.spatial_merge_size,
            temporalPatchSize: raw.temporal_patch_size,
            minPixels: raw.min_pixels,
            maxPixels: raw.max_pixels,
            maxNewTokens: raw.max_new_tokens,
            visionHiddenSize: raw.vision_hidden_size,
            outHiddenSize: raw.out_hidden_size,
            tokenIdsAvailable: raw.token_ids_available != 0,
            streamingText: raw.streaming_text != 0,
            backend: decodeFixedCStringTuple(raw.backend),
            modelFamily: decodeFixedCStringTuple(raw.model_family),
            executionDevice: decodeFixedCStringTuple(raw.execution_device),
            modelIdentity: decodeFixedCStringTuple(raw.model_identity)
        )
    }

    public func visionCacheStats() throws -> ChronosVLMVisionCacheStats {
        lock.lock()
        defer { lock.unlock() }
        let a = try requireAssetLocked()
        var raw = V9VlmVisionCacheStats()
        raw.struct_size = MemoryLayout<V9VlmVisionCacheStats>.stride
        let rc = v9_vlm_asset_get_vision_cache_stats(a, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_asset_get_vision_cache_stats failed")
        }
        return ChronosVLMVisionCacheStats(
            hits: raw.hits,
            misses: raw.misses,
            evictions: raw.evictions,
            currentEntries: raw.current_entries,
            currentBytes: raw.current_bytes,
            maxEntries: raw.max_entries,
            maxBytes: raw.max_bytes
        )
    }

    public func configureVisionCache(maxEntries: Int, maxBytes: Int) throws {
        lock.lock()
        defer { lock.unlock() }
        let a = try requireAssetLocked()
        let rc = v9_vlm_asset_configure_vision_cache(a, maxEntries, maxBytes)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_asset_configure_vision_cache failed")
        }
    }

    public func clearVisionCache() throws {
        lock.lock()
        defer { lock.unlock() }
        let a = try requireAssetLocked()
        let rc = v9_vlm_asset_clear_vision_cache(a)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_asset_clear_vision_cache failed")
        }
    }

    public func attachV9rk(path: String?) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc: Int32 = withOptionalCStringArg(path) { pathCStr in
            v9_vlm_session_attach_v9rk(s, pathCStr)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_session_attach_v9rk failed")
        }
        self.v9rkPath = (path?.isEmpty == false) ? path : nil
    }

    public func captureVisualHidden(
        imagePath: String,
        minPixels: Int32 = 65536,
        maxPixels: Int32 = 1048576,
        pruneTokens: Int32 = 0,
        disableVisionCache: Bool = false
    ) throws -> ChronosVLMHiddenCapture {
        try imagePath.withCString { pathCStr in
            var img = V9VlmImageInput()
            v9_vlm_image_input_init(&img)
            img.image_path_utf8 = pathCStr
            return try runCaptureVisualHidden(
                image: &img,
                minPixels: minPixels,
                maxPixels: maxPixels,
                pruneTokens: pruneTokens,
                disableVisionCache: disableVisionCache
            )
        }
    }

    public func captureVisualHidden(
        rgb8Pixels: [UInt8],
        width: Int32,
        height: Int32,
        rowStrideBytes: Int32 = 0,
        minPixels: Int32 = 65536,
        maxPixels: Int32 = 1048576,
        pruneTokens: Int32 = 0,
        disableVisionCache: Bool = false
    ) throws -> ChronosVLMHiddenCapture {
        try rgb8Pixels.withUnsafeBufferPointer { buf in
            var img = V9VlmImageInput()
            v9_vlm_image_input_init(&img)
            img.rgb8_pixels = buf.baseAddress
            img.width = width
            img.height = height
            img.row_stride_bytes = rowStrideBytes
            return try runCaptureVisualHidden(
                image: &img,
                minPixels: minPixels,
                maxPixels: maxPixels,
                pruneTokens: pruneTokens,
                disableVisionCache: disableVisionCache
            )
        }
    }

    private func runCaptureVisualHidden(
        image: inout V9VlmImageInput,
        minPixels: Int32,
        maxPixels: Int32,
        pruneTokens: Int32,
        disableVisionCache: Bool
    ) throws -> ChronosVLMHiddenCapture {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var opts = V9VlmOptions()
        v9_vlm_options_init(&opts)
        opts.max_new_tokens = 0
        opts.min_pixels = minPixels
        opts.max_pixels = maxPixels
        opts.prune_tokens = pruneTokens
        opts.disable_vision_cache = disableVisionCache ? 1 : 0

        var info = V9VlmHiddenTapInfo()
        info.struct_size = MemoryLayout<V9VlmHiddenTapInfo>.stride
        let probeRc = v9_vlm_capture_visual_hidden_f32(s, &image, &opts, nil, nil, nil, 0, &info)
        if probeRc != 0 && probeRc != -28 {
            throw Self.makeError(rc: probeRc, fallback: "v9_vlm_capture_visual_hidden_f32 probe failed")
        }
        let tVis = max(1, Int(info.visual_tokens))
        let dVis = max(1, Int(info.hidden_size))
        let total = tVis * dVis
        var e0 = [Float](repeating: 0, count: total)
        var hm = [Float](repeating: 0, count: total)
        var hashes = [UInt64](repeating: 0, count: tVis)
        var outInfo = V9VlmHiddenTapInfo()
        outInfo.struct_size = MemoryLayout<V9VlmHiddenTapInfo>.stride
        let rc = v9_vlm_capture_visual_hidden_f32(
            s, &image, &opts, &e0, &hm, &hashes, Int32(total), &outInfo
        )
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_capture_visual_hidden_f32 failed")
        }
        let actualCount = Int(outInfo.visual_tokens) * Int(outInfo.hidden_size)
        if actualCount < e0.count {
            e0.removeSubrange(actualCount..<e0.count)
            hm.removeSubrange(actualCount..<hm.count)
        }
        if Int(outInfo.visual_tokens) < hashes.count {
            hashes.removeSubrange(Int(outInfo.visual_tokens)..<hashes.count)
        }
        return ChronosVLMHiddenCapture(
            e0SpatialAux: e0,
            hmVisual: hm,
            patchSketchHashes: hashes,
            visualTokens: outInfo.visual_tokens,
            hiddenSize: outInfo.hidden_size,
            gridT: outInfo.grid_t,
            gridH: outInfo.grid_h,
            gridW: outInfo.grid_w,
            visionCacheHit: outInfo.vision_cache_hit != 0,
            preprocessMs: outInfo.preprocess_ms,
            visionEncodeMs: outInfo.vision_encode_ms
        )
    }

    public func describe(
        imagePath: String,
        prompt: String,
        maxNewTokens: Int32 = 128,
        minPixels: Int32 = 65536,
        maxPixels: Int32 = 1048576,
        pruneTokens: Int32 = 0,
        disableVisionCache: Bool = false,
        systemPrompt: String? = nil,
        outputCapacity: Int = 65536,
        onToken: ((Int32, Int32, String) -> Bool)? = nil
    ) throws -> ChronosVLMOutput {
        try imagePath.withCString { pathCStr in
            var img = V9VlmImageInput()
            v9_vlm_image_input_init(&img)
            img.image_path_utf8 = pathCStr
            return try runDescribe(
                image: &img,
                prompt: prompt,
                maxNewTokens: maxNewTokens,
                minPixels: minPixels,
                maxPixels: maxPixels,
                pruneTokens: pruneTokens,
                disableVisionCache: disableVisionCache,
                systemPrompt: systemPrompt,
                outputCapacity: outputCapacity,
                onToken: onToken
            )
        }
    }

    public func describe(
        rgb8Pixels: [UInt8],
        width: Int32,
        height: Int32,
        rowStrideBytes: Int32 = 0,
        prompt: String,
        maxNewTokens: Int32 = 128,
        minPixels: Int32 = 65536,
        maxPixels: Int32 = 1048576,
        pruneTokens: Int32 = 0,
        disableVisionCache: Bool = false,
        systemPrompt: String? = nil,
        outputCapacity: Int = 65536,
        onToken: ((Int32, Int32, String) -> Bool)? = nil
    ) throws -> ChronosVLMOutput {
        try rgb8Pixels.withUnsafeBufferPointer { buf in
            var img = V9VlmImageInput()
            v9_vlm_image_input_init(&img)
            img.rgb8_pixels = buf.baseAddress
            img.width = width
            img.height = height
            img.row_stride_bytes = rowStrideBytes
            return try runDescribe(
                image: &img,
                prompt: prompt,
                maxNewTokens: maxNewTokens,
                minPixels: minPixels,
                maxPixels: maxPixels,
                pruneTokens: pruneTokens,
                disableVisionCache: disableVisionCache,
                systemPrompt: systemPrompt,
                outputCapacity: outputCapacity,
                onToken: onToken
            )
        }
    }

    private func runDescribe(
        image: inout V9VlmImageInput,
        prompt: String,
        maxNewTokens: Int32,
        minPixels: Int32,
        maxPixels: Int32,
        pruneTokens: Int32,
        disableVisionCache: Bool,
        systemPrompt: String?,
        outputCapacity: Int,
        onToken: ((Int32, Int32, String) -> Bool)?
    ) throws -> ChronosVLMOutput {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var opts = V9VlmOptions()
        v9_vlm_options_init(&opts)
        opts.max_new_tokens = maxNewTokens
        opts.min_pixels = minPixels
        opts.max_pixels = maxPixels
        opts.prune_tokens = pruneTokens
        opts.disable_vision_cache = disableVisionCache ? 1 : 0

        let cap = max(256, outputCapacity)
        var outBuf = [CChar](repeating: 0, count: cap)
        var res = V9VlmResult()
        v9_vlm_result_init(&res)

        let bridge = onToken.map { ChronosTokenStreamBridge(handler: $0) }
        let rc: Int32 = prompt.withCString { promptCStr in
            withOptionalCStringArg(systemPrompt) { sysCStr in
                opts.system_prompt_utf8 = sysCStr
                if let bridge = bridge {
                    return withExtendedLifetime(bridge) {
                        let ud = Unmanaged.passUnretained(bridge).toOpaque()
                        return v9_vlm_describe(
                            s, &image, promptCStr, &opts, chronosInferStreamTrampoline, ud, &outBuf, cap, &res
                        )
                    }
                } else {
                    return v9_vlm_describe(
                        s, &image, promptCStr, &opts, nil, nil, &outBuf, cap, &res
                    )
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_vlm_describe failed")
        }
        return ChronosVLMOutput(
            text: String(cString: outBuf),
            inputWidth: res.input_width,
            inputHeight: res.input_height,
            resizedWidth: res.resized_width,
            resizedHeight: res.resized_height,
            numPatches: res.num_patches,
            unprunedVisualTokens: res.unpruned_visual_tokens,
            visualTokens: res.visual_tokens,
            visionCacheHit: res.vision_cache_hit != 0,
            promptTokens: res.prompt_tokens,
            generatedTokens: res.generated_tokens,
            stopTokenId: res.stop_token_id,
            finishReason: decodeFixedCStringTuple(res.finish_reason),
            elapsedMs: res.elapsed_ms,
            preprocessMs: res.preprocess_ms,
            visionEncodeMs: res.vision_encode_ms,
            prefillMs: res.prefill_ms,
            decodeMs: res.decode_ms,
            graphInferCalls: res.graph_infer_calls
        )
    }

    private func requireSessionLocked() throws -> OpaquePointer {
        if isDestroyed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosVLMSession is destroyed"]
            )
        }
        guard let s = session else {
            throw NSError(domain: Self.errorDomain, code: -1, userInfo: [NSLocalizedDescriptionKey: "Null V9VlmSession"])
        }
        return s
    }

    private func requireAssetLocked() throws -> OpaquePointer {
        if isDestroyed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosVLMSession is destroyed"]
            )
        }
        guard let a = asset else {
            throw NSError(domain: Self.errorDomain, code: -1, userInfo: [NSLocalizedDescriptionKey: "Null V9VlmAsset"])
        }
        return a
    }

    private static func makeError(rc: Int32, fallback: String) -> NSError {
        let detail = v9_vlm_last_error().map { String(cString: $0) } ?? fallback
        return NSError(
            domain: errorDomain,
            code: Int(rc == 0 ? -1 : rc),
            userInfo: [NSLocalizedDescriptionKey: "\(detail) (rc=\(rc))"]
        )
    }
}

// =============================================================================
// MARK: - ASR (`ChronosASRSession` -> `v9_apple_asr_*` + `v9_asr_*`)
// =============================================================================

public struct ChronosASRCapabilities: Sendable, Equatable {
    public let sampleRateHz: Int32
    public let minSamples: UInt64
    public let maxSamples: UInt64
    public let maxNewTokens: Int32
    public let tokenIdsAvailable: Bool
    public let streamingText: Bool
    public let backend: String
    public let modelFamily: String
    public let executionDevice: String
    public let modelIdentity: String
}

public struct ChronosASROutput: Sendable, Equatable {
    public let text: String
    public let inputSamples: UInt64
    public let encodedFrames: UInt64
    public let generatedTokens: Int32
    public let stopTokenId: Int64
    public let finishReason: String
    public let detectedLanguage: String
    public let elapsedMs: Double
    public let featuresMs: Double
    public let encodeMs: Double
    public let decodeMs: Double
    public let graphInferCalls: UInt64
}

public struct ChronosASRHiddenCapture: Sendable, Equatable {
    public let e0Spectral: [Float]
    public let hmAudio: [Float]
    public let acousticHashes: [UInt64]
    public let encodedFrames: Int32
    public let hiddenSize: Int32
    public let featuresMs: Double
    public let encodeMs: Double
    public let meanRmsEnergy: Float
    public let pitchProsodyVar: Float
}

/// Apple Metal Speech-to-Text Session (`ChronosInferKit`, `macOS` / `iOS`) wrapping `v9_apple_asr_*` & `v9_asr_*`.
public final class ChronosASRSession: @unchecked Sendable {
    public static let errorDomain = "ChronosInferKit.ASRSessionError"

    public static func fromPretrained(
        _ modelId: String = ChronosModelLoader.defaultASRModelId,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        device: String = "METAL",
        maxAudioSeconds: Int32 = 30,
        maxNewTokens: Int32 = 512
    ) throws -> ChronosASRSession {
        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: modelId,
            stagingDir: stagingDir,
            cacheDir: cacheDir
        )
        return try ChronosASRSession(
            modelDir: resolved.modelDir,
            device: device,
            maxAudioSeconds: maxAudioSeconds,
            maxNewTokens: maxNewTokens
        )
    }

    private let lock = NSRecursiveLock()
    private var asset: OpaquePointer?
    private var session: OpaquePointer?
    private var isDestroyed: Bool = false
    public let modelDir: String
    public private(set) var v9rkPath: String?

    public init(
        modelDir: String,
        device: String = "METAL",
        maxAudioSeconds: Int32 = 30,
        maxNewTokens: Int32 = 512,
        v9rkPath: String? = nil
    ) throws {
        var cfg = V9AppleAsrConfig()
        v9_apple_asr_config_init(&cfg)
        cfg.max_audio_seconds = maxAudioSeconds
        cfg.max_new_tokens = maxNewTokens

        let rawAsset: OpaquePointer? = modelDir.withCString { dirCStr in
            device.withCString { devCStr in
                cfg.model_dir_utf8 = dirCStr
                cfg.device_utf8 = devCStr
                return v9_apple_asr_asset_create(&cfg)
            }
        }
        guard let rawAsset = rawAsset else {
            let detail = v9_asr_last_error().map { String(cString: $0) } ?? "v9_apple_asr_asset_create failed"
            throw NSError(domain: Self.errorDomain, code: -2, userInfo: [NSLocalizedDescriptionKey: detail])
        }
        guard let rawSession = v9_asr_session_create(rawAsset) else {
            v9_asr_asset_release(rawAsset)
            let detail = v9_asr_last_error().map { String(cString: $0) } ?? "v9_asr_session_create failed"
            throw NSError(domain: Self.errorDomain, code: -2, userInfo: [NSLocalizedDescriptionKey: detail])
        }
        self.asset = rawAsset
        self.session = rawSession
        self.modelDir = modelDir
        let candidateV9rk: String? = {
            if let explicit = v9rkPath, !explicit.isEmpty { return explicit }
            let autoURL = URL(fileURLWithPath: modelDir).appendingPathComponent("chronos_coupling.v9rk")
            return FileManager.default.fileExists(atPath: autoURL.path) ? autoURL.path : nil
        }()
        if let aPath = candidateV9rk {
            do {
                try self.attachV9rk(path: aPath)
            } catch {
                if v9rkPath != nil {
                    self.destroy()
                    throw error
                }
            }
        }
    }

    deinit {
        destroy()
    }

    public func destroy() {
        cancel()
        lock.lock()
        defer { lock.unlock() }
        if !isDestroyed {
            isDestroyed = true
            if let s = session {
                _ = v9_asr_session_close(s)
                v9_asr_session_destroy(s)
                session = nil
            }
            if let a = asset {
                v9_asr_asset_release(a)
                asset = nil
            }
        }
    }

    public func close() throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = v9_asr_session_close(s)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_asr_session_close failed")
        }
    }

    public func reopen() throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = v9_asr_session_reopen(s)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_asr_session_reopen failed")
        }
    }

    public func cancel() {
        lock.lock()
        let s = session
        lock.unlock()
        if let s = s {
            v9_asr_session_request_cancel(s)
        }
    }

    public func capabilities() throws -> ChronosASRCapabilities {
        lock.lock()
        defer { lock.unlock() }
        let a = try requireAssetLocked()
        var raw = V9AsrCapabilities()
        raw.struct_size = MemoryLayout<V9AsrCapabilities>.stride
        let rc = v9_asr_asset_get_capabilities(a, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_asr_asset_get_capabilities failed")
        }
        return ChronosASRCapabilities(
            sampleRateHz: raw.sample_rate_hz,
            minSamples: raw.min_samples,
            maxSamples: raw.max_samples,
            maxNewTokens: raw.max_new_tokens,
            tokenIdsAvailable: raw.token_ids_available != 0,
            streamingText: raw.streaming_text != 0,
            backend: decodeFixedCStringTuple(raw.backend),
            modelFamily: decodeFixedCStringTuple(raw.model_family),
            executionDevice: decodeFixedCStringTuple(raw.execution_device),
            modelIdentity: decodeFixedCStringTuple(raw.model_identity)
        )
    }

    public func attachV9rk(path: String?) throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc: Int32 = withOptionalCStringArg(path) { pathCStr in
            v9_asr_session_attach_v9rk(s, pathCStr)
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_asr_session_attach_v9rk failed")
        }
        self.v9rkPath = (path?.isEmpty == false) ? path : nil
    }

    public func captureAudioHidden(
        pcmSamples: [Float],
        sampleRateHz: Int32 = 16000,
        language: String? = nil
    ) throws -> ChronosASRHiddenCapture {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var opts = V9AsrOptions()
        v9_asr_options_init(&opts)
        opts.sample_rate_hz = sampleRateHz
        opts.max_new_tokens = 0

        return try pcmSamples.withUnsafeBufferPointer { pcmPtr in
            try withOptionalCStringArg(language) { langCStr in
                opts.language_utf8 = langCStr
                var probeInfo = V9AsrHiddenTapInfo()
                probeInfo.struct_size = MemoryLayout<V9AsrHiddenTapInfo>.stride
                let probeRc = v9_asr_capture_audio_hidden_f32(
                    s, pcmPtr.baseAddress, pcmSamples.count, &opts, nil, nil, nil, 0, &probeInfo
                )
                if probeRc != 0 && probeRc != -28 {
                    throw Self.makeError(rc: probeRc, fallback: "v9_asr_capture_audio_hidden_f32 probe failed")
                }
                let tAud = max(1, Int(probeInfo.encoded_frames))
                let dAud = max(1, Int(probeInfo.hidden_size))
                let total = tAud * dAud
                var e0 = [Float](repeating: 0, count: total)
                var hm = [Float](repeating: 0, count: total)
                var hashes = [UInt64](repeating: 0, count: tAud)
                var outInfo = V9AsrHiddenTapInfo()
                outInfo.struct_size = MemoryLayout<V9AsrHiddenTapInfo>.stride
                let rc = v9_asr_capture_audio_hidden_f32(
                    s, pcmPtr.baseAddress, pcmSamples.count, &opts, &e0, &hm, &hashes, Int32(total), &outInfo
                )
                if rc != 0 {
                    throw Self.makeError(rc: rc, fallback: "v9_asr_capture_audio_hidden_f32 failed")
                }
                let actualCount = Int(outInfo.encoded_frames) * Int(outInfo.hidden_size)
                if actualCount < e0.count {
                    e0.removeSubrange(actualCount..<e0.count)
                    hm.removeSubrange(actualCount..<hm.count)
                }
                if Int(outInfo.encoded_frames) < hashes.count {
                    hashes.removeSubrange(Int(outInfo.encoded_frames)..<hashes.count)
                }
                return ChronosASRHiddenCapture(
                    e0Spectral: e0,
                    hmAudio: hm,
                    acousticHashes: hashes,
                    encodedFrames: outInfo.encoded_frames,
                    hiddenSize: outInfo.hidden_size,
                    featuresMs: outInfo.features_ms,
                    encodeMs: outInfo.encode_ms,
                    meanRmsEnergy: outInfo.mean_rms_energy,
                    pitchProsodyVar: outInfo.pitch_prosody_var
                )
            }
        }
    }

    /// Transcribes mono `[-1, 1]` float32 PCM samples (`context` accepts optional entity hotword bias from `ChronosLearnKit`).
    public func transcribe(
        pcmSamples: [Float],
        sampleRateHz: Int32 = 16000,
        maxNewTokens: Int32 = 512,
        language: String? = nil,
        context: String? = nil,
        enableEnergyValleyChunking: Bool = false,
        outputCapacity: Int = 65536,
        onToken: ((Int32, Int32, String) -> Bool)? = nil
    ) throws -> ChronosASROutput {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var opts = V9AsrOptions()
        v9_asr_options_init(&opts)
        opts.sample_rate_hz = sampleRateHz
        opts.max_new_tokens = maxNewTokens
        opts.enable_energy_valley_chunking = enableEnergyValleyChunking ? 1 : 0

        let cap = max(256, outputCapacity)
        var outBuf = [CChar](repeating: 0, count: cap)
        var res = V9AsrResult()
        v9_asr_result_init(&res)

        let bridge = onToken.map { ChronosTokenStreamBridge(handler: $0) }
        let rc: Int32 = pcmSamples.withUnsafeBufferPointer { pcmPtr in
            withOptionalCStringArg(language) { langCStr in
                withOptionalCStringArg(context) { ctxCStr in
                    opts.language_utf8 = langCStr
                    opts.context_utf8 = ctxCStr
                    if let bridge = bridge {
                        return withExtendedLifetime(bridge) {
                            let ud = Unmanaged.passUnretained(bridge).toOpaque()
                            return v9_asr_transcribe(
                                s,
                                pcmPtr.baseAddress,
                                pcmSamples.count,
                                &opts,
                                chronosInferStreamTrampoline,
                                ud,
                                &outBuf,
                                cap,
                                &res
                            )
                        }
                    } else {
                        return v9_asr_transcribe(
                            s,
                            pcmPtr.baseAddress,
                            pcmSamples.count,
                            &opts,
                            nil,
                            nil,
                            &outBuf,
                            cap,
                            &res
                        )
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_asr_transcribe failed")
        }
        return ChronosASROutput(
            text: String(cString: outBuf),
            inputSamples: res.input_samples,
            encodedFrames: res.encoded_frames,
            generatedTokens: res.generated_tokens,
            stopTokenId: res.stop_token_id,
            finishReason: decodeFixedCStringTuple(res.finish_reason),
            detectedLanguage: decodeFixedCStringTuple(res.detected_language),
            elapsedMs: res.elapsed_ms,
            featuresMs: res.features_ms,
            encodeMs: res.encode_ms,
            decodeMs: res.decode_ms,
            graphInferCalls: res.graph_infer_calls
        )
    }

    private func requireSessionLocked() throws -> OpaquePointer {
        if isDestroyed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosASRSession is destroyed"]
            )
        }
        guard let s = session else {
            throw NSError(domain: Self.errorDomain, code: -1, userInfo: [NSLocalizedDescriptionKey: "Null V9AsrSession"])
        }
        return s
    }

    private func requireAssetLocked() throws -> OpaquePointer {
        if isDestroyed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosASRSession is destroyed"]
            )
        }
        guard let a = asset else {
            throw NSError(domain: Self.errorDomain, code: -1, userInfo: [NSLocalizedDescriptionKey: "Null V9AsrAsset"])
        }
        return a
    }

    private static func makeError(rc: Int32, fallback: String) -> NSError {
        let detail = v9_asr_last_error().map { String(cString: $0) } ?? fallback
        return NSError(
            domain: errorDomain,
            code: Int(rc == 0 ? -1 : rc),
            userInfo: [NSLocalizedDescriptionKey: "\(detail) (rc=\(rc))"]
        )
    }
}

// =============================================================================
// MARK: - TTS (`ChronosTTSSession` -> `v9_apple_tts_*` + `v9_tts_*`)
// =============================================================================

public struct ChronosTTSCapabilities: Sendable, Equatable {
    public let sampleRateHz: Int32
    public let maxNewTokens: Int32
    public let maxTextBytes: Int
    public let streamingAudio: Bool
    public let supportsSpeed: Bool
    public let backend: String
    public let modelFamily: String
    public let executionDevice: String
    public let modelIdentity: String
    public let sampler: String
    public let defaultVoice: String
    public let defaultLanguage: String
    public let voices: String
    public let languages: String
}

public struct ChronosTTSOutput: Sendable, Equatable {
    public let pcmSamples: [Float]
    public let sampleRateHz: Int32
    public let codecFrames: UInt64
    public let generatedCodeTokens: UInt64
    public let generatedTalkerTokens: Int32
    public let audioChunks: Int32
    public let stopTokenId: Int64
    public let finishReason: String
    public let elapsedMs: Double
    public let firstAudioMs: Double
    public let prefillMs: Double
    public let decoderMs: Double
    public let codecMs: Double
    public let graphInferCalls: UInt64
}

private final class ChronosAudioChunkStreamBridge {
    let handler: (Int32, [Float], Int32) -> Bool

    init(handler: @escaping (Int32, [Float], Int32) -> Bool) {
        self.handler = handler
    }
}

private let chronosTtsAudioStreamTrampoline: V9AudioChunkStreamCallback = {
    chunkIndex, pcmPtr, chunkSamples, sampleRateHz, userData in
    guard let userData = userData else { return 0 }
    let bridge = Unmanaged<ChronosAudioChunkStreamBridge>.fromOpaque(userData).takeUnretainedValue()
    let chunk: [Float]
    if let pcmPtr = pcmPtr, chunkSamples > 0 {
        chunk = Array(UnsafeBufferPointer(start: pcmPtr, count: chunkSamples))
    } else {
        chunk = []
    }
    return bridge.handler(chunkIndex, chunk, sampleRateHz) ? 0 : 1
}

/// Apple Metal Text-to-Speech Session (`ChronosInferKit`, `macOS` / `iOS`) wrapping `v9_apple_tts_*` & `v9_tts_*`.
public final class ChronosTTSSession: @unchecked Sendable {
    public static let errorDomain = "ChronosInferKit.TTSSessionError"

    public static func fromPretrained(
        _ modelId: String = ChronosModelLoader.defaultTTSModelId,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        device: String = "METAL",
        maxNewTokens: Int32 = 1024,
        maxTextBytes: Int = 512
    ) throws -> ChronosTTSSession {
        let resolved = try ChronosModelLoader.resolvePretrained(
            modelId: modelId,
            stagingDir: stagingDir,
            cacheDir: cacheDir
        )
        return try ChronosTTSSession(
            modelDir: resolved.modelDir,
            device: device,
            maxNewTokens: maxNewTokens,
            maxTextBytes: maxTextBytes
        )
    }

    private let lock = NSRecursiveLock()
    private var asset: OpaquePointer?
    private var session: OpaquePointer?
    private var isDestroyed: Bool = false

    public init(
        modelDir: String,
        device: String = "METAL",
        maxNewTokens: Int32 = 1024,
        maxTextBytes: Int = 512
    ) throws {
        var cfg = V9AppleTtsConfig()
        v9_apple_tts_config_init(&cfg)
        cfg.max_new_tokens = maxNewTokens
        cfg.max_text_bytes = maxTextBytes

        let rawAsset: OpaquePointer? = modelDir.withCString { dirCStr in
            device.withCString { devCStr in
                cfg.model_dir_utf8 = dirCStr
                cfg.device_utf8 = devCStr
                return v9_apple_tts_asset_create(&cfg)
            }
        }
        guard let rawAsset = rawAsset else {
            let detail = v9_tts_last_error().map { String(cString: $0) } ?? "v9_apple_tts_asset_create failed"
            throw NSError(domain: Self.errorDomain, code: -2, userInfo: [NSLocalizedDescriptionKey: detail])
        }
        guard let rawSession = v9_tts_session_create(rawAsset) else {
            v9_tts_asset_release(rawAsset)
            let detail = v9_tts_last_error().map { String(cString: $0) } ?? "v9_tts_session_create failed"
            throw NSError(domain: Self.errorDomain, code: -2, userInfo: [NSLocalizedDescriptionKey: detail])
        }
        self.asset = rawAsset
        self.session = rawSession
    }

    deinit {
        destroy()
    }

    public func destroy() {
        cancel()
        lock.lock()
        defer { lock.unlock() }
        if !isDestroyed {
            isDestroyed = true
            if let s = session {
                _ = v9_tts_session_close(s)
                v9_tts_session_destroy(s)
                session = nil
            }
            if let a = asset {
                v9_tts_asset_release(a)
                asset = nil
            }
        }
    }

    public func close() throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = v9_tts_session_close(s)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_tts_session_close failed")
        }
    }

    public func reopen() throws {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()
        let rc = v9_tts_session_reopen(s)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_tts_session_reopen failed")
        }
    }

    public func cancel() {
        lock.lock()
        let s = session
        lock.unlock()
        if let s = s {
            v9_tts_session_request_cancel(s)
        }
    }

    public func capabilities() throws -> ChronosTTSCapabilities {
        lock.lock()
        defer { lock.unlock() }
        let a = try requireAssetLocked()
        var raw = V9TtsCapabilities()
        raw.struct_size = MemoryLayout<V9TtsCapabilities>.stride
        let rc = v9_tts_asset_get_capabilities(a, &raw)
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_tts_asset_get_capabilities failed")
        }
        return ChronosTTSCapabilities(
            sampleRateHz: raw.sample_rate_hz,
            maxNewTokens: raw.max_new_tokens,
            maxTextBytes: raw.max_text_bytes,
            streamingAudio: raw.streaming_audio != 0,
            supportsSpeed: raw.supports_speed != 0,
            backend: decodeFixedCStringTuple(raw.backend),
            modelFamily: decodeFixedCStringTuple(raw.model_family),
            executionDevice: decodeFixedCStringTuple(raw.execution_device),
            modelIdentity: decodeFixedCStringTuple(raw.model_identity),
            sampler: decodeFixedCStringTuple(raw.sampler),
            defaultVoice: decodeFixedCStringTuple(raw.default_voice),
            defaultLanguage: decodeFixedCStringTuple(raw.default_language),
            voices: decodeFixedCStringTuple(raw.voices),
            languages: decodeFixedCStringTuple(raw.languages)
        )
    }

    public func synthesize(
        text: String,
        voiceId: String? = nil,
        language: String? = nil,
        speed: Float = 1.0,
        maxNewTokens: Int32 = 1024,
        guardedDefaults: Bool = true,
        doSample: Bool = false,
        seed: UInt64 = 1234,
        temperature: Float? = nil,
        topK: Int32? = nil,
        topP: Float? = nil,
        repetitionPenalty: Float? = nil,
        pcmCapacitySamples: Int = 24000 * 30,
        onAudioChunk: ((Int32, [Float], Int32) -> Bool)? = nil
    ) throws -> ChronosTTSOutput {
        lock.lock()
        defer { lock.unlock() }
        let s = try requireSessionLocked()

        var opts = V9TtsOptions()
        if guardedDefaults {
            v9_tts_options_init_guarded(&opts)
        } else {
            v9_tts_options_init(&opts)
        }
        opts.speed = speed
        opts.max_new_tokens = maxNewTokens
        opts.do_sample = doSample ? 1 : 0
        opts.seed = seed
        if let temperature = temperature {
            opts.temperature = temperature
        }
        if let topK = topK {
            opts.top_k = topK
        }
        if let topP = topP {
            opts.top_p = topP
        }
        if let repetitionPenalty = repetitionPenalty {
            opts.repetition_penalty = repetitionPenalty
        }

        let cap = max(1024, pcmCapacitySamples)
        var pcmBuf = [Float](repeating: 0.0, count: cap)
        var res = V9TtsResult()
        v9_tts_result_init(&res)

        let bridge = onAudioChunk.map { ChronosAudioChunkStreamBridge(handler: $0) }
        let rc: Int32 = text.withCString { textCStr in
            withOptionalCStringArg(voiceId) { voiceCStr in
                withOptionalCStringArg(language) { langCStr in
                    opts.voice_id_utf8 = voiceCStr
                    opts.language_utf8 = langCStr
                    return pcmBuf.withUnsafeMutableBufferPointer { pcmPtr in
                        if let bridge = bridge {
                            return withExtendedLifetime(bridge) {
                                let ud = Unmanaged.passUnretained(bridge).toOpaque()
                                return v9_tts_synthesize(
                                    s,
                                    textCStr,
                                    &opts,
                                    chronosTtsAudioStreamTrampoline,
                                    ud,
                                    pcmPtr.baseAddress,
                                    cap,
                                    &res
                                )
                            }
                        } else {
                            return v9_tts_synthesize(
                                s,
                                textCStr,
                                &opts,
                                nil,
                                nil,
                                pcmPtr.baseAddress,
                                cap,
                                &res
                            )
                        }
                    }
                }
            }
        }
        if rc != 0 {
            throw Self.makeError(rc: rc, fallback: "v9_tts_synthesize failed")
        }
        let delivered = min(cap, res.required_samples)
        return ChronosTTSOutput(
            pcmSamples: Array(pcmBuf.prefix(delivered)),
            sampleRateHz: res.sample_rate_hz,
            codecFrames: res.codec_frames,
            generatedCodeTokens: res.generated_code_tokens,
            generatedTalkerTokens: res.generated_talker_tokens,
            audioChunks: res.audio_chunks,
            stopTokenId: res.stop_token_id,
            finishReason: decodeFixedCStringTuple(res.finish_reason),
            elapsedMs: res.elapsed_ms,
            firstAudioMs: res.first_audio_ms,
            prefillMs: res.prefill_ms,
            decoderMs: res.decoder_ms,
            codecMs: res.codec_ms,
            graphInferCalls: res.graph_infer_calls
        )
    }

    private func requireSessionLocked() throws -> OpaquePointer {
        if isDestroyed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosTTSSession is destroyed"]
            )
        }
        guard let s = session else {
            throw NSError(domain: Self.errorDomain, code: -1, userInfo: [NSLocalizedDescriptionKey: "Null V9TtsSession"])
        }
        return s
    }

    private func requireAssetLocked() throws -> OpaquePointer {
        if isDestroyed {
            throw NSError(
                domain: Self.errorDomain,
                code: -499,
                userInfo: [NSLocalizedDescriptionKey: "ChronosTTSSession is destroyed"]
            )
        }
        guard let a = asset else {
            throw NSError(domain: Self.errorDomain, code: -1, userInfo: [NSLocalizedDescriptionKey: "Null V9TtsAsset"])
        }
        return a
    }

    private static func makeError(rc: Int32, fallback: String) -> NSError {
        let detail = v9_tts_last_error().map { String(cString: $0) } ?? fallback
        return NSError(
            domain: errorDomain,
            code: Int(rc == 0 ? -1 : rc),
            userInfo: [NSLocalizedDescriptionKey: "\(detail) (rc=\(rc))"]
        )
    }
}

#endif
