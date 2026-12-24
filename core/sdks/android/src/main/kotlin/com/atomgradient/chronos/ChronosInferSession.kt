// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package com.atomgradient.chronos

data class InferSessionInfo(
    val hardwareFamily: Int,
    val activeBackend: Int,
    val colockEnforcementMode: Int,
    val modelFamily: Int,
    val hiddenSize: Int,
    val numLayers: Int,
    val vocabSize: Int,
    val maxSeqTokens: Int,
    val hasV9rkBridge: Boolean,
    val gpuBackendActive: Boolean,
    val v9rkBytes: Long,
    val peakRssBytes: Long,
    val backendName: String,
    val deviceName: String,
    val modelFingerprintSha256: String,
) {
    val isAutoRouted: Boolean
        get() = deviceName.contains("route=AUTO->")

    val autoRouteSummary: String?
        get() {
            val idx = deviceName.indexOf("route=AUTO->")
            if (idx < 0) return null
            val end = deviceName.indexOf('|', idx)
            return if (end < 0) deviceName.substring(idx) else deviceName.substring(idx, end)
        }
}

/**
 * Standalone Android Kotlin thin wrapper over `chronos_infer_*` (`libchronos_infer` / `libchronos_v9.so`).
 * Defaults to Phase-1 unlocked `COMPAT (0)` execution on ARM64 / x86_64.
 */
