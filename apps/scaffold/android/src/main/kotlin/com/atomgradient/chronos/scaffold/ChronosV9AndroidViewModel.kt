package com.atomgradient.chronos.scaffold

import com.atomgradient.chronos.ChronosLeaseStore
import com.atomgradient.chronos.ChronosStrongBoxKeyProvider
import com.atomgradient.chronos.ChronosSyncClient
import com.atomgradient.chronos.ChronosV9Engine

/**
 * Reference Kotlin Coroutines consumer wiring Android KeyStore / StrongBox (`noBackupFilesDir`),
 * `ChronosSyncClient`, `ChronosLeaseStore`, and `ChronosV9Engine` without duplicating runtime
 * or sync state-machine logic.
 */
class ChronosV9AndroidViewModel(
    appNoBackupDir: String,
    syncConfigJson: String,
    leaseConfigJson: String,
    dRaw: Int = 1024,
    dModel: Int = 256,
    projKey: String = "chronos-v9-sovereign-projection-v1",
    sketchKey: String = "chronos-v9-sovereign-sketch-v1",
    fallbackKeystoreFile: String? = null
) : AutoCloseable {
    val engine: ChronosV9Engine
    val syncClient: ChronosSyncClient
    val leaseStore: ChronosLeaseStore

    init {
        require(
            dRaw in 64..16384 &&
                dRaw % 64 == 0 &&
                dModel in 32..256 &&
                dModel <= dRaw &&
                dModel % 32 == 0
        ) {
            "Invalid Chronos V9 dimension pair: dRaw=$dRaw, dModel=$dModel"
        }
        val ownerKeyHex = ChronosStrongBoxKeyProvider.getOrCreateOsOwnerKeyHex(
            serviceDomain = "com.atomgradient.scaffold.android",
            accountAlias = "owner_default",
            fallbackKeystoreFile = fallbackKeystoreFile
        ).first
        var tmpEngine: ChronosV9Engine? = null
        var tmpSync: ChronosSyncClient? = null
        try {
            val createdEngine = ChronosV9Engine(
                dRaw = dRaw,
                dModel = dModel,
                projKey = projKey,
                sketchKey = sketchKey,
                ownerKey = ownerKeyHex
            )
            tmpEngine = createdEngine
            createdEngine.queryExecutionMode()
            val createdSync = ChronosSyncClient("$appNoBackupDir/sync_store", syncConfigJson)
            tmpSync = createdSync
            val createdLease = ChronosLeaseStore("$appNoBackupDir/lease_store", leaseConfigJson)
            engine = createdEngine
            syncClient = createdSync
            leaseStore = createdLease
        } catch (t: Throwable) {
            try { tmpSync?.close() } catch (_: Throwable) {}
            try { tmpEngine?.close() } catch (_: Throwable) {}
            throw t
        }
    }

    suspend fun verifyOfflineModelLease(
        releaseId: String,
        modelId: String,
        modelSha256: String,
        nowUnixSec: Long
    ): Pair<String, String> {
        return leaseStore.checkOfflineJson(
            expectedReleaseId = releaseId,
            modelId = modelId,
            expectedModelSha256 = modelSha256,
            nowUnixSec = nowUnixSec
        )
    }

    suspend fun stageVersionDelete(versionId: String): String =
        syncClient.stageDeleteJson(versionId)

    suspend fun applyVersionDeleteAck(
        versionId: String,
        idempotencyKey: String,
        updatedUsedCiphertextBytes: Long
    ) = syncClient.applyDeleteAck(versionId, idempotencyKey, updatedUsedCiphertextBytes)

    fun getModelGrantBinding(modelId: String? = null): String =
        leaseStore.getGrantBindingJson(modelId)

    fun buildModelLeaseRenewal(
        challengeId: String,
        challengeNonceB64url: String,
        releaseId: String,
        modelId: String,
        modelSha256: String,
        idempotencyKey: String,
        nowUnixSec: Long,
        deviceSigningPrivHex: String
    ): String = leaseStore.buildRenewalJson(
        challengeId = challengeId,
        challengeNonceB64url = challengeNonceB64url,
        releaseId = releaseId,
        modelId = modelId,
        modelSha256 = modelSha256,
        idempotencyKey = idempotencyKey,
        nowUnixSec = nowUnixSec,
        deviceSigningPrivHex = deviceSigningPrivHex
    )

    fun generateOfflineRecoveryKeyCode(): String = ChronosV9Engine.generateRecoveryKeyCode()

    fun unsealSpaceEnvelopeCredentials(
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
    ): Pair<String, String> = ChronosV9Engine.unsealKeyEnvelopeCredentialsJson(
        envelopeJson = envelopeJson,
        expectedSpaceId = expectedSpaceId,
        expectedLineageId = expectedLineageId,
        expectedRecipientDeviceId = expectedRecipientDeviceId,
        trustedIssuerEd25519PubkeyB64url = trustedIssuerEd25519PubkeyB64url,
        recipientX25519PrivHex = recipientX25519PrivHex,
        expectedRecoveryVerifierPubkeyB64url = expectedRecoveryVerifierPubkeyB64url,
        expectedRecoveryChallengeId = expectedRecoveryChallengeId,
        expectedRecoveryChallengeNonceB64url = expectedRecoveryChallengeNonceB64url,
        nowUnixSec = nowUnixSec
    )

    fun buildSpaceDeviceRegistration(
        spaceId: String,
        signingSuite: String = "Ed25519",
        signingPubkeyB64url: String,
        kemSuite: String = "DHKEM-X25519-HKDF-SHA256",
        kemPubkeyB64url: String,
        challengeId: String,
        challengeNonceB64url: String,
        idempotencyKey: String,
        deviceSigningPrivHex: String
    ): String = ChronosV9Engine.buildSpaceDeviceRegistrationJson(
        spaceId = spaceId,
        signingSuite = signingSuite,
        signingPubkeyB64url = signingPubkeyB64url,
        kemSuite = kemSuite,
        kemPubkeyB64url = kemPubkeyB64url,
        challengeId = challengeId,
        challengeNonceB64url = challengeNonceB64url,
        idempotencyKey = idempotencyKey,
        deviceSigningPrivHex = deviceSigningPrivHex
    )

    override fun close() {
        try {
            leaseStore.close()
        } finally {
            try {
                syncClient.close()
            } finally {
                engine.close()
            }
        }
    }
}
