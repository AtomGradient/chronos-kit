package com.atomgradient.chronos

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import java.io.File
import java.io.RandomAccessFile
import java.nio.file.FileAlreadyExistsException
import java.nio.file.FileSystems
import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import java.nio.file.Paths
import java.nio.file.StandardCopyOption
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.PosixFilePermissions
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.spec.AlgorithmParameterSpec
import java.time.Instant
import java.time.temporal.ChronoUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.Mac
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Hardware acceleration backends for Android Smartphone & Android Automotive OS (AAOS).
 */
enum class ChronosComputeBackend(val id: String) {
    AUTO("chronos-auto-router"),
    QNN_HTP("qualcomm-qnn-htp-v75"),
    NEUROPILOT_APU("mediatek-neuropilot-apu-7"),
    VULKAN_COMPUTE("vulkan-1.3-subgroup-f16"),
    OPENCL_ADRENO("opencl-3.0-adreno"),
    CPU_NEON("arm64-v8.2a-neon-dotprod");

    /**
     * Maps Kotlin backend choice to C ABI `ChronosInferBackendKind` (`CHRONOS_INFER_BACKEND_AUTO = 0`
     * for `AUTO`, `VULKAN_COMPUTE` auto-routing, and `RUNTIME_DEFERRED` coprocessors; `2` for `CPU_NEON`).
     */
    fun toCAbiBackendPreference(): Int = when (this) {
        CPU_NEON -> ChronosInferSession.BACKEND_CPU_SIMD
        AUTO, QNN_HTP, NEUROPILOT_APU, VULKAN_COMPUTE, OPENCL_ADRENO -> ChronosInferSession.BACKEND_AUTO
    }
}

/**
 * Android KeyStore / StrongBox Keymaster TEE provider for the User-Sovereign Key Factor (K_owner).
 */
object ChronosStrongBoxKeyProvider {
    private const val ANDROID_KEYSTORE = "AndroidKeyStore"
    private const val KEY_ALIAS = "com.atomgradient.chronos.v9.owner_master_key"

    fun deriveOwnerKeyFactor(passkeyDomain: String, fallbackSecret: String? = null): String {
        if (passkeyDomain.isEmpty()) {
            throw IllegalArgumentException("passkeyDomain must not be empty")
        }
        return try {
            val ks = KeyStore.getInstance(ANDROID_KEYSTORE)
            ks.load(null)
            val secretKey: SecretKey = (ks.getKey(KEY_ALIAS, null) as? SecretKey) ?: run {
                val specBuilderCls = Class.forName("android.security.keystore.KeyGenParameterSpec\$Builder")
                // PURPOSE_SIGN == 4
                val builder = specBuilderCls
                    .getConstructor(String::class.java, Int::class.javaPrimitiveType)
                    .newInstance(KEY_ALIAS, 4)
                val spec = specBuilderCls.getMethod("build").invoke(builder) as AlgorithmParameterSpec
                val kg = KeyGenerator.getInstance("HmacSHA256", ANDROID_KEYSTORE)
                kg.init(spec)
                kg.generateKey()
            }
            val mac = Mac.getInstance("HmacSHA256")
            mac.init(secretKey)
            val digest = mac.doFinal("CHRONOS_V9_STRONGBOX:$passkeyDomain".toByteArray(Charsets.UTF_8))
            digest.joinToString("") { "%02x".format(it) }
        } catch (primaryErr: Throwable) {
            if (!fallbackSecret.isNullOrEmpty()) {
                return fallbackSecret
            }
            val jniDerived = try {
                ChronosV9JniRunner.nativeDeriveStrongBoxKey(passkeyDomain)
            } catch (jniErr: Throwable) {
                throw SecurityException("Android StrongBox/KeyStore hardware key derivation failed", jniErr)
            }
            if (jniDerived.isNullOrEmpty() || jniDerived.startsWith("ERROR:")) {
                throw SecurityException("Android StrongBox/KeyStore hardware key derivation failed: $jniDerived", primaryErr)
            }
            jniDerived
        }
    }

    private val keystoreLock = Any()
    private val V9_AK_MAGIC = "V9AK2\n".toByteArray(Charsets.US_ASCII)

    private fun isSafeLabel(s: String): Boolean {
        if (s.isEmpty() || s.length > 128) return false
        return s.all { c ->
            (c in 'a'..'z') || (c in 'A'..'Z') || (c in '0'..'9') ||
                c == '.' || c == '_' || c == '-'
        } && s != "." && s != ".."
    }

    private fun sha256Hex(input: String): String =
        MessageDigest.getInstance("SHA-256")
            .digest(input.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }

    private fun resolveAndroidPersistentAndLegacyDirs(): Pair<File, List<File>> {
        val legacyCandidates = mutableListOf<File>()
        var persistentDir: File? = System.getenv("CHRONOS_V9_ANDROID_FILES_DIR")
            ?.takeIf { it.isNotEmpty() }
            ?.let { File(it) }

        val appObj: Any? = try {
            val atCls = Class.forName("android.app.ActivityThread")
            atCls.getMethod("currentApplication").invoke(null) ?: run {
                val at = atCls.getMethod("currentActivityThread").invoke(null)
                if (at != null) {
                    val f = atCls.getDeclaredField("mInitialApplication").apply { isAccessible = true }
                    f.get(at)
                } else {
                    null
                }
            }
        } catch (_: Throwable) {
            null
        }

        if (appObj != null) {
            val ctxCls = appObj.javaClass
            val noBackup = try { ctxCls.getMethod("getNoBackupFilesDir").invoke(appObj) as? File } catch (_: Throwable) { null }
            val filesDir = try { ctxCls.getMethod("getFilesDir").invoke(appObj) as? File } catch (_: Throwable) { null }
            val cacheDir = try { ctxCls.getMethod("getCacheDir").invoke(appObj) as? File } catch (_: Throwable) { null }
            if (persistentDir == null) {
                persistentDir = noBackup ?: filesDir
            }
            if (filesDir != null) legacyCandidates.add(filesDir)
            if (noBackup != null) legacyCandidates.add(noBackup)
            if (cacheDir != null) legacyCandidates.add(cacheDir)
        }

        val tmpProp = System.getProperty("java.io.tmpdir")?.takeIf { it.isNotEmpty() }
        if (tmpProp != null) {
            val tmpDir = File(tmpProp)
            legacyCandidates.add(tmpDir)
            if (persistentDir == null && (tmpDir.name == "cache" || tmpDir.name == "code_cache")) {
                val sandboxRoot = tmpDir.parentFile
                if (sandboxRoot != null) {
                    val siblingNoBackup = File(sandboxRoot, "no_backup")
                    val siblingFiles = File(sandboxRoot, "files")
                    persistentDir = when {
                        siblingNoBackup.isDirectory || siblingNoBackup.mkdirs() -> siblingNoBackup
                        siblingFiles.isDirectory || siblingFiles.mkdirs() -> siblingFiles
                        else -> null
                    }
                    legacyCandidates.add(siblingFiles)
                }
            }
        }

        val resolved = persistentDir
            ?: throw SecurityException("Unable to resolve persistent Android app storage directory")
        resolved.mkdirs()
        val resolvedCanon = resolved.canonicalFile
        if (resolvedCanon.name == "cache" || resolvedCanon.name == "code_cache") {
            throw SecurityException("Refusing evictable cache directory for persistent owner keystore: $resolvedCanon")
        }
        val filteredLegacy = legacyCandidates
            .mapNotNull { runCatching { it.canonicalFile }.getOrNull() }
            .distinct()
            .filter { it != resolvedCanon }
        return Pair(resolvedCanon, filteredLegacy)
    }