class ChronosInferSession(
    modelPath: String,
    v9rkPath: String? = null,
    maxSeqTokens: Int = 2048,
    maxMemoEntries: Int = 16,
    backendPreference: Int = BACKEND_AUTO,
    colockEnforcementMode: Int = 0,
    preferFormat: String = "auto",
) : AutoCloseable {
    private val lock = Any()
    private var handle: Long
    val preferredFormat: String = resolvePreferredModelFormat(preferFormat)

    init {
        val h = nativeCreate(
            modelPath,
            v9rkPath,
            maxSeqTokens,
            maxMemoEntries,
            backendPreference,
            colockEnforcementMode,
        )
        require(h != 0L) { "chronos_infer_session_create failed for modelPath=$modelPath" }
        handle = h
    }

    fun attachV9rk(v9rkPath: String) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosInferSession is closed" }
            val rc = nativeAttachV9rk(handle, v9rkPath)
            check(rc == 0) { "chronos_infer_session_attach_v9rk failed with rc=$rc" }
        }
    }

    fun requestCancel() {
        val h = synchronized(lock) { handle }
        if (h != 0L) {
            nativeRequestCancel(h)
        }
    }

    fun reset(clearMemo: Boolean = false) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosInferSession is closed" }
            val rc = nativeReset(handle, if (clearMemo) 1 else 0)
            check(rc == 0) { "chronos_infer_session_reset failed with rc=$rc" }
        }
    }

    fun configureSampling(
        temperature: Float = 0.0f,
        topP: Float = 1.0f,
        topK: Int = 0,
        repeatPenalty: Float = 1.0f,
        seed: Long? = null,
        disableThinking: Boolean? = null,
    ) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosInferSession is closed" }
            val rc = nativeConfigureSamplingV2(
                handle,
                temperature,
                topP,
                topK,
                repeatPenalty,
                if (seed != null) 1 else 0,
                seed ?: 0L,
                when (disableThinking) { true -> 1; false -> -1; null -> 0 },
            )
            check(rc == 0) { "chronos_infer_session_configure_sampling failed with rc=$rc" }
        }
    }

    fun generate(prompt: String, maxNewTokens: Int = 256): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosInferSession is closed" }
            val out = nativeGenerate(handle, prompt, maxNewTokens)
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_infer_session_generate failed: $out")
            }
            return out
        }
    }

    fun getInfo(): InferSessionInfo {
        synchronized(lock) {
            check(handle != 0L) { "ChronosInferSession is closed" }
            val raw = nativeGetInfo(handle)
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_infer_session_get_info failed: $raw")
            }
            return parseInfoJson(raw)
        }
    }

    fun info(): InferSessionInfo = getInfo()

    override fun close() {
        requestCancel()
        synchronized(lock) {
            if (handle != 0L) {
                nativeDestroy(handle)
                handle = 0L
            }
        }
    }

    companion object {
        const val BACKEND_AUTO = 0
        const val BACKEND_APPLE_METAL = 1
        const val BACKEND_CPU_SIMD = 2
        const val BACKEND_OPENVINO = 3
        const val BACKEND_CUDA = 4
        const val BACKEND_VULKAN = 5

        init {
            System.loadLibrary("chronos_v9")
        }

        fun resolvePreferredModelFormat(preferFormat: String = "auto"): String {
            val normalized = preferFormat.trim().lowercase()
            return when (normalized) {
                "", "auto" -> "safetensors"
                "safetensors", "openvino", "gguf" -> normalized
                else -> throw IllegalArgumentException(
                    "Unsupported preferFormat='$preferFormat' (expected auto, safetensors, openvino, or gguf)"
                )
            }
        }

        private fun extractJsonToken(json: String, key: String): String {
            val needle = "\"$key\":"
            val startIdx = json.indexOf(needle)
            if (startIdx < 0) return ""
            var i = startIdx + needle.length
            while (i < json.length && json[i].isWhitespace()) i++
            if (i >= json.length) return ""
            if (json[i] == '"') {
                i++
                val sb = StringBuilder()
                while (i < json.length) {
                    val c = json[i++]
                    if (c == '"') return sb.toString()
                    if (c == '\\' && i < json.length) {
                        when (val esc = json[i++]) {
                            '"', '\\', '/' -> sb.append(esc)
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'u' -> if (i + 4 <= json.length) {
                                sb.append(json.substring(i, i + 4).toInt(16).toChar())
                                i += 4
                            }
                            else -> sb.append(esc)
                        }
                    } else {
                        sb.append(c)
                    }
                }
                return sb.toString()
            }
            val end = buildString {
                while (i < json.length && json[i] != ',' && json[i] != '}' && !json[i].isWhitespace()) {
                    append(json[i])
                    i++
                }
            }
            return end
        }

        private fun parseInfoJson(json: String): InferSessionInfo {
            return InferSessionInfo(
                hardwareFamily = extractJsonToken(json, "hardware_family").toIntOrNull() ?: 0,
                activeBackend = extractJsonToken(json, "active_backend").toIntOrNull() ?: 0,
                colockEnforcementMode = extractJsonToken(json, "colock_enforcement_mode").toIntOrNull() ?: 0,
                modelFamily = extractJsonToken(json, "model_family").toIntOrNull() ?: 0,
                hiddenSize = extractJsonToken(json, "hidden_size").toIntOrNull() ?: 0,
                numLayers = extractJsonToken(json, "num_layers").toIntOrNull() ?: 0,
                vocabSize = extractJsonToken(json, "vocab_size").toIntOrNull() ?: 0,
                maxSeqTokens = extractJsonToken(json, "max_seq_tokens").toIntOrNull() ?: 0,
                hasV9rkBridge = extractJsonToken(json, "has_v9rk_bridge") == "true",
                gpuBackendActive = extractJsonToken(json, "gpu_backend_active") == "true",
                v9rkBytes = extractJsonToken(json, "v9rk_bytes").toLongOrNull() ?: 0L,
                peakRssBytes = extractJsonToken(json, "peak_rss_bytes").toLongOrNull() ?: 0L,
                backendName = extractJsonToken(json, "backend_name"),
                deviceName = extractJsonToken(json, "device_name"),
                modelFingerprintSha256 = extractJsonToken(json, "model_fingerprint_sha256"),
            )
        }

        @JvmStatic external fun nativeAbiVersion(): Int
        @JvmStatic external fun nativeDefaultColockMode(): Int
        @JvmStatic external fun nativeHardwareFamily(): String
        @JvmStatic private external fun nativeCreate(
            modelPath: String,
            v9rkPath: String?,
            maxSeqTokens: Int,
            maxMemoEntries: Int,
            backendPreference: Int,
            colockEnforcementMode: Int,
        ): Long
        @JvmStatic private external fun nativeDestroy(handle: Long)
        @JvmStatic private external fun nativeAttachV9rk(handle: Long, v9rkPathUtf8: String): Int
        @JvmStatic private external fun nativeRequestCancel(handle: Long)
        @JvmStatic private external fun nativeReset(handle: Long, clearMemo: Int): Int
        @JvmStatic private external fun nativeConfigureSamplingV2(
            handle: Long,
            temperature: Float,
            topP: Float,
            topK: Int,
            repeatPenalty: Float,
            hasSeed: Int,
            seed: Long,
            disableThinking: Int,
        ): Int
        @JvmStatic private external fun nativeGenerate(
            handle: Long,
            promptUtf8: String,
            maxNewTokens: Int,
        ): String
        @JvmStatic private external fun nativeGetInfo(handle: Long): String
    }
}
