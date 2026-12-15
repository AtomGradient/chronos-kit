// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package com.atomgradient.chronos

import java.io.File
import java.io.RandomAccessFile
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.KeyStore
import java.security.SecureRandom
import java.security.spec.AlgorithmParameterSpec
import java.util.Arrays
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Standalone Android Kotlin thin wrapper over `chronos_learn_*` (`libchronos_learn` / `libchronos_v9.so`).
 * Uses decoupled `A-Pro-Slots` SDK tier presets (`Standard=0`, `Pro=1`, `Max=2`) with zero binary tier enums,
 * and supports zero-config `AndroidKeyStore` hardware-wrapped sovereign vault keys (`Spec §3.2.3`) as well as
 * headless C-core auto-vault resolution when `androidContext == null`.
 */
class ChronosLearnSession @JvmOverloads constructor(
    ownerKey: String? = null,
    tierKind: Int = TIER_STANDARD,
    dRaw: Int = 0,
    dModel: Int = 0,
    maxHotSlots: Int = 0,
    stateDir: String? = null,
    v9rkPath: String? = null,
    projectionKey: String? = null,
    sketchKey: String? = null,
    androidContext: Any? = null,
) : AutoCloseable {
    private val lock = Any()
    private var handle: Long

    init {
        val effectiveOwnerKey = if (
            ownerKey.isNullOrEmpty() &&
            androidContext != null &&
            !stateDir.isNullOrEmpty() &&
            System.getenv("CHRONOS_MASTER_KEY").isNullOrEmpty()
        ) {
            resolveOrCreateAndroidKeyStoreVaultOwnerKey(androidContext, stateDir)
        } else {
            ownerKey?.takeIf { it.isNotEmpty() }
        }

        val h = nativeCreate(
            effectiveOwnerKey,
            projectionKey?.takeIf { it.isNotEmpty() },
            sketchKey?.takeIf { it.isNotEmpty() },
            tierKind,
            dRaw,
            dModel,
            maxHotSlots,
            stateDir?.takeIf { it.isNotEmpty() },
            v9rkPath?.takeIf { it.isNotEmpty() },
        )
        if (h == 0L) {
            val err = nativeLastError()
            throw IllegalStateException(
                if (err.isNotEmpty()) {
                    "chronos_learn_session_create failed (-403): $err"
                } else {
                    "chronos_learn_session_create failed"
                }
            )
        }
        handle = h
    }

    fun loadV9rkBridge(v9rkPath: String) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeLoadV9rkBridge(handle, v9rkPath)
            check(rc == 0) { "chronos_learn_load_v9rk_bridge failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun saveV9rkBridge(v9rkPath: String) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeSaveV9rkBridge(handle, v9rkPath)
            check(rc == 0) { "chronos_learn_save_v9rk_bridge failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun ingestObservation(
        source: String,
        sourceKind: Int = 0,
        timestampUtcIso: String,
        topic: String,
        text: String,
    ) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeIngest(handle, source, sourceKind, timestampUtcIso, topic, text)
            check(rc == 0) { "chronos_learn_ingest_observation failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun routeReadout(query: String, routeMode: Int = 1, maxSlots: Int = 4): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeRouteReadout(handle, query, routeMode, maxSlots)
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_route_readout failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun introspect(includeCold: Boolean = true, limit: Int = 32, offset: Int = 0): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeIntrospect(handle, if (includeCold) 1 else 0, limit, offset)
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_introspect failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun replay(nowUtcIso: String, clue: String? = null, phaseLevel: Int = 1) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeReplay(handle, clue, nowUtcIso, phaseLevel)
            check(rc == 0) { "chronos_learn_replay failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun saveGeneration(stateDir: String, generationId: Int) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeSaveGeneration(handle, stateDir, generationId)
            check(rc == 0) { "chronos_learn_save_generation failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun loadGeneration(stateDir: String, allowRollback: Boolean = true) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeLoadGeneration(handle, stateDir, if (allowRollback) 1 else 0)
            check(rc == 0) { "chronos_learn_load_generation failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun setCapsuleFormatV2(capsuleFormat: Int = CAPSULE_STRUCTURED_ANTI_BLEED) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeSetCapsuleFormatV2(handle, capsuleFormat)
            check(rc == 0) { "chronos_learn_set_capsule_format_v2 failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun configureColdPagingV2(
        enablePagedV2: Boolean = true,
        maxLruPages: Int = 32,
        resetCounters: Boolean = false,
    ) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeConfigureColdPagingV2(
                handle,
                if (enablePagedV2) 1 else 0,
                maxLruPages,
                if (resetCounters) 1 else 0,
            )
            check(rc == 0) { "chronos_learn_configure_cold_paging_v2 failed with rc=$rc: ${nativeLastError()}" }
        }
    }

    fun getColdPagingStatsV2Json(): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeGetColdPagingStatsV2Json(handle)
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_get_cold_paging_stats_v2 failed: $out")
            }
            return out
        }
    }

    fun ingestExperienceV2(
        source: String,
        observedAtUtc: String,
        topic: String,
        text: String,
        sourceKind: Int = 0,
        observationKind: Int = OBSERVATION_STATE_HEAD,
        spatialScope: Int = SPATIAL_UNSPECIFIED,
        sensitivity: Int = 0,
        validTtlSec: Int = 0,
        outcomeStatus: Int = OUTCOME_UNSPECIFIED,
        epistemicPrecision: Float = 1.0f,
        spatialLocus: String? = null,
        modality: String? = null,
        episodeId: String? = null,
        fragmentIdx: Long = 0L,
        byteSpanStart: Long = 0L,
        byteSpanEnd: Long = 0L,
        receiptSource: String? = null,
        ingestedAtUtc: String? = null,
        stateFingerprint: String? = null,
    ): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeIngestExperienceV2ExtendedJson(
                handle,
                source,
                sourceKind,
                observationKind,
                spatialScope,
                sensitivity,
                validTtlSec,
                outcomeStatus,
                epistemicPrecision,
                observedAtUtc,
                spatialLocus,
                modality,
                topic,
                text,
                episodeId,
                fragmentIdx,
                byteSpanStart,
                byteSpanEnd,
                receiptSource,
                ingestedAtUtc,
                stateFingerprint,
            )
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_ingest_experience_v2 failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun routeReadoutV2(
        query: String,
        routeMode: Int = 1,
        maxSlots: Int = 4,
        neighborHops: Int = 1,
        validAtIso: String? = null,
        knownAtIso: String? = null,
    ): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeRouteReadoutV2Json(
                handle, query, routeMode, maxSlots, neighborHops, validAtIso, knownAtIso,
            )
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_route_readout_v2 failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun routeFederatedV2(
        selfSession: ChronosLearnSession?,
        query: String,
        routeMode: Int = 1,
        maxSlots: Int = 4,
        validAtIso: String? = null,
        knownAtIso: String? = null,
    ): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val selfHandle = if (selfSession == null) {
                0L
            } else if (selfSession === this) {
                handle
            } else {
                synchronized(selfSession.lock) {
                    check(selfSession.handle != 0L) { "selfSession is closed" }
                    selfSession.handle
                }
            }
            val out = nativeRouteFederatedV2Json(
                handle, selfHandle, query, routeMode, maxSlots, validAtIso, knownAtIso,
            )
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_route_federated_v2 failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun purgeRecordsV2(
        originEventId: String? = null,
        topicExact: String? = null,
        sourceExact: String? = null,
        observedStartUtcMs: Long = -1L,
        observedEndUtcMs: Long = -1L,
        recordTombstones: Boolean = true,
        pruneUnleasedOldGenerations: Boolean = true,
        stateDir: String? = null,
        scope: Int = PURGE_AUTO,
    ): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativePurgeRecordsV2ExtendedJson(
                handle,
                originEventId,
                topicExact,
                sourceExact,
                observedStartUtcMs,
                observedEndUtcMs,
                if (recordTombstones) 1 else 0,
                if (pruneUnleasedOldGenerations) 1 else 0,
                stateDir,
                scope,
            )
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_purge_records_v2 failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun interface ReembedCallback {
        fun reembed(rawText: String, dVec: Int): FloatArray
    }

    fun replayReembedV2(
        maxReembedRecords: Int = 16,
        callbackDVec: Int = 0,
        reembedCallback: ReembedCallback? = null,
        clue: String? = null,
        nowUtcIso: String? = null,
        idlePhaseLevel: Int = 1,
    ): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeReplayReembedV2Json(
                handle, maxReembedRecords, callbackDVec, reembedCallback, clue, nowUtcIso, idlePhaseLevel,
            )
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_replay_reembed_v2 failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    fun mergeRetainedBranchV2(
        headStateDir: String,
        branchStateDir: String,
        targetMergedStateDir: String,
    ): String {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val out = nativeMergeRetainedBranchV2Json(
                handle, headStateDir, branchStateDir, targetMergedStateDir,
            )
            if (out.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_learn_zk_merge_retained_branch_v2 failed: $out (${nativeLastError()})")
            }
            return out
        }
    }

    @JvmOverloads
    fun exportBundle(
        bundleOutPath: String,
        stateDir: String? = null,
        passphrase: String? = null,
        recipientDevicePubkey: String? = null,
    ) {
        synchronized(lock) {
            check(handle != 0L) { "ChronosLearnSession is closed" }
            val rc = nativeExportPortableBundle(
                handle,
                stateDir?.takeIf { it.isNotEmpty() },
                bundleOutPath,
                passphrase?.takeIf { it.isNotEmpty() },
                recipientDevicePubkey?.takeIf { it.isNotEmpty() },
            )
            if (rc != 0) {
                throw IllegalStateException(
                    "chronos_learn_export_portable_bundle failed ($rc): ${nativeLastError()}"
                )
            }
        }
    }

    override fun close() {
        synchronized(lock) {
            if (handle != 0L) {
                nativeDestroy(handle)
                handle = 0L
            }
        }
    }

    companion object {
        const val TIER_STANDARD: Int = 0
        const val TIER_PRO: Int = 1
        const val TIER_MAX: Int = 2

        const val CAPSULE_COMPACT_XML: Int = 0
        const val CAPSULE_STANDARD_MARKDOWN: Int = 1
        const val CAPSULE_FLAT_PLAIN_TOP_K: Int = 2
        const val CAPSULE_STRUCTURED_ANTI_BLEED: Int = 3

        const val OBSERVATION_STATE_HEAD: Int = 0
        const val OBSERVATION_EPISODIC_EVENT: Int = 1
        const val OBSERVATION_BOUNDED_WINDOW: Int = 2

        const val SPATIAL_UNSPECIFIED: Int = 0
        const val SPATIAL_LOCAL_FOV: Int = 1
        const val SPATIAL_DOMAIN_WIDE: Int = 2

        const val OUTCOME_UNSPECIFIED: Int = 0
        const val OUTCOME_SUCCEEDED: Int = 1
        const val OUTCOME_FAILED: Int = 2
        const val OUTCOME_PENDING_TELEMETRY: Int = 3
        const val OUTCOME_CONFLICTED: Int = 4
        const val OUTCOME_NO_OP: Int = 5
        const val ROUTE_EVENT_HISTORY: Int = 3
        const val PURGE_AUTO: Int = 0
        const val PURGE_SINGLE_EVENT: Int = 1
        const val RETRACT_CLAIM: Int = 2
        const val PURGE_SUBJECT: Int = 3

        private const val VAULT_SCHEMA_V1: String = "chronos.vault.v1"
        private const val ANDROID_MASTER_KEY_ALIAS: String = "chronos_vault_master_v1"
        private const val DEVICE_IDENTITY_SLOT: String = "device_identity_x25519"
        private const val DEVICE_IDENTITY_AAD: String = "chronos.device_identity.x25519.v1"
        private const val GCM_IV_BYTES: Int = 12
        private const val GCM_TAG_BITS: Int = 128

        init {
            System.loadLibrary("chronos_v9")
        }

        @JvmStatic
        fun lastError(): String = nativeLastError()

        @JvmStatic
        @JvmOverloads
        fun devicePublicKey(keystoreDir: String? = null, androidContext: Any? = null): String {
            if (!keystoreDir.isNullOrEmpty() || androidContext == null) {
                val out = nativeDevicePublicKey(keystoreDir?.takeIf { it.isNotEmpty() })
                if (out.startsWith("ERROR:")) {
                    throw IllegalStateException("chronos_learn_device_get_or_create_pubkey failed: $out (${nativeLastError()})")
                }
                return out
            }

            val keysDir = resolveAndroidKeysDir(androidContext)
            val tmpKsDir = File(keysDir, ".tmp_dev_ks_${UUID.randomUUID()}")
            check(tmpKsDir.mkdirs()) { "Failed to create temporary Android device keystore directory" }
            try {
                val encSlot = File(keysDir, "$DEVICE_IDENTITY_SLOT.enc")
                if (encSlot.isFile) {
                    val skHex = unwrapKeyStringFromAndroidKeyStore(encSlot, DEVICE_IDENTITY_AAD)
                    File(tmpKsDir, "$DEVICE_IDENTITY_SLOT.key").writeText(skHex, StandardCharsets.UTF_8)
                }
                val out = nativeDevicePublicKey(tmpKsDir.absolutePath)
                if (out.startsWith("ERROR:")) {
                    throw IllegalStateException("chronos_learn_device_get_or_create_pubkey failed: $out (${nativeLastError()})")
                }
                if (!encSlot.isFile) {
                    val createdKeyFile = File(tmpKsDir, "$DEVICE_IDENTITY_SLOT.key")
                    if (createdKeyFile.isFile) {
                        val skHex = createdKeyFile.readText(StandardCharsets.UTF_8).trim()
                        wrapKeyStringToAndroidKeyStore(skHex, DEVICE_IDENTITY_AAD, encSlot)
                    }
                }
                return out
            } finally {
                secureWipeDirectory(tmpKsDir)
            }
        }

        @JvmStatic
        @JvmOverloads
        fun importBundle(
            bundlePath: String,
            targetStateDir: String,
            passphrase: String? = null,
            keystoreDir: String? = null,
            androidContext: Any? = null,
        ): String {
            if (!keystoreDir.isNullOrEmpty() || androidContext == null || !System.getenv("CHRONOS_MASTER_KEY").isNullOrEmpty()) {
                val out = nativeImportPortableBundle(
                    bundlePath,
                    targetStateDir,
                    passphrase?.takeIf { it.isNotEmpty() },
                    keystoreDir?.takeIf { it.isNotEmpty() },
                )
                if (out.startsWith("ERROR:")) {
                    throw IllegalStateException("chronos_learn_import_portable_bundle failed: $out (${nativeLastError()})")
                }
                return out
            }

            val keysDir = resolveAndroidKeysDir(androidContext)
            val tmpKsDir = File(keysDir, ".tmp_imp_ks_${UUID.randomUUID()}")
            check(tmpKsDir.mkdirs()) { "Failed to create temporary Android import keystore directory" }
            try {
                val encDevSlot = File(keysDir, "$DEVICE_IDENTITY_SLOT.enc")
                if (encDevSlot.isFile) {
                    val skHex = unwrapKeyStringFromAndroidKeyStore(encDevSlot, DEVICE_IDENTITY_AAD)
                    File(tmpKsDir, "$DEVICE_IDENTITY_SLOT.key").writeText(skHex, StandardCharsets.UTF_8)
                }
                val out = nativeImportPortableBundle(
                    bundlePath,
                    targetStateDir,
                    passphrase?.takeIf { it.isNotEmpty() },
                    tmpKsDir.absolutePath,
                )
                if (out.startsWith("ERROR:")) {
                    throw IllegalStateException("chronos_learn_import_portable_bundle failed: $out (${nativeLastError()})")
                }
                val vaultFile = File(targetStateDir, "vault.json")
                val vaultId = readVaultIdStrict(vaultFile)
                val importedKeyFile = File(tmpKsDir, "$vaultId.key")
                if (!importedKeyFile.isFile) {
                    throw IllegalStateException("Imported vault key '$vaultId.key' missing from staging keystore (-403)")
                }
                val ownerKeyStr = importedKeyFile.readText(StandardCharsets.UTF_8).trim()
                val dstEnc = File(keysDir, "$vaultId.enc")
                wrapKeyStringToAndroidKeyStore(ownerKeyStr, vaultId, dstEnc)
                return out
            } finally {
                secureWipeDirectory(tmpKsDir)
            }
        }

        private fun resolveAndroidKeysDir(androidContext: Any): File {
            val baseDir: File = try {
                androidContext.javaClass.getMethod("getNoBackupFilesDir").invoke(androidContext) as File
            } catch (_: NoSuchMethodException) {
                val filesDir = androidContext.javaClass.getMethod("getFilesDir").invoke(androidContext) as File
                File(filesDir, "no_backup")
            }
            val keysDir = File(baseDir, "chronos_keys")
            if (!keysDir.exists() && !keysDir.mkdirs() && !keysDir.isDirectory) {
                throw IllegalStateException("Failed to create Android chronos_keys directory: ${keysDir.absolutePath}")
            }
            return keysDir
        }

        private fun getOrCreateAndroidMasterKey(): SecretKey {
            val ks = KeyStore.getInstance("AndroidKeyStore")
            ks.load(null)
            val existing = ks.getEntry(ANDROID_MASTER_KEY_ALIAS, null)
            if (existing is KeyStore.SecretKeyEntry) {
                return existing.secretKey
            }
            val builderCls = Class.forName("android.security.keystore.KeyGenParameterSpec\$Builder")
            val ctor = builderCls.getConstructor(String::class.java, Int::class.javaPrimitiveType)
            // PURPOSE_ENCRYPT (1) | PURPOSE_DECRYPT (2) == 3
            val builder = ctor.newInstance(ANDROID_MASTER_KEY_ALIAS, 3)
            builderCls.getMethod("setBlockModes", Array<String>::class.java)
                .invoke(builder, arrayOf("GCM"))
            builderCls.getMethod("setEncryptionPaddings", Array<String>::class.java)
                .invoke(builder, arrayOf("NoPadding"))
            builderCls.getMethod("setKeySize", Int::class.javaPrimitiveType)
                .invoke(builder, 256)
            val spec = builderCls.getMethod("build").invoke(builder) as AlgorithmParameterSpec
            val kg = KeyGenerator.getInstance("AES", "AndroidKeyStore")
            kg.init(spec)
            return kg.generateKey()
        }

        private fun bytesToLowerHex(bytes: ByteArray): String {
            val hexChars = "0123456789abcdef"
            val sb = StringBuilder(bytes.size * 2)
            for (b in bytes) {
                val v = b.toInt() and 0xFF
                sb.append(hexChars[v ushr 4])
                sb.append(hexChars[v and 0x0F])
            }
            return sb.toString()
        }

        private fun tryDecodeStrictHex32(s: String): ByteArray? {
            if (s.length != 64) return null
            val out = ByteArray(32)
            for (i in 0 until 32) {
                val hi = Character.digit(s[i * 2], 16)
                val lo = Character.digit(s[i * 2 + 1], 16)
                if (hi < 0 || lo < 0 || s[i * 2] in 'A'..'F' || s[i * 2 + 1] in 'A'..'F') {
                    Arrays.fill(out, 0.toByte())
                    return null
                }
                out[i] = ((hi shl 4) or lo).toByte()
            }
            return out
        }

        private fun wrapRawBytesToAndroidKeyStore(plain: ByteArray, aadUtf8: String, dstEncFile: File) {
            val masterKey = getOrCreateAndroidMasterKey()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, masterKey)
            cipher.updateAAD(aadUtf8.toByteArray(StandardCharsets.UTF_8))
            val ctAndTag = cipher.doFinal(plain)
            val iv = cipher.iv
            if (iv == null || iv.size != GCM_IV_BYTES) {
                throw IllegalStateException("AndroidKeyStore AES/GCM returned invalid IV length")
            }
            val packed = ByteArray(GCM_IV_BYTES + ctAndTag.size)
            System.arraycopy(iv, 0, packed, 0, GCM_IV_BYTES)
            System.arraycopy(ctAndTag, 0, packed, GCM_IV_BYTES, ctAndTag.size)
            val tmp = File(dstEncFile.parentFile, ".${dstEncFile.name}.tmp.${UUID.randomUUID()}")
            try {
                tmp.writeBytes(packed)
                Files.move(
                    tmp.toPath(),
                    dstEncFile.toPath(),
                    StandardCopyOption.REPLACE_EXISTING,
                    StandardCopyOption.ATOMIC_MOVE,
                )
            } catch (_: Exception) {
                if (tmp.exists()) {
                    Files.move(tmp.toPath(), dstEncFile.toPath(), StandardCopyOption.REPLACE_EXISTING)
                } else {
                    throw IllegalStateException("Failed to persist AndroidKeyStore wrapped key file")
                }
            }
        }

        private fun wrapKeyStringToAndroidKeyStore(ownerKey: String, aadUtf8: String, dstEncFile: File) {
            val raw32 = tryDecodeStrictHex32(ownerKey)
            if (raw32 != null) {
                try {
                    wrapRawBytesToAndroidKeyStore(raw32, aadUtf8, dstEncFile)
                } finally {
                    Arrays.fill(raw32, 0.toByte())
                }
                return
            }
            val utf8 = ownerKey.toByteArray(StandardCharsets.UTF_8)
            // Prefix non-64-hex legacy explicit keys with 0x00 (ensuring total length != 32)
            val padNl = (1 + utf8.size == 32)
            val framed = ByteArray(1 + utf8.size + if (padNl) 1 else 0)
            framed[0] = 0.toByte()
            System.arraycopy(utf8, 0, framed, 1, utf8.size)
            if (padNl) framed[framed.size - 1] = '\n'.code.toByte()
            try {
                wrapRawBytesToAndroidKeyStore(framed, aadUtf8, dstEncFile)
            } finally {
                Arrays.fill(utf8, 0.toByte())
                Arrays.fill(framed, 0.toByte())
            }
        }

        private fun unwrapKeyStringFromAndroidKeyStore(encFile: File, aadUtf8: String): String {
            val blob = encFile.readBytes()
            if (blob.size <= GCM_IV_BYTES + 16) {
                throw IllegalStateException("Corrupted AndroidKeyStore wrapped key file (-403)")
            }
            val masterKey = getOrCreateAndroidMasterKey()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            val gcmSpec = GCMParameterSpec(GCM_TAG_BITS, blob, 0, GCM_IV_BYTES)
            cipher.init(Cipher.DECRYPT_MODE, masterKey, gcmSpec)
            cipher.updateAAD(aadUtf8.toByteArray(StandardCharsets.UTF_8))
            val pt = try {
                cipher.doFinal(blob, GCM_IV_BYTES, blob.size - GCM_IV_BYTES)
            } catch (e: Exception) {
                throw IllegalStateException("AndroidKeyStore AES-GCM unwrap failed (-403): ${e.message}", e)
            }
            try {
                if (pt.size == 32) {
                    return bytesToLowerHex(pt)
                }
                if (pt.isNotEmpty() && pt[0] == 0.toByte()) {
                    return String(pt, 1, pt.size - 1, StandardCharsets.UTF_8).trimEnd('\n', '\r')
                }
                throw IllegalStateException("Unexpected unwrapped AndroidKeyStore key payload length (-403)")
            } finally {
                Arrays.fill(pt, 0.toByte())
            }
        }

        private fun isValidVaultId(vid: String): Boolean {
            if (vid.length < 8 || vid.length > 128) return false
            return vid.all { ch ->
                ch in 'a'..'z' || ch in 'A'..'Z' || ch in '0'..'9' || ch == '_' || ch == '-'
            }
        }

        private fun extractSimpleJsonString(doc: String, key: String): String? {
            val needle = "\"$key\""
            var idx = doc.indexOf(needle)
            if (idx < 0) return null
            idx += needle.length
            while (idx < doc.length && doc[idx].isWhitespace()) idx++
            if (idx >= doc.length || doc[idx] != ':') return null
            idx++
            while (idx < doc.length && doc[idx].isWhitespace()) idx++
            if (idx >= doc.length || doc[idx] != '"') return null
            idx++
            val sb = StringBuilder()
            while (idx < doc.length && doc[idx] != '"') {
                if (doc[idx] == '\\') return null
                sb.append(doc[idx])
                idx++
            }
            if (idx >= doc.length || doc[idx] != '"') return null
            return sb.toString()
        }

        private fun readVaultIdStrict(vaultFile: File): String {
            if (!vaultFile.isFile || vaultFile.length() <= 0L || vaultFile.length() > 16384L) {
                throw IllegalStateException("Malformed or unreadable state_dir/vault.json (-403)")
            }
            val content = vaultFile.readText(StandardCharsets.UTF_8)
            val schema = extractSimpleJsonString(content, "schema")
            val vid = extractSimpleJsonString(content, "vault_id")
            if (schema != VAULT_SCHEMA_V1 || vid == null || !isValidVaultId(vid)) {
                throw IllegalStateException("Malformed or unsupported state_dir/vault.json (-403)")
            }
            return vid
        }

        private fun hasExistingGenerationalFiles(sdir: File): Boolean {
            if (!sdir.isDirectory) return false
            if (File(sdir, "generation_manifest.json").exists() ||
                File(sdir, "generation_manifest.prev.json").exists() ||
                File(sdir, "generation_manifest.json.prev").exists()
            ) {
                return true
            }
            val entries = sdir.listFiles() ?: return false
            return entries.any { f ->
                val n = f.name
                n.endsWith(".safetensors") && (
                    n.startsWith("hot_state.gen_") ||
                    n.startsWith("cold_replay.gen_") ||
                    n.startsWith("v9_hot_gen_") ||
                    n.startsWith("v9_cold_gen_")
                )
            }
        }

        private fun missingVaultKeyErrorMessage(vaultId: String): String {
            return "Vault key for '$vaultId' not found in local keystore (raw state_dir copy or ephemeral container detected). (-403) " +
                "Migrate across machines/devices with export_bundle / import_bundle, or set CHRONOS_MASTER_KEY."
        }

        @Synchronized
        private fun resolveOrCreateAndroidKeyStoreVaultOwnerKey(androidContext: Any, stateDir: String): String {
            val sdir = File(stateDir)
            if (!sdir.exists() && !sdir.mkdirs() && !sdir.isDirectory) {
                throw IllegalStateException("Failed to create stateDir: $stateDir")
            }
            val keysDir = resolveAndroidKeysDir(androidContext)
            val vaultFile = File(sdir, "vault.json")
            if (vaultFile.exists()) {
                val vid = readVaultIdStrict(vaultFile)
                val encFile = File(keysDir, "$vid.enc")
                if (!encFile.isFile) {
                    throw IllegalStateException(missingVaultKeyErrorMessage(vid))
                }
                return unwrapKeyStringFromAndroidKeyStore(encFile, vid)
            }

            if (hasExistingGenerationalFiles(sdir)) {
                throw IllegalStateException(missingVaultKeyErrorMessage("unindexed_state_dir"))
            }

            val rng = SecureRandom()
            val vidBytes = ByteArray(16)
            rng.nextBytes(vidBytes)
            val candVid = "vlt_${bytesToLowerHex(vidBytes)}"

            val keyBytes = ByteArray(32)
            do {
                rng.nextBytes(keyBytes)
            } while (keyBytes.all { it == 0.toByte() })

            val candOwnerHex: String
            val candEncFile = File(keysDir, "$candVid.enc")
            try {
                candOwnerHex = bytesToLowerHex(keyBytes)
                wrapRawBytesToAndroidKeyStore(keyBytes, candVid, candEncFile)
            } finally {
                Arrays.fill(keyBytes, 0.toByte())
            }

            val payload = "{\n  \"schema\": \"$VAULT_SCHEMA_V1\",\n  \"vault_id\": \"$candVid\"\n}\n"
            val tmpVault = File(sdir, ".vault.json.tmp.${UUID.randomUUID()}")
            tmpVault.writeText(payload, StandardCharsets.UTF_8)
            var wonRace = false
            try {
                try {
                    Files.createLink(vaultFile.toPath(), tmpVault.toPath())
                    wonRace = true
                } catch (_: UnsupportedOperationException) {
                    if (vaultFile.createNewFile()) {
                        vaultFile.writeText(payload, StandardCharsets.UTF_8)
                        wonRace = true
                    }
                } catch (_: java.nio.file.FileAlreadyExistsException) {
                    wonRace = false
                }
            } finally {
                tmpVault.delete()
            }

            if (wonRace) {
                return candOwnerHex
            }

            secureWipeFile(candEncFile)
            val winnerVid = readVaultIdStrict(vaultFile)
            val winnerEnc = File(keysDir, "$winnerVid.enc")
            if (!winnerEnc.isFile) {
                throw IllegalStateException(missingVaultKeyErrorMessage(winnerVid))
            }
            return unwrapKeyStringFromAndroidKeyStore(winnerEnc, winnerVid)
        }

        private fun secureWipeFile(f: File) {
            try {
                if (f.isFile) {
                    val len = f.length()
                    if (len in 1..65536) {
                        RandomAccessFile(f, "rw").use { raf ->
                            raf.seek(0)
                            raf.write(ByteArray(len.toInt()))
                            raf.fd.sync()
                        }
                    }
                }
            } catch (_: Exception) {
            } finally {
                f.delete()
            }
        }

        private fun secureWipeDirectory(dir: File) {
            if (!dir.exists()) return
            dir.listFiles()?.forEach { child ->
                if (child.isDirectory) {
                    secureWipeDirectory(child)
                } else {
                    secureWipeFile(child)
                }
            }
            dir.delete()
        }

        @JvmStatic external fun nativeAbiVersion(): Int
        @JvmStatic external fun nativeResolveTierProfileJson(tierKind: Int): String
        @JvmStatic private external fun nativeLastError(): String
        @JvmStatic private external fun nativeCreate(
            ownerKey: String?,
            projectionKey: String?,
            sketchKey: String?,
            tierKind: Int,
            dRaw: Int,
            dModel: Int,
            maxHotSlots: Int,
            stateDir: String?,
            v9rkPath: String?,
        ): Long
        @JvmStatic private external fun nativeDestroy(handle: Long)
        @JvmStatic private external fun nativeLoadV9rkBridge(handle: Long, v9rkPathUtf8: String): Int
        @JvmStatic private external fun nativeSaveV9rkBridge(handle: Long, v9rkPathUtf8: String): Int
        @JvmStatic private external fun nativeIngest(
            handle: Long,
            sourceUtf8: String,
            sourceKind: Int,
            timestampUtcIso: String,
            topicUtf8: String,
            textUtf8: String,
        ): Int
        @JvmStatic private external fun nativeRouteReadout(
            handle: Long,
            queryUtf8: String,
            routeMode: Int,
            maxSlots: Int,
        ): String
        @JvmStatic private external fun nativeIntrospect(
            handle: Long,
            includeCold: Int,
            limit: Int,
            offset: Int,
        ): String
        @JvmStatic private external fun nativeReplay(
            handle: Long,
            clue: String?,
            nowUtcIso: String,
            phaseLevel: Int,
        ): Int
        @JvmStatic private external fun nativeSaveGeneration(
            handle: Long,
            stateDirUtf8: String,
            generationId: Int,
        ): Int
        @JvmStatic private external fun nativeLoadGeneration(
            handle: Long,
            stateDirUtf8: String,
            allowRollback: Int,
        ): Int
        @JvmStatic private external fun nativeSetCapsuleFormatV2(
            handle: Long,
            capsuleFormat: Int,
        ): Int
        @JvmStatic private external fun nativeConfigureColdPagingV2(
            handle: Long,
            enablePagedV2: Int,
            maxLruPages: Int,
            resetCounters: Int,
        ): Int
        @JvmStatic private external fun nativeGetColdPagingStatsV2Json(handle: Long): String
        @JvmStatic private external fun nativeIngestExperienceV2ExtendedJson(
            handle: Long,
            sourceUtf8: String,
            sourceKind: Int,
            observationKind: Int,
            spatialScope: Int,
            sensitivity: Int,
            validTtlSec: Int,
            outcomeStatus: Int,
            epistemicPrecision: Float,
            observedAtUtc: String,
            spatialLocus: String?,
            modality: String?,
            topicUtf8: String,
            textUtf8: String,
            episodeId: String?,
            fragmentIdx: Long,
            byteSpanStart: Long,
            byteSpanEnd: Long,
            receiptSource: String?,
            ingestedAtUtc: String?,
            stateFingerprint: String?,
        ): String
        @JvmStatic private external fun nativeRouteReadoutV2Json(
            handle: Long,
            queryUtf8: String,
            routeMode: Int,
            maxSlots: Int,
            neighborHops: Int,
            validAtIso: String?,
            knownAtIso: String?,
        ): String
        @JvmStatic private external fun nativeRouteFederatedV2Json(
            worldHandle: Long,
            selfHandle: Long,
            queryUtf8: String,
            routeMode: Int,
            maxSlots: Int,
            validAtIso: String?,
            knownAtIso: String?,
        ): String
        @JvmStatic private external fun nativePurgeRecordsV2ExtendedJson(
            handle: Long,
            originEventId: String?,
            topicExact: String?,
            sourceExact: String?,
            observedStartUtcMs: Long,
            observedEndUtcMs: Long,
            recordTombstones: Int,
            pruneUnleasedOldGenerations: Int,
            stateDir: String?,
            scope: Int,
        ): String
        @JvmStatic private external fun nativeReplayReembedV2Json(
            handle: Long,
            maxReembedRecords: Int,
            callbackDVec: Int,
            reembedCallback: ReembedCallback?,
            clue: String?,
            nowUtcIso: String?,
            idlePhaseLevel: Int,
        ): String
        @JvmStatic private external fun nativeMergeRetainedBranchV2Json(
            handle: Long,
            headStateDir: String,
            branchStateDir: String,
            targetMergedStateDir: String,
        ): String
        @JvmStatic private external fun nativeDevicePublicKey(keystoreDir: String?): String
        @JvmStatic private external fun nativeExportPortableBundle(
            handle: Long,
            stateDir: String?,
            bundleOutPath: String,
            passphrase: String?,
            recipientDevicePubkey: String?,
        ): Int
        @JvmStatic private external fun nativeImportPortableBundle(
            bundlePath: String,
            targetStateDir: String,
            passphrase: String?,
            keystoreDir: String?,
        ): String
    }
}