    private fun readAndUnsealV9Ak2(
        path: Path,
        secretKey: SecretKey,
        aadBytes: ByteArray
    ): ByteArray {
        if (Files.isSymbolicLink(path) || !Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS)) {
            throw SecurityException("Refusing non-regular or symlink keystore file: $path")
        }
        val raw = Files.readAllBytes(path)
        if (raw.size < V9_AK_MAGIC.size + 1 + 12 + 32 + 16) {
            throw SecurityException("Truncated V9AK2 keystore envelope")
        }
        for (i in V9_AK_MAGIC.indices) {
            if (raw[i] != V9_AK_MAGIC[i]) {
                throw SecurityException("Invalid V9AK2 keystore header")
            }
        }
        val ivLen = raw[V9_AK_MAGIC.size].toInt() and 0xFF
        if (ivLen < 12 || ivLen > 16 || raw.size != V9_AK_MAGIC.size + 1 + ivLen + 48) {
            throw SecurityException("Malformed V9AK2 IV/ciphertext length")
        }
        val iv = raw.copyOfRange(V9_AK_MAGIC.size + 1, V9_AK_MAGIC.size + 1 + ivLen)
        val ct = raw.copyOfRange(V9_AK_MAGIC.size + 1 + ivLen, raw.size)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, secretKey, GCMParameterSpec(128, iv))
        cipher.updateAAD(aadBytes)
        val pt = try {
            cipher.doFinal(ct)
        } catch (e: Throwable) {
            throw SecurityException("AndroidKeyStore V9AK2 GCM authentication failed", e)
        }
        if (pt.size != 32 || pt.all { it == 0.toByte() }) {
            pt.fill(0)
            throw SecurityException("Invalid unwrapped owner key material")
        }
        return pt
    }

    private fun sealV9Ak2Bytes(
        ownerRaw: ByteArray,
        secretKey: SecretKey,
        aadBytes: ByteArray
    ): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, secretKey)
        cipher.updateAAD(aadBytes)
        val iv = cipher.iv
        if (iv == null || iv.size < 12 || iv.size > 16) {
            throw SecurityException("Unexpected AndroidKeyStore AES-GCM IV size")
        }
        val ct = cipher.doFinal(ownerRaw)
        val outBytes = ByteArray(V9_AK_MAGIC.size + 1 + iv.size + ct.size)
        System.arraycopy(V9_AK_MAGIC, 0, outBytes, 0, V9_AK_MAGIC.size)
        outBytes[V9_AK_MAGIC.size] = iv.size.toByte()
        System.arraycopy(iv, 0, outBytes, V9_AK_MAGIC.size + 1, iv.size)
        System.arraycopy(ct, 0, outBytes, V9_AK_MAGIC.size + 1 + iv.size, ct.size)
        return outBytes
    }

    private fun generateHardwareAesKey(specBuilderCls: Class<*>, keyAlias: String): SecretKey {
        // PURPOSE_ENCRYPT (1) or PURPOSE_DECRYPT (2) == 3
        val builder = specBuilderCls
            .getConstructor(String::class.java, Int::class.javaPrimitiveType)
            .newInstance(keyAlias, 3)
        specBuilderCls.getMethod("setBlockModes", Array<String>::class.java)
            .invoke(builder, arrayOf("GCM"))
        specBuilderCls.getMethod("setEncryptionPaddings", Array<String>::class.java)
            .invoke(builder, arrayOf("NoPadding"))
        specBuilderCls.getMethod("setKeySize", Int::class.javaPrimitiveType)
            .invoke(builder, 256)
        val spec = specBuilderCls.getMethod("build").invoke(builder) as AlgorithmParameterSpec
        val kg = KeyGenerator.getInstance("AES", ANDROID_KEYSTORE)
        kg.init(spec)
        return kg.generateKey()
    }

    private fun enforceOwnerOnlyPermissions(path: Path) {
        if (FileSystems.getDefault().supportedFileAttributeViews().contains("posix")) {
            Files.setPosixFilePermissions(path, PosixFilePermissions.fromString("rw-------"))
        } else {
            val f = path.toFile()
            f.setReadable(false, false)
            f.setWritable(false, false)
            if (!f.setReadable(true, true) || !f.setWritable(true, true)) {
                throw SecurityException("Failed to enforce owner-only permissions on $path")
            }
        }
    }

    private fun writeAndPublishSealedFile(
        targetFile: File,
        outBytes: ByteArray,
        rng: SecureRandom,
        replaceExisting: Boolean = false
    ): Boolean {
        val parent = targetFile.parentFile ?: File(".")
        if (!parent.exists() && !parent.mkdirs() && !parent.isDirectory) {
            throw SecurityException("Failed to create keystore parent directory: $parent")
        }
        val tmpFile = File(parent, "${targetFile.name}.tmp.${rng.nextLong()}")
        val tmpPath = tmpFile.toPath()
        try {
            Files.write(tmpPath, outBytes, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)
            enforceOwnerOnlyPermissions(tmpPath)
            java.nio.channels.FileChannel.open(tmpPath, StandardOpenOption.WRITE).use { ch ->
                ch.force(true)
            }
            if (replaceExisting) {
                try {
                    Files.move(tmpPath, targetFile.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
                } catch (_: java.nio.file.AtomicMoveNotSupportedException) {
                    Files.move(tmpPath, targetFile.toPath(), StandardCopyOption.REPLACE_EXISTING)
                }
            } else {
                Files.move(tmpPath, targetFile.toPath())
            }
            return true
        } catch (_: FileAlreadyExistsException) {
            runCatching { Files.deleteIfExists(tmpPath) }
            return false
        } catch (e: Throwable) {
            runCatching { Files.deleteIfExists(tmpPath) }
            throw SecurityException("Failed to seal and fsync keystore file: $targetFile", e)
        }
    }

    private fun tryAndroidKeyStoreHardwareSealOrOpen(
        serviceDomain: String,
        accountAlias: String,
        fallbackKeystoreFile: String?
    ): Pair<String, String>? {
        val ks: KeyStore = try {
            KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        } catch (_: Throwable) {
            return null
        }
        val specBuilderCls = try {
            Class.forName("android.security.keystore.KeyGenParameterSpec\$Builder")
        } catch (_: Throwable) {
            return null
        }

        val ctxSha = sha256Hex("$serviceDomain|$accountAlias")
        val ctxSha24 = ctxSha.substring(0, 24)
        val defaultKeyAlias = "com.atomgradient.chronos.v9.owner_wrap.$ctxSha24"
        val aadBytes = "chronos.v9.akgcm.v2|$serviceDomain|$accountAlias".toByteArray(Charsets.UTF_8)

        val isDefaultTarget = fallbackKeystoreFile.isNullOrEmpty()
        val targetFile: File
        val legacyFiles: List<File>
        val primaryKeyAlias: String

        if (isDefaultTarget) {
            val (persistentBase, legacyBases) = resolveAndroidPersistentAndLegacyDirs()
            val relName = "keystore_$ctxSha24.v9ak"
            targetFile = File(File(persistentBase, "chronos"), relName)
            legacyFiles = legacyBases.map { File(File(it, "chronos"), relName) }
            primaryKeyAlias = defaultKeyAlias
        } else {
            val rawPath = Paths.get(fallbackKeystoreFile!!)
            if (Files.isSymbolicLink(rawPath)) {
                throw SecurityException("Refusing symlink keystore target: $fallbackKeystoreFile")
            }
            val rawFile = rawPath.toFile()
            val canonParent = (rawFile.absoluteFile.parentFile ?: File(".")).canonicalFile
            targetFile = File(canonParent, rawFile.name)
            legacyFiles = emptyList()
            val fileSha24 = sha256Hex("$serviceDomain|$accountAlias|${targetFile.path}").substring(0, 24)
            primaryKeyAlias = "com.atomgradient.chronos.v9.owner_wrap.f.$fileSha24"
        }

        synchronized(keystoreLock) {
            targetFile.parentFile?.mkdirs()
            val lockFile = File(targetFile.parentFile ?: File("."), "${targetFile.name}.lock")
            RandomAccessFile(lockFile, "rw").use { raf ->
                raf.channel.lock().use {
                    val targetPath = targetFile.toPath()
                    if (Files.isSymbolicLink(targetPath)) {
                        throw SecurityException("Refusing symlink keystore target: $targetFile")
                    }
                    val doneMarkerFile = File(targetFile.parentFile ?: File("."), "${targetFile.name}.v2done")
                    val doneMarkerPath = doneMarkerFile.toPath()
                    if (Files.isSymbolicLink(doneMarkerPath)) {
                        throw SecurityException("Refusing symlink migration marker: $doneMarkerFile")
                    }
                    val rng = SecureRandom()
                    val writeExplicitDoneMarker = {
                        if (!isDefaultTarget && !Files.exists(doneMarkerPath, LinkOption.NOFOLLOW_LINKS)) {
                            writeAndPublishSealedFile(
                                doneMarkerFile,
                                "v2\n".toByteArray(Charsets.US_ASCII),
                                rng,
                                replaceExisting = true
                            )
                        }
                    }

                    val existingKey = ks.getKey(primaryKeyAlias, null) as? SecretKey
                    val migrationCompleted = Files.exists(doneMarkerPath, LinkOption.NOFOLLOW_LINKS)

                    if (Files.exists(targetPath, LinkOption.NOFOLLOW_LINKS)) {
                        if (existingKey != null) {
                            val directPt: ByteArray? = try {
                                readAndUnsealV9Ak2(targetPath, existingKey, aadBytes)
                            } catch (primaryErr: SecurityException) {
                                if (isDefaultTarget || migrationCompleted) {
                                    throw primaryErr
                                }
                                null
                            }
                            if (directPt != null) {
                                try {
                                    writeExplicitDoneMarker()
                                    legacyFiles.forEach { leg ->
                                        runCatching { Files.deleteIfExists(leg.toPath()) }
                                    }
                                    return Pair(directPt.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                                } finally {
                                    directPt.fill(0)
                                }
                            }
                            // Resume interrupted explicit-file re-key: dedicated hardware key was created before
                            // atomic envelope replacement finished; verify under legacySharedKey and complete re-seal.
                            val legacySharedKey = ks.getKey(defaultKeyAlias, null) as? SecretKey
                                ?: throw SecurityException("AndroidKeyStore V9AK2 GCM authentication failed")
                            val resumedPt = readAndUnsealV9Ak2(targetPath, legacySharedKey, aadBytes)
                            try {
                                val resealed = sealV9Ak2Bytes(resumedPt, existingKey, aadBytes)
                                if (!writeAndPublishSealedFile(targetFile, resealed, rng, replaceExisting = true)) {
                                    throw SecurityException("Failed to publish resumed re-sealed keystore file: $targetFile")
                                }
                                writeExplicitDoneMarker()
                                return Pair(resumedPt.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                            } finally {
                                resumedPt.fill(0)
                            }
                        }
                        if (!isDefaultTarget && !migrationCompleted) {
                            val legacySharedKey = ks.getKey(defaultKeyAlias, null) as? SecretKey
                            if (legacySharedKey != null) {
                                val pt = readAndUnsealV9Ak2(targetPath, legacySharedKey, aadBytes)
                                try {
                                    val dedicatedKey = generateHardwareAesKey(specBuilderCls, primaryKeyAlias)
                                    val resealed = sealV9Ak2Bytes(pt, dedicatedKey, aadBytes)
                                    if (!writeAndPublishSealedFile(targetFile, resealed, rng, replaceExisting = true)) {
                                        throw SecurityException("Failed to publish migrated dedicated keystore file: $targetFile")
                                    }
                                    writeExplicitDoneMarker()
                                    return Pair(pt.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                                } finally {
                                    pt.fill(0)
                                }
                            }
                        }
                        throw SecurityException("Missing AndroidKeyStore hardware wrapping key for existing keystore")
                    }

                    if (isDefaultTarget && existingKey != null) {
                        for (legFile in legacyFiles) {
                            val legPath = legFile.toPath()
                            if (Files.isSymbolicLink(legPath)) {
                                throw SecurityException("Refusing symlink legacy keystore candidate: $legFile")
                            }
                            if (Files.exists(legPath, LinkOption.NOFOLLOW_LINKS)) {
                                val migratedPt = readAndUnsealV9Ak2(legPath, existingKey, aadBytes)
                                try {
                                    val resealed = sealV9Ak2Bytes(migratedPt, existingKey, aadBytes)
                                    if (!writeAndPublishSealedFile(targetFile, resealed, rng)) {
                                        val winPt = readAndUnsealV9Ak2(targetPath, existingKey, aadBytes)
                                        try {
                                            return Pair(winPt.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                                        } finally {
                                            winPt.fill(0)
                                        }
                                    }
                                    legacyFiles.forEach { lf ->
                                        runCatching {
                                            Files.deleteIfExists(lf.toPath())
                                            Files.deleteIfExists(File(lf.parentFile ?: File("."), "${lf.name}.lock").toPath())
                                        }
                                    }
                                    return Pair(migratedPt.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                                } finally {
                                    migratedPt.fill(0)
                                }
                            }
                        }
                    }

                    if (existingKey != null) {
                        throw SecurityException(
                            "Unrecoverable Android owner credential: hardware wrapping key ($primaryKeyAlias) exists in AndroidKeyStore without a recoverable sealed keystore record; explicit recovery required"
                        )
                    }

                    val secretKey = generateHardwareAesKey(specBuilderCls, primaryKeyAlias)
                    val ownerRaw = ByteArray(32)
                    do {
                        rng.nextBytes(ownerRaw)
                    } while (ownerRaw.all { it == 0.toByte() })

                    try {
                        val outBytes = sealV9Ak2Bytes(ownerRaw, secretKey, aadBytes)
                        if (!writeAndPublishSealedFile(targetFile, outBytes, rng)) {
                            val winPt = readAndUnsealV9Ak2(targetPath, secretKey, aadBytes)
                            try {
                                writeExplicitDoneMarker()
                                return Pair(winPt.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                            } finally {
                                winPt.fill(0)
                            }
                        }
                        writeExplicitDoneMarker()
                        return Pair(ownerRaw.joinToString("") { "%02x".format(it) }, "AndroidKeyStoreHardwareGCM")
                    } finally {
                        ownerRaw.fill(0)
                    }
                }
            }
        }
    }

    fun getOrCreateOsOwnerKeyHex(
        serviceDomain: String,
        accountAlias: String,
        fallbackKeystoreFile: String? = null
    ): Pair<String, String> {
        if (!isSafeLabel(serviceDomain) || !isSafeLabel(accountAlias)) {
            throw IllegalArgumentException("Invalid serviceDomain or accountAlias label")
        }
        tryAndroidKeyStoreHardwareSealOrOpen(serviceDomain, accountAlias, fallbackKeystoreFile)?.let {
            return it
        }
        val raw = ChronosV9JniRunner.nativeGetOrCreateOsOwnerKeyHex(
            serviceDomain,
            accountAlias,
            fallbackKeystoreFile
        )
        if (raw.startsWith("ERROR:")) {
            throw SecurityException("chronos_v9_sdk_get_or_create_os_owner_key_hex failed: $raw")
        }
        val parts = raw.split("|", limit = 2)
        return Pair(parts[0], parts.getOrElse(1) { "" })
    }
}

data class ChronosDeviceIdentity(
    val publicIdentityJson: String,
    val signingPrivHex: String,
    val kemPrivHex: String
)

class ChronosSyncClient(
    syncStoreDir: String,
    configJson: String
) : AutoCloseable {
    private val rwLock = java.util.concurrent.locks.ReentrantReadWriteLock()
    private var handle: Long

    init {
        val outRc = IntArray(1)
        val opened = ChronosV9JniRunner.nativeSyncOpenJson(syncStoreDir, configJson, outRc)
        if (opened == 0L) {
            throw IllegalArgumentException("chronos_v9_sdk_sync_open_json failed: ${outRc[0]}")
        }
        handle = opened
    }

    private inline fun <T> withReadHandle(block: (Long) -> T): T {
        val r = rwLock.readLock()
        r.lock()
        try {
            val h = handle
            if (h == 0L) {
                throw IllegalStateException("ChronosSyncClient is closed")
            }
            return block(h)
        } finally {
            r.unlock()
        }
    }

    fun statusJson(): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeSyncStatusJson(h)
        if (raw.startsWith("ERROR:")) {
            throw IllegalStateException("chronos_v9_sdk_sync_status_json failed: $raw")
        }
        raw
    }

    suspend fun stageLocal(
        activeStateDir: String,
        dRaw: Int = 0,
        dModel: Int = 0,
        projKey: String = "chronos-v9-sovereign-projection-v1",
        sketchKey: String = "chronos-v9-sovereign-sketch-v1",
        ownerKey: String,
        issuedAtUnixSec: Long,
        deviceSigningPrivHex: String
    ): Pair<String, String> = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeSyncStageLocal(
                h, activeStateDir, dRaw, dModel, projKey, sketchKey, ownerKey, issuedAtUnixSec, deviceSigningPrivHex
            )
            if (raw.isEmpty() || raw[0] != "OK") {
                throw IllegalStateException("chronos_v9_sdk_sync_stage_local failed: ${raw.firstOrNull()}")
            }
            Pair(raw[1], raw[2])
        }
    }

    suspend fun applyReceiptJson(
        commitReceiptJson: String,
        dRaw: Int = 0,
        dModel: Int = 0,
        projKey: String = "chronos-v9-sovereign-projection-v1",
        sketchKey: String = "chronos-v9-sovereign-sketch-v1",
        ownerKey: String
    ): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeSyncApplyReceiptJson(
                h, commitReceiptJson, dRaw, dModel, projKey, sketchKey, ownerKey
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_v9_sdk_sync_apply_receipt_json failed: $raw")
            }
            raw
        }
    }

    suspend fun restoreRemote(
        generationManifestJson: String,
        hotCiphertext: ByteArray,
        coldCiphertext: ByteArray,
        dRaw: Int = 0,
        dModel: Int = 0,
        projKey: String = "chronos-v9-sovereign-projection-v1",
        sketchKey: String = "chronos-v9-sovereign-sketch-v1",
        ownerKey: String,
        targetStateDir: String,
        trustedIssuerPubkeySha256: String,
        trustedIssuerPubkeyB64url: String
    ): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeSyncRestore(
                h, generationManifestJson, hotCiphertext, coldCiphertext,
                dRaw, dModel, projKey, sketchKey, ownerKey, targetStateDir,
                trustedIssuerPubkeySha256, trustedIssuerPubkeyB64url
            )
            if (raw.startsWith("ERROR:")) {
                throw SecurityException("chronos_v9_sdk_sync_restore failed: $raw")
            }
            raw
        }
    }

    suspend fun stageDeleteJson(versionId: String): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeSyncStageDeleteJson(h, versionId)
            if (raw.startsWith("ERROR:")) {
                throw IllegalArgumentException("chronos_v9_sdk_sync_stage_delete_json failed: $raw")
            }
            raw
        }
    }

    suspend fun applyDeleteAck(
        versionId: String,
        idempotencyKey: String,
        updatedUsedCiphertextBytes: Long
    ) = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val rc = ChronosV9JniRunner.nativeSyncApplyDeleteAck(
                h, versionId, idempotencyKey, updatedUsedCiphertextBytes
            )
            if (rc != 0) {
                throw IllegalStateException("chronos_v9_sdk_sync_apply_delete_ack_json failed: $rc")
            }
        }
    }

    override fun close() {
        val w = rwLock.writeLock()
        w.lock()
        try {
            val h = handle
            if (h != 0L) {
                handle = 0L
                ChronosV9JniRunner.nativeSyncClose(h)
            }
        } finally {
            w.unlock()
        }
    }
}

