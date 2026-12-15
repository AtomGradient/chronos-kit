// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package com.atomgradient.chronos

/**
 * Standalone Android Kotlin thin wrapper over `chronos_infer_*` (`libchronos_infer` / `libchronos_v9.so`).
 * Defaults to Phase-1 unlocked `COMPAT (0)` execution on ARM64 / x86_64.
 */
class ChronosInferSession(
    modelPath: String,
    v9rkPath: String? = null,
    maxSeqTokens: Int = 2048,
    maxMemoEntries: Int = 16,
    backendPreference: Int = 0,
    colockEnforcementMode: Int = 0,
) : AutoCloseable {
    private val lock = Any()
    private var handle: Long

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
        init {
            System.loadLibrary("chronos_v9")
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
    }
}