class ChronosLeaseStore(
    leaseStoreDir: String,
    configJson: String
) : AutoCloseable {
    private val rwLock = java.util.concurrent.locks.ReentrantReadWriteLock()
    private var handle: Long

    init {
        val outRc = IntArray(1)
        val opened = ChronosV9JniRunner.nativeLeaseOpenJson(leaseStoreDir, configJson, outRc)
        if (opened == 0L) {
            throw IllegalArgumentException("chronos_v9_sdk_lease_open_json failed: ${outRc[0]}")
        }
        handle = opened
    }

    private inline fun <T> withReadHandle(block: (Long) -> T): T {
        val r = rwLock.readLock()
        r.lock()
        try {
            val h = handle
            if (h == 0L) {
                throw IllegalStateException("ChronosLeaseStore is closed")
            }
            return block(h)
        } finally {
            r.unlock()
        }
    }

    fun buildRegistrationJson(
        sdkVersion: String,
        platform: String = "android",
        appId: String? = null,
        challengeId: String,
        challengeNonceB64url: String,
        releaseId: String,
        modelId: String,
        modelSha256: String,
        idempotencyKey: String,
        enrollmentTicketJson: String? = null,
        nowUnixSec: Long,
        deviceSigningPrivHex: String
    ): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeLeaseBuildRegistrationJson(
            h, sdkVersion, platform, appId, challengeId, challengeNonceB64url,
            releaseId, modelId, modelSha256, idempotencyKey, enrollmentTicketJson,
            nowUnixSec, deviceSigningPrivHex
        )
        if (raw.startsWith("ERROR:")) {
            throw IllegalStateException("chronos_v9_sdk_lease_build_registration_json failed: $raw")
        }
        raw
    }

    fun getGrantBindingJson(modelId: String? = null): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeLeaseGetGrantBindingJson(h, modelId)
        if (raw.startsWith("ERROR:")) {
            throw IllegalStateException("chronos_v9_sdk_lease_get_grant_binding_json failed: $raw")
        }
        raw
    }

    fun buildRenewalJson(
        challengeId: String,
        challengeNonceB64url: String,
        releaseId: String,
        modelId: String,
        modelSha256: String,
        idempotencyKey: String,
        nowUnixSec: Long,
        deviceSigningPrivHex: String
    ): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeLeaseBuildRenewalJson(
            h, challengeId, challengeNonceB64url, releaseId, modelId,
            modelSha256, idempotencyKey, nowUnixSec, deviceSigningPrivHex
        )
        if (raw.startsWith("ERROR:")) {
            throw IllegalStateException("chronos_v9_sdk_lease_build_renewal_json failed: $raw")
        }
        raw
    }

    suspend fun saveArtifactsWithKeyring(
        deviceGrantJson: String? = null,
        modelUnlockEnvelopeJson: String? = null,
        platformKeyringJson: String,
        nowUnixSec: Long
    ) = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val rc = ChronosV9JniRunner.nativeLeaseSaveArtifactsWithKeyring(
                h, deviceGrantJson, modelUnlockEnvelopeJson, platformKeyringJson, nowUnixSec
            )
            if (rc != 0) {
                throw SecurityException("chronos_v9_sdk_lease_save_artifacts_with_keyring failed: $rc")
            }
        }
    }

    suspend fun checkOfflineJson(
        expectedReleaseId: String? = null,
        modelId: String,
        expectedModelSha256: String,
        nowUnixSec: Long
    ): Pair<String, String> = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeLeaseCheckOfflineJson(
                h, expectedReleaseId, modelId, expectedModelSha256, nowUnixSec
            )
            if (raw.isEmpty() || raw[0] != "OK") {
                throw SecurityException("chronos_v9_sdk_lease_check_offline_json failed: ${raw.firstOrNull()}")
            }
            Pair(raw[1], raw[2])
        }
    }

    fun recordRevocation(
        revokedKid: String? = null,
        revokedGrantId: String? = null,
        revokedLeaseId: String? = null
    ) = withReadHandle { h ->
        val rc = ChronosV9JniRunner.nativeLeaseRecordRevocation(h, revokedKid, revokedGrantId, revokedLeaseId)
        if (rc != 0) {
            throw IllegalStateException("chronos_v9_sdk_lease_record_revocation failed: $rc")
        }
    }

    override fun close() {
        val w = rwLock.writeLock()
        w.lock()
        try {
            val h = handle
            if (h != 0L) {
                handle = 0L
                ChronosV9JniRunner.nativeLeaseClose(h)
            }
        } finally {
            w.unlock()
        }
    }
}

/**
 * ULTRA-P4-1 / DEBT-3: Android Smartphone & AAOS Smart Cockpit Native Runtime SDK (Kotlin Coroutines + JNI).
 *
 * Wraps `libchronos_v9_core` and `libedge_native_infer` via `ChronosV9JniRunner` with zero stub returns.
 */
class ChronosV9Engine(
    val dRaw: Int = 4096,
    val dModel: Int = 256,
    private val projKey: String = "chronos-v9-sovereign-projection-v1",
    private val sketchKey: String = "chronos-v9-sovereign-sketch-v1",
    private val ownerKey: String,
    val backend: ChronosComputeBackend = ChronosComputeBackend.AUTO
) : AutoCloseable {

    private val handleLock = java.util.concurrent.locks.ReentrantReadWriteLock()
    private var nativeHandle: Long
    @Volatile
    private var loadedBundlePath: String = ""

    init {
        val created = ChronosV9JniRunner.nativeCreate(
            dRaw, dModel, projKey, sketchKey, ownerKey
        )
        if (created == 0L) {
            throw IllegalStateException("chronos dual-library nativeCreate failed to initialize native handle")
        }
        ChronosV9JniRunner.nativeSetPreferMetalBackend(
            created,
            if (backend.toCAbiBackendPreference() == ChronosInferSession.BACKEND_CPU_SIMD) 0 else 1
        )
        nativeHandle = created
    }

    private inline fun <T> withReadHandle(block: (Long) -> T): T {
        val r = handleLock.readLock()
        r.lock()
        try {
            val h = nativeHandle
            if (h == 0L) {
                throw IllegalStateException("ChronosV9Engine is closed")
            }
            return block(h)
        } finally {
            r.unlock()
        }
    }

    val coreVersion: String
        get() = ChronosV9JniRunner.nativeVersion()

    val versionManifestJson: String
        get() = ChronosV9JniRunner.nativeVersionManifestJson()

    val keyProviderName: String
        get() = ChronosV9JniRunner.nativeKeyProviderName()

    fun validateVersionManifestJson(manifestJson: String): Int {
        return ChronosV9JniRunner.nativeValidateVersionManifestJson(manifestJson)
    }

    fun configureSovereignPolicy(
        emProtectionMode: Int = 1,
        requireSealedEmCache: Boolean = true,
        colockEnforcementMode: Int = 0,
        lineageId: String = "chronos-v9-lineage-v1",
        expectedModelFingerprintSha256: String = ""
    ): Int = withReadHandle { h ->
        ChronosV9JniRunner.nativeConfigureSovereignPolicy(
            h,
            emProtectionMode,
            if (requireSealedEmCache) 1 else 0,
            colockEnforcementMode,
            lineageId,
            expectedModelFingerprintSha256
        )
    }

    fun configureEmPrefixCache(
        cacheDir: String,
        maxQaEntries: Int = 8,
        maxStressEntries: Int = 4,
        maxPrefixBudgetTokens: Int = 384
    ): Int = withReadHandle { h ->
        ChronosV9JniRunner.nativeConfigureEmPrefixCache(
            h,
            cacheDir,
            maxQaEntries,
            maxStressEntries,
            maxPrefixBudgetTokens
        )
    }

    fun bindModelPath(
        modelSafetensorsPath: String,
        maxSeqTokens: Int = 0,
        maxMemoEntries: Int = -1
    ): Int = withReadHandle { h ->
        ChronosV9JniRunner.nativeBindModelPathEx(
            h,
            modelSafetensorsPath,
            maxSeqTokens,
            maxMemoEntries
        )
    }

    private fun extractFlatJsonString(json: String, key: String): String {
        val needle = "\"$key\""
        var i = 0
        val n = json.length
        var depth = 0
        var inStr = false
        while (i < n) {
            val c = json[i]
            if (inStr) {
                if (c == '\\' && i + 1 < n) { i += 2; continue }
                if (c == '"') inStr = false
                i++; continue
            }
            if (c == '{') { depth++; i++; continue }
            if (c == '}') { depth--; i++; continue }
            if (c == '"') {
                if (depth == 1 && json.startsWith(needle, i)) {
                    var j = i + needle.length
                    while (j < n && json[j].isWhitespace()) j++
                    if (j < n && json[j] == ':') {
                        j++
                        while (j < n && json[j].isWhitespace()) j++
                        if (j < n && json[j] == '"') {
                            j++
                            val sb = StringBuilder()
                            while (j < n) {
                                val sc = json[j++]
                                if (sc == '"') return sb.toString()
                                if (sc == '\\' && j < n) {
                                    when (val esc = json[j++]) {
                                        '"', '\\', '/' -> sb.append(esc)
                                        'n' -> sb.append('\n')
                                        'r' -> sb.append('\r')
                                        't' -> sb.append('\t')
                                        'b' -> sb.append('\b')
                                        'f' -> sb.append('\u000C')
                                        'u' -> if (j + 4 <= n) {
                                            sb.append(json.substring(j, j + 4).toInt(16).toChar())
                                            j += 4
                                        }
                                    }
                                } else {
                                    sb.append(sc)
                                }
                            }
                        }
                    }
                }
                inStr = true
            }
            i++
        }
        return ""
    }

    fun queryExecutionModeJson(): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeQueryExecutionModeJson(h)
        if (raw.isEmpty() || raw.contains("\"ok\":false")) {
            throw IllegalStateException("nativeQueryExecutionModeJson failed: $raw")
        }
        raw
    }

    fun queryExecutionMode(): Map<String, String> {
        val raw = queryExecutionModeJson()
        return mapOf(
            "mode" to extractFlatJsonString(raw, "mode"),
            "backend" to extractFlatJsonString(raw, "backend"),
            "model_family" to extractFlatJsonString(raw, "model_family"),
            "fallback_reason" to extractFlatJsonString(raw, "fallback_reason")
        )
    }

    suspend fun commitGenerationalState(
        stateDir: String,
        generationId: Int,
        faultMode: Int = 0
    ): Pair<String, String> = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeCommitGenerationalState(h, stateDir, generationId, faultMode)
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("nativeCommitGenerationalState failed: $raw")
            }
            val parts = raw.split(":")
            Pair(parts[1], parts[2])
        }
    }

    suspend fun loadGenerationalState(stateDir: String): Map<String, Any> = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeLoadGenerationalState(h, stateDir)
            if (raw.startsWith("ERROR:")) {
                throw SecurityException("nativeLoadGenerationalState failed: $raw")
            }
            loadedBundlePath = stateDir
            val parts = raw.split(":")
            mapOf(
                "generation_id" to parts[1].toInt(),
                "rolled_back" to (parts[2].toInt() != 0),
                "hot_hash" to parts[3],
                "cold_hash" to parts[4]
            )
        }
    }

    // Wave 1 T-01 (SDK-LIFECYCLE): Thin 1:1 wrappers into dual-library lifecycle C-ABI
    fun lifecycleStatusJson(): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeGetLifecycleStatusJson(h)
        if (raw.startsWith("ERROR:")) {
            throw IllegalStateException("nativeGetLifecycleStatusJson failed: $raw")
        }
        raw
    }

    suspend fun openOrRecoverStateDir(
        stateDir: String,
        allowRollback: Boolean = true
    ): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeOpenOrRecoverStateDir(
                h,
                stateDir,
                if (allowRollback) 1 else 0
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("nativeOpenOrRecoverStateDir failed: $raw")
            }
            loadedBundlePath = stateDir
            raw
        }
    }

    fun adoptExternalToolReceipt(
        expectedGenerationId: Int,
        catalogSha256: String,
        materialSha256: String,
        toolCount: Int
    ): Int = withReadHandle { h ->
        ChronosV9JniRunner.nativeAdoptExternalToolReceipt(
            h,
            expectedGenerationId,
            catalogSha256,
            materialSha256,
            toolCount
        )
    }

    fun computeToolCatalogDigests(
        topics: Array<String>,
        texts: Array<String>
    ): Pair<String, String> {
        val raw = ChronosV9JniRunner.nativeComputeToolCatalogDigests(topics, texts)
        if (raw.startsWith("ERROR:")) {
            throw IllegalArgumentException("nativeComputeToolCatalogDigests failed: $raw")
        }
        val parts = raw.split(":")
        return Pair(parts[1], parts[2])
    }

    suspend fun reconcileToolCatalog(
        stateDirOrEmpty: String = "",
        timestampIso: String = "",
        catalogSha256: String = "",
        materialSha256: String = "",
        topics: Array<String>,
        texts: Array<String>,
        pruneMissing: Boolean = true,
        allowMaterialMigration: Boolean = true,
        nTok: Int = 4,
        faultMode: Int = 0
    ): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeReconcileToolCatalog(
                h,
                stateDirOrEmpty,
                timestampIso,
                catalogSha256,
                materialSha256,
                topics,
                texts,
                if (pruneMissing) 1 else 0,
                if (allowMaterialMigration) 1 else 0,
                nTok,
                faultMode
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("nativeReconcileToolCatalog failed: $raw")
            }
            raw
        }
    }

    suspend fun transactLearnEvent(
        stateDir: String,
        source: String,
        timestampIso: String,
        topic: String,
        text: String,
        nTok: Int = 4,
        faultMode: Int = 0
    ): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeTransactLearnEvent(
                h, stateDir, source, timestampIso, topic, text, nTok, faultMode
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("nativeTransactLearnEvent failed: $raw")
            }
            raw
        }
    }

    suspend fun transactReinterpretClue(
        stateDir: String,
        clueSource: String,
        clueTimestampIso: String,
        clueTopic: String,
        clueText: String,
        nTok: Int = 4,
        faultMode: Int = 0
    ): String = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeTransactReinterpretClue(
                h, stateDir, clueSource, clueTimestampIso, clueTopic, clueText, nTok, faultMode
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("nativeTransactReinterpretClue failed: $raw")
            }
            raw
        }
    }

    fun markLifecycleNeedsReload(): Int = withReadHandle { h ->
        ChronosV9JniRunner.nativeMarkLifecycleNeedsReload(h)
    }

    suspend fun reinterpretColdClue(
        source: String,
        timestampIso: String,
        topic: String,
        clueText: String
    ): Map<String, Int> = withContext(Dispatchers.Default) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeReinterpretColdClue(h, source, timestampIso, topic, clueText)
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("nativeReinterpretColdClue failed: $raw")
            }
            val parts = raw.split(":")
            mapOf(
                "reinterpreted_count" to parts[1].toInt(),
                "independent_support_count" to parts[2].toInt(),
                "total_replay_count" to parts[3].toInt()
            )
        }
    }

    suspend fun verifyAndMigrateBundle(
        bundlePath: String,
        migratedOutPath: String? = null
    ): Pair<String, Long> = withContext(Dispatchers.IO) {
        val raw = ChronosV9JniRunner.nativeVerifyAndMigrateBundle(bundlePath, ownerKey, migratedOutPath)
        if (raw.startsWith("ERROR:")) {
            throw SecurityException("Chronos V9 2FA bundle verification failed: $raw")
        }
        val parts = raw.split(":")
        Pair(parts[0], parts[1].toLong())
    }

    suspend fun saveStateBundle(bundlePath: String): Pair<String, Long> = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeSaveStateBundle(h, bundlePath, ownerKey)
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_v9_save_state_bundle failed: $raw")
            }
            loadedBundlePath = bundlePath
            val parts = raw.split(":")
            Pair(parts[0], parts[1].toLong())
        }
    }

    suspend fun loadStateBundle(bundlePath: String): Pair<String, Int> = withContext(Dispatchers.IO) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeLoadStateBundle(h, bundlePath, ownerKey)
            if (raw.startsWith("ERROR:")) {
                throw SecurityException("chronos_v9_load_state_bundle failed: $raw")
            }
            loadedBundlePath = bundlePath
            val parts = raw.split(":")
            Pair(parts[0], parts[1].toInt())
        }
    }

    suspend fun learnRecord(
        recordId: String,
        content: String,
        timestampIso: String,
        speaker: String = "owner"
    ): Map<String, Any> = withContext(Dispatchers.Default) {
        withReadHandle { h ->
            val raw = ChronosV9JniRunner.nativeIngestEvent(
                h,
                speaker,
                timestampIso,
                recordId,
                content
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_v9_ingest_event failed: $raw")
            }
            val parts = raw.split(":")
            val relationCode = parts[1].toInt()
            val activeSlots = parts[2].toInt()
            mapOf(
                "record_id" to recordId,
                "speaker" to speaker,
                "timestamp_iso" to timestampIso,
                "backend" to backend.id,
                "learned_relation" to relationCode,
                "active_slots" to activeSlots
            )
        }
    }

    suspend fun learnToolProtocol(
        toolName: String,
        schemaJson: String,
        version: String,
        timestampIso: String = "2026-11-07T00:00:00+08:00"
    ): Map<String, Any> = withContext(Dispatchers.Default) {
        withReadHandle { h ->
            val payload = "[ToolProtocol:$toolName@$version] $schemaJson"
            val raw = ChronosV9JniRunner.nativeIngestEvent(
                h,
                "tool_protocol",
                timestampIso,
                toolName,
                payload
            )
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("learnToolProtocol ingest failed: $raw")
            }
            val parts = raw.split(":")
            mapOf(
                "tool_name" to toolName,
                "version" to version,
                "backend" to backend.id,
                "learned_relation" to parts[1].toInt(),
                "active_slots" to parts[2].toInt()
            )
        }
    }

    fun requestCancel() {
        val r = handleLock.readLock()
        if (r.tryLock()) {
            try { if (nativeHandle != 0L) ChronosV9JniRunner.nativeRuntimeRequestCancel(nativeHandle) }
            finally { r.unlock() }
        }
    }

    fun answerStream(
        query: String,
        bundlePath: String = "",
        modelSafetensorsPath: String,
        maxNewTokens: Int = 48,
        priorToolCall: String = "",
        toolObservation: String = "",
        validAtIso: String = "",
        knownAtIso: String = ""
    ): Flow<String> = channelFlow {
        val nowIso = Instant.now().truncatedTo(ChronoUnit.SECONDS).toString()
        val effValid = validAtIso.ifEmpty { nowIso }
        val effKnown = knownAtIso.ifEmpty { nowIso }
        if (bundlePath.isNotEmpty() && loadedBundlePath != bundlePath) {
            val (loadedHash, restoredSlots) = loadStateBundle(bundlePath)
            send("{\"event\":\"bundle_loaded\",\"persisted_state_hash\":\"$loadedHash\",\"restored_slots\":$restoredSlots}")
        }
        invokeOnClose { cause -> if (cause != null) requestCancel() }
        val ansRaw = withReadHandle { h ->
            ChronosV9JniRunner.nativeRuntimeQueryAnswerStreaming(
                h, modelSafetensorsPath, query, 0, effValid, effKnown, priorToolCall, toolObservation, maxNewTokens,
                ChronosV9JniRunner.TokenStreamCallback { stepIndex, tokenId, pieceUtf8 ->
                    if (!isActive) { ChronosV9JniRunner.nativeRuntimeRequestCancel(h); return@TokenStreamCallback false }
                    val sent = trySend("{\"event\":\"token_delta\",\"step_index\":$stepIndex,\"token_id\":$tokenId,\"text\":\"${escapeJsonString(pieceUtf8 ?: "")}\"}")
                    if (sent.isClosed) { ChronosV9JniRunner.nativeRuntimeRequestCancel(h); false } else true
                }
            )
        }
        if (ansRaw.startsWith("ERROR:")) throw IllegalStateException("nativeRuntimeQueryAnswerStreaming failed: $ansRaw")
        val parts = ansRaw.split(":", limit = 4)
        if (isActive) {
            send("{\"event\":\"answer_complete\",\"backend\":\"${backend.id}\",\"routed_slots\":${parts[2].toInt()},\"finish_reason\":\"${escapeJsonString(parts[0])}\",\"generated_tokens\":${parts[1].toInt()},\"answer\":\"${escapeJsonString(parts.last())}\"}")
        }
    }.flowOn(Dispatchers.IO)

    private fun escapeJsonString(raw: String): String = buildString(raw.length + 16) {
        for (ch in raw) when (ch) {
            '\\' -> append("\\\\"); '"' -> append("\\\""); '\b' -> append("\\b"); '\u000C' -> append("\\f")
            '\n' -> append("\\n"); '\r' -> append("\\r"); '\t' -> append("\\t")
            else -> if (ch.code < 0x20) append(String.format("\\u%04x", ch.code)) else append(ch)
        }
    }

    fun answerAutoTool(
        modelSafetensorsPath: String,
        question: String,
        nowUtcIso: String,
        nowLocalStr: String,
        sessionHistoryJson: String? = null,
        routeMode: Int = 0,
        maxNewTokens: Int = 64,
        allowMemoReuse: Boolean = true
    ): String = withReadHandle { h ->
        val out = ChronosV9JniRunner.nativeRuntimeAnswerAutoTool(
            h,
            modelSafetensorsPath,
            question,
            nowUtcIso,
            nowLocalStr,
            sessionHistoryJson,
            routeMode,
            maxNewTokens,
            if (allowMemoReuse) 1 else 0
        )
        if (out.startsWith("ERROR:")) {
            throw IllegalStateException("nativeRuntimeAnswerAutoTool failed: $out")
        }
        out
    }

    fun buildAutoToolPlannerPrompt(
        question: String,
        nowUtcIso: String,
        nowLocalStr: String,
        sessionHistoryJson: String? = null
    ): String = withReadHandle { h ->
        val out = ChronosV9JniRunner.nativeBuildAutoToolPlannerPrompt(
            h, question, nowUtcIso, nowLocalStr, sessionHistoryJson
        )
        if (out.startsWith("ERROR:")) {
            throw IllegalStateException("nativeBuildAutoToolPlannerPrompt failed: $out")
        }
        out
    }

    fun parseMemoryToolCallJson(rawModelText: String, nowUtcIso: String = ""): String? {
        val out = ChronosV9JniRunner.nativeParseMemoryToolCallJson(rawModelText, nowUtcIso)
        return out.ifEmpty { null }
    }

    fun detectGenerationDegeneration(question: String, answer: String, finishReason: String = "eos"): String {
        return ChronosV9JniRunner.nativeDetectGenerationDegeneration(question, answer, finishReason)
    }

    override fun close() {
        requestCancel()
        val w = handleLock.writeLock()
        w.lock()
        try {
            val h = nativeHandle
            if (h != 0L) {
                nativeHandle = 0L
                loadedBundlePath = ""
                ChronosV9JniRunner.nativeDestroy(h)
            }
        } finally {
            w.unlock()
        }
    }

    fun applyModelUnlockEnvelopeP256(
        envelopeJson: String,
        platformKeyringJson: String,
        expectedProjectId: String,
        expectedEnvironment: String,
        expectedDeviceId: String,
        expectedGrantId: String,
        expectedReleaseId: String,
        expectedModelId: String,
        expectedModelSha256: String,
        deviceP256KemPrivHex: String,
        nowUnixSec: Long,
        archTag: String? = null
    ): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeApplyModelUnlockP256(
            h,
            envelopeJson,
            platformKeyringJson,
            expectedProjectId,
            expectedEnvironment,
            expectedDeviceId,
            expectedGrantId,
            expectedReleaseId,
            expectedModelId,
            expectedModelSha256,
            deviceP256KemPrivHex,
            nowUnixSec,
            archTag
        )
        if (raw.startsWith("ERROR:")) {
            throw SecurityException("chronos_v9_sdk_runtime_apply_model_unlock_p256 failed: $raw")
        }
        raw
    }

    fun mintPublicAgentHandle(
        lineageId: String,
        generationId: Int,
        taskNonce: String
    ): String = withReadHandle { h ->
        val raw = ChronosV9JniRunner.nativeMintPublicAgentHandle(
            h,
            lineageId,
            generationId,
            taskNonce
        )
        if (raw.startsWith("ERROR:")) {
            throw IllegalStateException("chronos_v9_sdk_runtime_mint_public_agent_handle failed: $raw")
        }
        raw
    }

    companion object {
        fun generateDeviceIdentity(
            signingSuite: String = "ECDSA-P256-SHA256",
            kemSuite: String = "DHKEM-P256-HKDF-SHA256"
        ): ChronosDeviceIdentity {
            val raw = ChronosV9JniRunner.nativeGenerateDeviceIdentityJson(signingSuite, kemSuite)
            if (raw.isEmpty() || raw[0] != "OK") {
                throw IllegalArgumentException("chronos_v9_sdk_generate_device_identity_json failed: ${raw.firstOrNull()}")
            }
            return ChronosDeviceIdentity(
                publicIdentityJson = raw[1],
                signingPrivHex = raw[2],
                kemPrivHex = raw[3]
            )
        }

        fun generateRecoveryKeyCode(): String {
            val raw = ChronosV9JniRunner.nativeRecoveryGenerateCode()
            if (raw.startsWith("ERROR:")) {
                throw IllegalStateException("chronos_v9_sdk_recovery_generate_code failed: $raw")
            }
            return raw
        }

        fun createRecoveryCommitmentJson(
            spaceId: String,
            keyGeneration: Int,
            kdfSuite: String,
            kdfIterations: Int,
            recoveryCode: String,
            projKey: String = "chronos-v9-sovereign-projection-v1",
            sketchKey: String = "chronos-v9-sovereign-sketch-v1",
            ownerKey: String,
            createdByDeviceId: String,
            creatorEd25519PrivHex: String,
            createdAtUnixSec: Long
        ): String {
            val raw = ChronosV9JniRunner.nativeRecoveryCreateCommitmentJson(
                spaceId, keyGeneration, kdfSuite, kdfIterations, recoveryCode,
                projKey, sketchKey, ownerKey, createdByDeviceId,
                creatorEd25519PrivHex, createdAtUnixSec
            )
            if (raw.startsWith("ERROR:")) {
                throw SecurityException("chronos_v9_sdk_recovery_create_commitment_json failed: $raw")
            }
            return raw
        }

        fun sealDeviceToDeviceKeyEnvelopeJson(
            envelopeId: String,
            spaceId: String,
            lineageId: String,
            keyGeneration: Int,
            issuerDeviceId: String,
            issuerEd25519PrivHex: String,
            recipientDeviceId: String,
            recipientX25519PubkeyB64url: String,
            projKey: String = "chronos-v9-sovereign-projection-v1",
            sketchKey: String = "chronos-v9-sovereign-sketch-v1",
            ownerKey: String,
            iatUnixSec: Long,
            expUnixSec: Long
        ): String {
            val raw = ChronosV9JniRunner.nativeKeyEnvelopeSealDeviceToDeviceJson(
                envelopeId, spaceId, lineageId, keyGeneration,
                issuerDeviceId, issuerEd25519PrivHex,
                recipientDeviceId, recipientX25519PubkeyB64url,
                projKey, sketchKey, ownerKey, iatUnixSec, expUnixSec
            )
            if (raw.startsWith("ERROR:")) {
                throw SecurityException("chronos_v9_sdk_key_envelope_seal_device_to_device_json failed: $raw")
            }
            return raw
        }

        fun recoveryRebindAndSealKeyEnvelopeJson(
            commitmentJson: String,
            recoveryCode: String,
            expectedSpaceId: String,
            trustedCreatorEd25519PubkeyB64url: String? = null,
            envelopeId: String,
            lineageId: String,
            newDeviceId: String,
            newDeviceEd25519PrivHex: String,
            newDeviceX25519PubkeyB64url: String,
            recoveryChallengeId: String,
            recoveryChallengeNonceB64url: String,
            iatUnixSec: Long,
            expUnixSec: Long
        ): Pair<String, String> {
            val raw = ChronosV9JniRunner.nativeRecoveryRebindAndSealEnvelopeJson(
                commitmentJson, recoveryCode, expectedSpaceId,
                trustedCreatorEd25519PubkeyB64url, envelopeId, lineageId,
                newDeviceId, newDeviceEd25519PrivHex, newDeviceX25519PubkeyB64url,
                recoveryChallengeId, recoveryChallengeNonceB64url,
                iatUnixSec, expUnixSec
            )
            if (raw.isEmpty() || raw[0] != "OK") {
                throw SecurityException("chronos_v9_sdk_recovery_rebind_and_seal_envelope_json failed: ${raw.firstOrNull()}")
            }
            return Pair(raw[1], raw[2])
        }

        fun unsealKeyEnvelopeCredentialsJson(
            envelopeJson: String,
            expectedSpaceId: String,
            expectedLineageId: String? = null,
            expectedRecipientDeviceId: String,
            trustedIssuerEd25519PubkeyB64url: String,
            recipientX25519PrivHex: String,
            expectedRecoveryVerifierPubkeyB64url: String? = null,
            expectedRecoveryChallengeId: String? = null,
            expectedRecoveryChallengeNonceB64url: String? = null,
            nowUnixSec: Long
        ): Pair<String, String> {
            val raw = ChronosV9JniRunner.nativeKeyEnvelopeUnsealCredentialsJson(
                envelopeJson, expectedSpaceId, expectedLineageId,
                expectedRecipientDeviceId, trustedIssuerEd25519PubkeyB64url,
                recipientX25519PrivHex, expectedRecoveryVerifierPubkeyB64url,
                expectedRecoveryChallengeId, expectedRecoveryChallengeNonceB64url,
                nowUnixSec
            )
            if (raw.isEmpty() || raw[0] != "OK") {
                throw SecurityException("chronos_v9_sdk_key_envelope_unseal_credentials_json failed: ${raw.firstOrNull()}")
            }
            return Pair(raw[1], raw[2])
        }

        fun buildSpaceDeviceRegistrationJson(
            spaceId: String,
            signingSuite: String,
            signingPubkeyB64url: String,
            kemSuite: String,
            kemPubkeyB64url: String,
            challengeId: String,
            challengeNonceB64url: String,
            idempotencyKey: String,
            deviceSigningPrivHex: String
        ): String {
            val raw = ChronosV9JniRunner.nativeSpaceBuildDeviceRegistrationJson(
                spaceId, signingSuite, signingPubkeyB64url,
                kemSuite, kemPubkeyB64url,
                challengeId, challengeNonceB64url,
                idempotencyKey, deviceSigningPrivHex
            )
            if (raw.startsWith("ERROR:")) {
                throw SecurityException("chronos_v9_sdk_space_build_device_registration_json failed: $raw")
            }
            return raw
        }
    }
}
